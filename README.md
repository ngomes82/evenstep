# Evenstep

**Same inputs. Same state. Every tick.**

Evenstep is a headless 2D physics engine in early development, written in
[Rattle](https://github.com/anthropics/rattle). The research question is whether
an AI agent can make the simulation faster while preserving the exact state
at every tick. The long-term test is to compare a scalar CPU implementation
with SIMD, parallel CPU and GPU versions against the same specification.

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

This starter exercises the development environment and an integer motion
contract. Signed fixed-point math, collisions and GPU execution are future work.

### Quick CPU check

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

### Build and check Rattle

Use Linux on x86-64 with AVX2 and Docker Compose v2. On Windows, use Linux
containers with WSL2. Allocate at least 32 GiB of memory to the build and
allow extra disk space for compiler artifacts and the Bazel cache.
[Upstream](https://github.com/anthropics/rattle/blob/main/rattle/README.md#building-from-source)
estimates four to six hours on 12 cores for the initial compiler bootstrap.
The build needs network access and can be quiet for long stretches.

```sh
docker compose build rattle
docker compose run --rm rattle
```

The compiler image is separate from the engine source. After an edit, repeat
only the second command. Compose mounts [engine/](engine) read-only as the
`//evenstep` package inside Rattle's Bazel workspace and retains a local cache.

The [runner](tests/check-rattle.sh) checks the reference, builds with proofs
enabled, then launches two separate processes. Both outputs must match the
recorded CSV byte for byte. The [advance contract](engine/src/main.rt) says
that when the sum fits in a `u32`, advancing one axis returns that exact sum.
The contract covers arithmetic. The replay test checks the emitted trace.

The [Dockerfile](docker/Dockerfile) pins [Rattle at `3237c149`](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56).
To test another commit, pass `--build-arg RATTLE_REV=<full SHA>` to
`docker compose build`. To inspect the built environment, run

```sh
docker compose run --rm rattle cat /home/dev/rattle-revision
docker compose run --rm rattle bash
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).

## Next experiment

Define signed fixed-point coordinates, rounding and overflow behavior.
Prove one scalar update against that definition. Then measure whether a
faster implementation preserves the result, recording proof effort alongside
simulation throughput.
