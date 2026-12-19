# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a headless 2D physics engine in early development, written in
[Rattle](https://github.com/anthropics/rattle). The research question is whether
an AI agent can make the simulation faster while preserving the exact state
at every tick. The long-term test is to compare a scalar CPU implementation
with SIMD, parallel CPU and GPU versions against the same specification.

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

The [reference](tests/test_replay.py) computes each coordinate independently
as `start + speed * tick` using arbitrary-precision integers. It compares the
result with [replay.csv](tests/replay.csv) and checks boundary cases. Run the
separate compiler check below to test the Rattle code itself.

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
[signed motion cases](tests/check_motion.py) byte for byte against the reference.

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
