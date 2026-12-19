# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a headless 2D physics engine in early development, written in
[Rattle](https://github.com/anthropics/rattle). The research question is whether
an AI agent can make the simulation faster while preserving the exact state
at every tick. The long-term test is to compare a scalar CPU implementation
with SIMD, parallel CPU and GPU versions against the same specification.

## v0.4 · Moving boxes

The [world solver](engine/src/world.rt) handles collisions between moving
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

Compare a batched implementation with the scalar step at every tick.
Record proof effort alongside simulation throughput.
