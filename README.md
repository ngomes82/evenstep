# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a headless 2D physics engine in early development, written in
[Rattle](https://github.com/anthropics/rattle). The research question is whether
an AI agent can make the simulation faster while preserving the exact state
at every tick. The long-term test is to compare a scalar CPU implementation
with SIMD, parallel CPU and GPU versions against the same specification.

## v0.6 · Persistent contacts and sleeping

Use [`world::World`](engine/src/scene.rt) to retain contacts, support
impulses and sleep timers across ticks. This example lets two boxes go
to sleep, then removes the lower box before tick 32. Body 1 keeps its ID
and starts falling on that tick.

```sh
docker compose run --rm rattle bazel --batch run //evenstep:evenstep -- scene -7200 34 2 \
  0 1 0 0 1 1 65536 0   0 3 0 0 1 1 65536 0   -50 -1 50 0   at 32 remove 0
```

`scene` accepts the same integrator, gravity, bodies and static rectangles
as `simulate` below. Use `scene-final` to emit only the last frame. Append
commands in tick order, starting at tick 1. Commands on the same tick
run in input order before integration.

| Command | Effect |
| --- | --- |
| `at T impulse ID jx jy` | Apply Q16.16 momentum at the body's center |
| `at T wake ID` | Wake its entire contact island |
| `at T move ID x y` | Set a non-overlapping center |
| `at T material ID mass restitution` | Change physical properties |
| `at T remove ID` | Wake the old island and remove a body |
| `at T remove-solid ID` | Remove a static rectangle and wake its dependents |
| `at T gravity ay` | Change gravity and wake all bodies |

Body IDs and solid IDs each start at zero in input order. The lowest
body ID in an island names it. Bodies on a shared floor can sleep
independently. The CSV includes internal state for deterministic replays.

| Record | Fields after the tag |
| --- | --- |
| `W` | tick, bodies active at the beginning of the step |
| `B` | tick, ID, x, y, vx, vy, island, quiet ticks, sleeping (0/1) |
| `C` | tick, body A, partner B, B is static (0/1), axis (X=0, Y=1), normal toward A, accumulated impulse in raw mass × raw velocity |

### Solver and sleep rules

The [contact graph](engine/src/contacts.rt) connects boxes through touching
faces with positive overlap on the other axis. Contacts keep their impulses
while the same faces touch. The [constraint solver](engine/src/constraints.rt)
initializes a resting stack from the weight above each box, then uses
accumulated normal impulses and eight projected Gauss-Seidel passes per
axis. Faster impacts still use swept collision detection. Restitution
is suppressed below 32,768 raw velocity units per second.

An island sleeps after 30 consecutive ticks with unchanged coordinates,
no disturbances and speeds at most 655 raw units per axis. Under gravity
each body needs a vertical support path to a static face. A moving body
can wake a whole island during a sweep. When all bodies sleep, the world
skips the physics step until an edit or explicit wake. Use
`World::with_settings` to change the defaults. `World::step` uses RK4 and
`World::step_with` accepts a custom integrator. Explicitly wake affected
bodies when changing forces outside the world.

The [scene checks](tests/check_scene.py) compare two runs including a
100-box tower and 100,000 sleeping ticks. To also time the optional
10,000-body workload, run

```sh
docker compose run --rm rattle bash /tests/check-rattle.sh --stress
```

## v0.5 · Mass, restitution and RK4

The [v0.5 solver](engine/src/dynamics.rt) uses RK4 by default. In this
example a box hits a stationary box three times its mass halfway through
the first tick. The first box rebounds at −240 and the second leaves at
+240 in raw velocity units.

```sh
docker compose run --rm rattle bazel --batch run //evenstep:evenstep -- simulate 0 1 2 \
  0 0 480 0 1 1 65536 65536   6 0 0 0 1 1 196608 65536
```

Use `simulate [rk4|euler] ay ticks count`, one group of
`x y vx vy half_width half_height mass restitution` per moving box,
then optional `left bottom right top` groups for static rectangles.
Body IDs and the CSV format match v0.4. The original `world` and
`gravity` commands retain their semi-implicit Euler replay rules.

- Mass is positive Q16.16. A mass of 65,536 represents one unit.
  All masses experience the same gravitational acceleration.
- Restitution ranges from 0 to 65,536. At zero, two bodies share a
  normal velocity after impact. At 65,536 the impact is elastic.
  Pairs use the lower value and static walls use the body's value.
  Tangential velocity is unchanged. The solver truncates final impulse
  velocities toward zero and saturates them to signed 32-bit range.
- RK4 integrates constant gravity between contacts. For a full tick its
  displacement is `v/60 + ay/7200`, truncated once. Collision detection
  sweeps a straight segment along each axis, so impact times approximate
  curved trajectories. The solver restarts integration after each hit.
  A box that exceeds 64 hits on an axis stops on that axis for the rest
  of the tick. This bounds repeated contacts in tight spaces.

### Custom integration

Call `world::step` for RK4 or pass an implementation of
[`Integrator`](engine/src/integrator.rt) to `world::step_with`. The callback
receives one axis's position, velocity, acceleration and the duration in
units of 1/2³⁰ of a tick. It returns the average displacement per full tick
and the final velocity. The solver scales displacement by the fraction of
the tick and handles collisions. Keep the callback deterministic since a
contact can require a second evaluation over a shorter interval.

```rust
let contacts = world::step_with(bodies, gravity, solids, &integrator::SemiImplicitEuler {});
```

## v0.4 · Moving boxes

The [v0.4 solver](engine/src/world.rt) handles collisions between moving
boxes under shared gravity. In this three-box example the first box transfers
its motion to the second, which hits the third during the same tick.

```sh
docker compose run --rm rattle bazel --batch run //evenstep:evenstep -- world 0 2 3 \
  0 0 600 0 1 1   4 0 0 0 1 1   8 0 0 0 1 1
```

Pass `world ay ticks count`, then one `x y vx vy half_width half_height`
group per body, then any static rectangles as `left bottom right top`.
Use raw signed Q16.16 values except for ticks and count. Supply at least one
body. Boxes can start touching, but their interiors must be disjoint.

Each tick applies gravity and sweeps all bodies along X, then Y. On each
axis the solver resolves the earliest hit and continues through the rest of
the tick. Equal-mass bodies exchange velocity along the impact axis and
keep their tangential velocity. Static faces and the signed 32-bit limits
of the center coordinate stop motion into them. Simultaneous hits resolve
walls first by body ID, then pairs by larger ID followed by smaller ID.

CSV rows are `tick,id,x,y,vx,vy,nx,ny`. IDs start at zero in input order.
Each normal component records the last hit on that axis during the tick,
or zero for no hit. The [reference](tests/world_reference.py) uses exact
fractions to check the integer solver's results.

## v0.3 · Gravity and collisions

The [collision module](engine/src/collision.rt) moves one axis-aligned box
among static rectangles. This example drops a one-unit box onto a floor
with downward acceleration of approximately 9.81 units per second squared.

```sh
docker compose run --rm rattle bazel --batch run //evenstep:evenstep -- gravity 0 196608 65536 0 32768 32768 -642908 120 -655360 -65536 655360 0
```

Pass `gravity x y vx vy half_width half_height ay ticks` followed by zero
or more `left bottom right top` rectangles. Use raw Q16.16 values except
for the tick count. The position is the center, positive Y points up and
`ay` is acceleration per second squared. Sizes must be positive. Starting
in contact is allowed. Starting inside a solid is rejected.

Each 60 Hz tick updates vertical velocity first, then sweeps X and Y in
that order. A hit stops motion into the nearest face and preserves motion
along it. The CSV columns are `tick,x,y,vx,vy,nx,ny`. Each normal component
is −1 or +1 for a blocked axis and 0 otherwise. Tick zero has no hits.

## v0.2 · Signed motion

The [motion module](engine/src/motion.rt) advances a point at 60 ticks per
second. Positions and velocities use signed Q16.16. One world unit is 65,536
raw units. Velocity is measured per second. The [scalar contract](engine/specs/Lib.antt)
truncates `velocity / 60` toward zero each tick, then adds the displacement
and clamps the result to the signed 32-bit range on each axis. Remainders
are discarded, so speeds below 60 raw units per second produce no movement.

Pass `x y vx vy ticks` in raw integers to print `tick,x,y` starting at tick
zero. This example crosses the origin at tick 2.

```sh
docker compose run --rm rattle bazel --batch run //evenstep:evenstep -- -65536 32768 1966110 -983099 3
```

With no arguments the binary still prints the original replay.

## v0.1 · First replay

A point moves by `(3, 2)` on each tick. The first step takes x past the
16-bit limit. The last step lands y exactly on the largest unsigned 32-bit
integer. One more step would overflow.

| Tick | x | y |
| ---: | ---: | ---: |
| 0 | 65,534 | 4,294,967,289 |
| 1 | 65,537 | 4,294,967,291 |
| 2 | 65,540 | 4,294,967,293 |
| 3 | 65,543 | 4,294,967,295 |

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
The [v0.5 fixtures](tests/dynamics_reference.py) use exact fractions and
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
enabled and runs every replay twice. It compares the original CSV and
[motion and collision cases](tests/check_motion.py) byte for byte against the reference.

To use another compiler, set `RATTLE_IMAGE` to its image name. For example,
to bootstrap from the [Dockerfile](docker/Dockerfile) locally, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm rattle
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).

## Next experiment

v0.7 will add rotation, angular inertia and contact points for oriented
boxes. Candidate discovery still scans body pairs. Profile that work
separately from contact solving when choosing a spatial index.
