# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a deterministic 2D physics engine written in
[Rattle](https://github.com/anthropics/rattle). It runs headless at 60 Hz
and emits CSV replays. The goal is to compare CPU, SIMD and GPU implementations
against the same state at every tick.

## v0.8.3 · Replaceable broad phase

Rigid worlds now use [dynamic AABB trees](engine/src/tree.rt) to find
potential collisions. One tree holds the bodies and another holds the
walls. Each tree uses pooled nodes, perimeter-based insertion and local
balancing rotations. Moving proxies get 1/16 world unit of padding per
side so that small movements can reuse the same leaf.

Scene validation, edits, contact refresh and continuous collision
detection share the index. Each sweep publishes bounds for all remaining
trajectories before querying any of them. Bounds include the excursion
between endpoints from acceleration and spin. Sleeping and temporarily
stopped bodies stay in the tree. The solver receives candidates in stable
body order, walls first, with duplicate IDs removed.

Use `--broad-phase tree` (the default) or `--broad-phase exhaustive` on a
rigid replay. The exhaustive backend scans live IDs independently of the
bounding boxes. This example prints work counts for two separated boxes.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats --broad-phase tree 0 1 2 \
  0 0 60 0 65536 65536 65536 0 0 0   262144 0 60 0 65536 65536 65536 0 0 0
```

### Static and dynamic friction

Rigid bodies and walls now have separate static and dynamic friction
coefficients. Both default to zero so existing replays keep their behavior.
Use `--friction 49152 32768` for a static coefficient of 0.75 and a
dynamic coefficient of 0.5 on every surface.

This box starts on the floor at two units per second. Gravity supplies
one unit of downward speed per tick. Sliding friction removes half a
unit of horizontal speed each tick, bringing the box to rest in four ticks.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats --friction 49152 32768 -3932160 4 1 \
  0 65536 131072 0 65536 65536 65536 0 0 0   -327680 -65536 327680 0
```

The [contact solver](engine/src/rigid_solver.rt) computes slip at the
contact, including both bodies' spin. A face shares one tangential
impulse across its normal contact points. The solver adjusts the pressure
at each end as friction applies torque. It cancels slip when the required
impulse fits the static limit `μs × total normal impulse`. After breakaway
it uses the dynamic limit `μd × total normal impulse` until that smaller
impulse can stop the slip. A box already sliding along a surface starts
with dynamic friction. Matching faces retain both the signed impulse and
sliding state for the next tick.

### Accelerated continuous collision detection

The `rigid` and `rigid-final` commands search for the first impact
between moving, rotating boxes and static walls. This box travels four
world units per tick toward a wall only one raw unit thick. Its elastic
rebound carries it back past the starting point before the tick ends.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid 0 1 1 \
  0 0 15728640 0 2 100 65536 65536 0 0   65659 -65536 65660 65536
```

The [sweep](engine/src/ccd.rt) fits a quadratic to the initial slope and
integrated displacement of each free axis, including angle. Gravity and
torque can reverse motion within one tick even when the endpoints match.
The search bounds relative acceleration and rotating corners, then checks
uncertain intervals in time order at a resolution of 2⁻³⁰ ticks. The
quadratic follows constant-acceleration RK4 up to rounding. A custom
integrator with higher-order motion is approximated by the same curve.

This box rises under downward gravity, hits a ceiling at a quarter tick
and falls. Its free trajectory would have ended at the starting height.

```sh
docker compose run --rm rattle bazel --batch run //evenstep/replay -- rigid --stats -943718400 1 1 \
  0 0 0 7864320 64 8 65536 0 0 0   -65536 24584 65536 24585
```

The default budget is 512 intervals per pair per sweep and 64 impact
times per island per tick. Simultaneous hits in an island use one event.
Merged islands inherit the highest count and split members keep their
count. When a budget or time resolution is exhausted, affected bodies
stop at the last safe time for that tick. Unrelated bodies finish the
tick. A stopped body remains an obstacle and a body reaching it also
stops. Budgets reset on the next tick.

Use `World::set_ccd_limits(CcdLimits { events: 64, intervals: 512 })`
to set positive limits. `World::ccd_stats()` reports the last step,
`World::ccd_limited()` flags any early stop and `World::body_ccd_limited(id)`
identifies affected bodies. Add `--stats` for the optional replay records
or `--limits 64 512` to adjust the budgets.

### Use Evenstep as a Rattle library

Download the source archive from [GitHub Releases](https://github.com/ngomes82/evenstep/releases)
and extract it at the root of your Rattle Bazel workspace. It creates
`evenstep/` with source, specifications, proofs and a replay example.
Add `"//evenstep"` to your target's `deps` alongside `"//library/std"`.
The [replay target](engine/replay/BUILD.bazel) imports the public crate
the same way.

```rust
use evenstep::{Aabb, Body, Friction, Spin, World};

fn simulate(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>) -> Option<World> {
    let mut world = World::new_rigid(bodies, spins, walls, -642908)?;
    world.set_all_friction(Friction::new(49152, 32768)?)?;
    world.step();
    Some(world)
}
```

Use `World::set_friction(id, material)` for a body and
`World::set_solid_friction(id, material)` for a wall. Read the values with
`friction(id)` and `solid_friction(id)`. A material change clears cached
loads and wakes affected islands. The setters return `None` for invalid
IDs and for legacy axis-aligned worlds.

`World` is an alias for `IndexedWorld<DynamicTree>`. To use the exhaustive
reference or supply a custom index, pass an empty backend at construction.

```rust
use evenstep::{Aabb, Body, Exhaustive, IndexedWorld, Settings, Spin};

fn reference(bodies: Vec<Body>, spins: Vec<Spin>, walls: Vec<Aabb>)
             -> Option<IndexedWorld<Exhaustive>> {
    IndexedWorld::rigid_with_broad_phase(
        bodies, spins, walls, -642908, Settings::standard(), Exhaustive::new(),
    )
}
```

Implement [`BroadPhase`](engine/src/broad_phase.rt) to replace the index.
Keep body and wall IDs separate. `update` inserts or replaces a proxy,
`remove` retires it, and `query` appends live IDs below an exclusive upper
bound. Include every overlap, even exact edge contact. False positives are
safe. `Bounds` uses inclusive left, bottom, right and top coordinates in
raw Q16.16 units with 30 extra fractional bits. The engine handles ordering
and exact shape tests.

`//evenstep:evenstep` is the library. Use `//evenstep/replay:replay`
for the CLI. From this repository, build the library with
`docker compose run --rm rattle bazel --batch build //evenstep`.

The [workflow](.github/workflows/release.yml) builds and checks every
push to `main`. Successful runs retain downloadable artifacts for seven
days. Adding or increasing the repository [VERSION](VERSION) file in
`MAJOR.MINOR.PATCH` format also publishes a GitHub release for the pushed
commit. For example, `0.8.3` produces the tag `v0.8.3`. Unchanged versions
skip publishing. Existing tags and published artifacts are never replaced.
Each release includes a source archive, a Linux x86-64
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
rigid [--stats] [--broad-phase tree|exhaustive]
  [--limits events intervals] [--friction static_mu dynamic_mu]
  [rk4|euler] ay ticks count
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
- [Friction coefficients](engine/src/friction.rt) must satisfy
  `0 ≤ dynamic_mu ≤ static_mu`. Values above `65536` are valid. The engine
  takes the integer square root of the product of the two surfaces'
  coefficients, separately for static and dynamic friction. A zero on
  either surface makes the corresponding mixed coefficient zero.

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
| `at T friction ID static_mu dynamic_mu` | Set the body's friction coefficients |
| `at T solid-friction ID static_mu dynamic_mu` | Set the wall's friction coefficients |
| `at T wake ID` | Wake the whole contact island |
| `at T remove ID` | Remove a body and wake its old island |
| `at T remove-solid ID` | Remove a static rectangle and wake its dependents |
| `at T gravity ay` | Change gravity and wake all bodies |

### Replay records

| Tag | Fields after the tag |
| --- | --- |
| `W` | tick, number of bodies active at the start of the step |
| `L` | tick where at least one island stopped early, omitted on complete ticks |
| `D` | with `--stats`, tick, pair checks, interval visits, swept impacts, island event limits, pair search limits, time precision stops, limited body count |
| `Q` | with `--stats`, tick, queries, visits, candidates, reinserts, rotations, body height, wall height, body perimeter ratio, wall perimeter ratio |
| `F` | with `--stats`, tick and ID of each body stopped early |
| `B` | tick, ID, x, y, vx, vy, island, quiet ticks, sleeping (0/1) |
| `R` | tick, ID, angle, omega, moment of inertia |
| `P` | tick, body A, partner B, B is static (0/1), point x, point y, normal x, normal y, accumulated normal impulse |
| `T` | with `--stats` and nonzero mixed static friction, tick, A, B, B is static (0/1), mixed static and dynamic coefficients, signed tangent impulse, sliding (0/1) |

The `Q` work counters cover both sweeps and contact refreshes. They reset
at the start of each step. Visits count tree nodes or exhaustive slots.
Candidates count unique hits per query. Height counts edges. Perimeter
ratios are the sum of all node perimeters divided by the root perimeter,
scaled by 1000. `World::broad_phase_stats()` returns work counters.
`World::broad_phase_quality(wall)` computes height and ratio on demand.

Swept impacts count pairs at the selected times, excluding resting
constraints. A pair can be checked more than once in a tick.
Each touching pair has one or two `P` rows. Points are in world coordinates,
normals point toward A and impulses use raw mass × raw velocity. A frame
shows contacts still present at its end. A bounce can separate the boxes
before the frame is printed. Each `T` row covers the whole face. Its
positive tangent on A points along `(normal_y, -normal_x)`, to the right
for a box on a horizontal floor.

### How rotation works

Create a [`World::new_rigid`](engine/src/scene.rt) with one
[`Spin::new(angle, omega)`](engine/src/rotation.rt) per body. A uniform
rectangle has center inertia `I = mass × (half_width² + half_height²) / 3`.
The engine keeps the full product when computing `torque / I` and angular
impulses. Only the reported inertia is truncated to Q16.16.

The [collision detector](engine/src/obb.rt) checks the four local face axes
and clips the incident edge against the reference face. The
[solver](engine/src/rigid_solver.rt) uses velocity at each contact point
and solves both ends of a face together.
The [rigid integrator](engine/src/rigid.rt) preserves fractional motion
between impacts. For sustained sliding it uses the average of initial and
solved speeds on constrained axes. If an impact shortens a sweep, the
engine recomputes frictional loads for the elapsed time and updates
the swept bounds for the next interval.

`World::step` defaults to RK4. `World::step_with` accepts a custom
[`Integrator`](engine/src/integrator.rt) for linear and angular free motion.
It receives position, speed, acceleration and duration in 2⁻³⁰ ticks and
returns displacement per full tick and final speed. The solver scales
displacement to the impact time and applies contact impulses.

## v0.6 · Axis-aligned scenes and sleeping

`scene` and `scene-final` are frictionless. They use the same body format
without `angle omega` and omit the rotation and friction commands.
They retain swept X-then-Y collision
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
and [continuous collision](tests/check_ccd.py) replays. The
[stability checks](tests/check_stability.py) cover acceleration reversals,
island limits, momentum, kinetic energy and seeded stress cases.
The [friction checks](tests/check_friction.py) cover breakaway, stopping
distance, material mixing, wake behavior and tangential impact response.
The rigid checks compare physical replay rows against the exhaustive
backend, allowing work counts to change. The [broad-phase cases](tests/check_broad_phase.py)
exercise sorted insertion, overlapping walls, edits, sleeping bodies and
rotating sweeps. To include the optional 10,000-body workloads, run
`docker compose run --rm rattle bash /tests/check-rattle.sh --stress`.

Use `docker compose run --rm rattle bash /tests/check-rattle.sh --bench`
for optional JSON benchmark results. Small scenes run on both backends.
The 1,024 and 10,000 body grids use the tree and report final-tick counters
to keep trace size bounded. The [engineering targets](docs/engine-direction.md)
describe how to evaluate each subsystem against Box2D and Rapier. No
cross-engine performance comparison has been established.

To use another compiler, set `RATTLE_IMAGE` to its image name. For example,
to bootstrap from the [Dockerfile](docker/Dockerfile) locally, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm rattle
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).
