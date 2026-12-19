# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a deterministic 2D physics engine written in
[Rattle](https://github.com/anthropics/rattle). It runs headless at 60 Hz
and emits CSV replays. The goal is to compare CPU, SIMD and GPU implementations
against the same state at every tick.

## v0.8 · Continuous collision detection

The `rigid` and `rigid-final` commands now search for the first impact
between moving, rotating boxes and static walls. This box travels four
world units per tick toward a wall only one raw unit thick. Its elastic
rebound carries it back past the starting point before the tick ends.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 1 1 \
  0 0 15728640 0 2 100 65536 65536 0 0   65659 -65536 65660 65536
```

The [sweep](engine/src/ccd.rt) uses the integrator's displacement over
the remaining tick as a straight path for the center. Rotation follows
the full angular displacement, including complete revolutions. A fixed
separating axis can rule out a time interval when its clearance exceeds
the maximum deviation of the corners from their chords. Otherwise the
search splits the interval and checks the earlier half first.

All bodies advance to the earliest impact. The solver handles simultaneous
contacts together, then predicts new paths for the remaining time. The
time resolution is 2⁻³⁰ ticks. Accelerated paths are approximated by chords.
The search allows 512 intervals per pair per sweep and 64 advances per
tick. If the engine cannot resolve a crossing within these limits, it
stops the world at the last safe time and discards the remaining fraction
of that tick. Check `World::ccd_limited()` or the `L,tick` replay record.

### Use Evenstep as a Rattle library

Download the source archive from [GitHub Releases](https://github.com/ngomes82/evenstep/releases)
and extract it at the root of your Rattle Bazel workspace. It creates
`evenstep/` with source, specifications, proofs and a replay example.
Add `"//evenstep"` to your target's `deps` alongside `"//library/std"`.
The [replay target](engine/replay/BUILD.bazel) imports the public crate
the same way.

```rust
use evenstep::{Aabb, Body, Spin, World};

fn simulate(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>) -> Option<World> {
    let mut world = World::new_rigid(bodies, spins, walls, -642908)?;
    world.step();
    Some(world)
}
```

`//evenstep:evenstep` is now the library. Use `//evenstep/replay:replay`
for the CLI. From this repository, build the library with
`docker compose run --rm rattle bazel --batch build //evenstep`.

Each successful push to `main` runs the [release workflow](.github/workflows/release.yml).
After the proof and replay checks, it publishes `v0.8.<run number>` for
the pushed commit. Each release includes a source archive, a Linux x86-64
archive with the six Rattle library files in `evenstep/lib/`, and
`SHA256SUMS`. Match precompiled files to the compiler revision and image
in `evenstep/toolchain.txt`. The source archive is the Bazel dependency.

## Rotating boxes

The `rigid` mode simulates oriented boxes with angular velocity, torque
and rotational inertia. This example starts two boxes facing each other.
The first spins under a one-tick torque, then strikes the second off-center.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 24 2 \
  -131072 32768 393216 0 65536 32768 65536 32768 0 0 \
    65536     0      0 0 32768 65536 65536 32768 0 0 \
  at 1 torque 0 1966080
```

Look at the `R` rows for angular velocity and the `P` rows for contact
points. Use `rigid-final` to print only the final frame. To build and run
the full replay suite from the repository root, use `docker compose run --rm rattle`.

### Scene format

```text
rigid [rk4|euler] ay ticks count
  (x y vx vy half_width half_height mass restitution angle omega)...
  [left bottom right top]...
  [at T action args...]...
```

Supply one group per body, then optional axis-aligned static rectangles.
Ticks, counts and IDs are integers. Physical inputs are signed Q16.16
integers, so `65536` means one unit.

- Positions are centers, positive Y points up and `ay` is gravity.
  Velocities are per second. Half-sizes and mass must be positive.
  Boxes can start touching. Their interiors must be disjoint.
- Angles increase counterclockwise in radians. A quarter turn is `102944`
  and angles wrap at `411775`. Angular velocity `omega` is in radians per second.
- Restitution runs from `0` to `65536` (elastic). Pairs use the lower value.
  A wall uses the moving body's value. The default bounce threshold is
  `32768` raw units per second along the contact normal.

### Commands

Body and wall IDs each start at zero in input order and survive removals.
List events in tick order starting at tick 1. Events on the same tick run
in input order before integration.

| Command | Effect |
| --- | --- |
| `at T torque ID tau` | Add torque for this tick only |
| `at T kick ID jx jy rx ry` | Apply momentum at offset `(rx, ry)` from the center, measured along world axes |
| `at T spin ID angle omega` | Set a non-overlapping orientation and angular velocity |
| `at T impulse ID jx jy` | Apply momentum at the center |
| `at T move ID x y` | Set a non-overlapping center |
| `at T material ID mass restitution` | Change mass and restitution, updating inertia |
| `at T wake ID` | Wake the whole contact island |
| `at T remove ID` | Remove a body and wake its old island |
| `at T remove-solid ID` | Remove a static rectangle and wake its dependents |
| `at T gravity ay` | Change gravity and wake all bodies |

### Replay records

| Tag | Fields after the tag |
| --- | --- |
| `W` | tick, number of bodies active at the start of the step |
| `L` | tick where the continuous sweep stopped early, omitted on complete ticks |
| `B` | tick, ID, x, y, vx, vy, island, quiet ticks, sleeping (0/1) |
| `R` | tick, ID, angle, omega, moment of inertia |
| `P` | tick, body A, partner B, B is static (0/1), point x, point y, normal x, normal y, accumulated impulse |

Each touching pair has one or two `P` rows. Points are in world coordinates,
normals point toward A and impulses use raw mass × raw velocity. A frame
shows contacts still present at its end. A bounce can separate the boxes
before the frame is printed.

### How rotation works

Create a [`World::new_rigid`](engine/src/scene.rt) with one
[`Spin::new(angle, omega)`](engine/src/rotation.rt) per body. A uniform
rectangle has center inertia `I = mass × (half_width² + half_height²) / 3`.
The engine keeps the full product when computing `torque / I` and angular
impulses. Only the reported inertia is truncated to Q16.16.

The [collision detector](engine/src/obb.rt) checks the four local face axes
and clips the incident edge against the reference face. The
[solver](engine/src/rigid_solver.rt) uses velocity at each contact point
and solves both ends of a face together. Contacts are frictionless.
The [rigid integrator](engine/src/rigid.rt) preserves fractional motion
between impacts. Candidate discovery still scans body pairs.

`World::step` defaults to RK4. `World::step_with` accepts a custom
[`Integrator`](engine/src/integrator.rt) for linear and angular free motion.
It receives position, speed, acceleration and duration in 2⁻³⁰ ticks and
returns displacement per full tick and final speed. The solver scales
displacement to the impact time and applies contact impulses.

## v0.6 · Axis-aligned scenes and sleeping

`scene` and `scene-final` use the same input format without `angle omega`
or the three rotation commands. They retain swept X-then-Y collision
detection and the [stack solver](engine/src/constraints.rt). Their `C`
rows contain tick, body A, partner B, static flag, axis (X=0, Y=1),
normal sign and accumulated impulse. This example removes a supporting
box after both bodies fall asleep.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- scene -7200 34 2 \
  0 1 0 0 1 1 65536 0   0 3 0 0 1 1 65536 0   -50 -1 50 0   at 32 remove 0
```

Both modes cache impulses and group touching bodies into
[islands](engine/src/contacts.rt). A shared floor leaves islands independent.
The lowest live ID names each island. By default an island sleeps after
30 undisturbed ticks with unchanged poses and speeds at most 655 raw
units per second. Under gravity each body needs support from a static
face, directly or through other bodies. Edits and new contacts wake
affected islands. Use `World::with_settings` or `World::rigid_with_settings`
to adjust solver iterations, sleep and bounce thresholds.

### Earlier replay commands

| Arguments | Behavior |
| --- | --- |
| `simulate [rk4\|euler] ay ticks count` | Same boxes as `scene`, without events or persistent state |
| `world ay ticks count` | Equal-mass boxes, each given as `x y vx vy half_width half_height` |
| `gravity x y vx vy half_width half_height ay ticks` | One box falling among static rectangles |
| `x y vx vy ticks` | Constant point motion |
| No arguments | Original four-row [replay](tests/replay.csv) |

The first three commands accept trailing static rectangles in the scene format.

## Quick CPU check

From the repository root, run the reference tests with Docker Compose.

```sh
docker compose run --rm reference
```

With Python 3.10 or newer, the same check runs directly.

```sh
python3 -B tests/test_replay.py
```

The [reference](tests/test_replay.py) uses closed-form arithmetic for constant
motion and measures the distance to each obstacle for gravity replays.
The [dynamics fixtures](tests/dynamics_reference.py) use exact fractions and
known impact times to check integration and collision response.
Run the separate compiler check below to test the Rattle code itself.

## Build and check Rattle

Use Linux on x86-64 with AVX2 and Docker Compose v2. On Windows, use Linux
containers with WSL2. Compose uses the pinned Rattle Toolchain 0.1 image.
The first Bazel build needs network access for dependencies.

```sh
docker compose run --rm rattle
```

Compose mounts [engine/](engine) read-only as the
`//evenstep` package inside Rattle's Bazel workspace and retains a local cache.

The [runner](tests/check-rattle.sh) checks the reference, builds with proofs
enabled and compares independent runs of the [motion](tests/check_motion.py),
[stacking and sleep](tests/check_scene.py), [rotation](tests/check_rotation.py)
and [continuous collision](tests/check_ccd.py) replays. To include the
optional 10,000-body workload, run
`docker compose run --rm rattle bash /tests/check-rattle.sh --stress`.

To use another compiler, set `RATTLE_IMAGE` to its image name. For example,
to bootstrap from the [Dockerfile](docker/Dockerfile) locally, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm rattle
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).
