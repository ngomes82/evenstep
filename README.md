# Evenstep

**Evenstep is a deterministic 2D rigid-body physics engine written in [Rattle](https://github.com/anthropics/rattle).**
Use the library or the headless replay CLI to build a world, advance it
one tick at a time and try different actions from the same checkpoint.

[Library guide](docs/engine.md) · [Replay CLI](docs/replay.md) · [Viewer](tools/viewer/README.md) · [AI agents](#ai-agents) · [Verification](docs/verification.md) · [Changelog](CHANGELOG.md)

The simulation runs at 60 Hz with fixed-point arithmetic and stable
collision ordering. Games can read body poses directly. For rollback
and AI planning, fork a snapshot into independent simulations and compare
state hashes tick by tick.

Evenstep explores **formal verification of real-time systems whose state
changes every tick**. A single impact can wake a stack,
move a platform and break a joint. Which guarantees survive when we change
the solver, data layout or execution order?

![Evenstep viewer showing a resting tower, contact normals and the inspector for body 0](tools/viewer/example.png)

## Try the viewer

Run these examples from the repository root. The pinned Rattle toolchain
uses Linux x86-64 with AVX2 and Docker Compose v2. On Windows, use WSL2
with Linux containers. The viewer also needs Python 3.10+ and a browser.
The first build downloads dependencies.

```sh
python3 tools/viewer/serve.py
```

Open [localhost:8765](http://127.0.0.1:8765/). Pause with **Space**, select
body 0, and use **←** and **→** to step through tick 240. The
[scene script](tools/viewer/tower-strike.txt) kicks the box above its center
of mass. Watch its angular velocity change before it hits the tower.

Stop the server with **Ctrl+C**. To explore a mechanism, run
`python3 tools/viewer/serve.py --demo robotic-arm` and reload the page.
The [viewer guide](tools/viewer/README.md) includes more scenes and controls.

## What you can simulate

| Area | Features |
| --- | --- |
| [Bodies and motion](docs/engine.md#body-types-and-moving-platforms) | Dynamic, static and kinematic bodies, rotation, gravity scaling, damping, forces, torque, impulses and moving platforms |
| [Integration](docs/engine.md#integration) | Constant-acceleration RK4 by default, semi-implicit Euler or a custom integrator |
| [Geometry](docs/engine.md#shapes-and-filters) | Boxes, circles, capsules, convex and rounded polygons, compound colliders, concave outline decomposition and terrain chains |
| [Collision detection](docs/engine.md#continuous-collision-detection) | Dynamic AABB trees, continuous sweeps for fast and rotating bodies, collision filters, sensors and contact events |
| [Contact response](docs/engine.md#static-and-dynamic-friction) | Restitution, static and dynamic friction, rolling resistance, conveyor belts, one-way surfaces, stacking and sleeping islands |
| [Joints and control](docs/engine.md#joints-motors-and-substepping) | Hinges, sliders, springs, ropes, welds, wheels and gears, with motors, servos, break limits, axis locks and substeps |
| [Queries and edits](docs/engine.md#raycasts-box-casts-and-spatial-queries) | Raycasts, box casts, overlap and distance queries, plus [runtime creation and removal](docs/engine.md#edit-a-running-world) of bodies and colliders |
| [Snapshots and rollback](docs/engine.md#snapshots-and-rollback) | Independent forks, binary checkpoints, bounded history, rewind and state hashes |

## Use the library

Evenstep is a Bazel module for [Rattle](https://github.com/anthropics/rattle),
served by the community registry [Rattle on Legs](https://rattle.onle.gs/m/evenstep/).
Three lines in `MODULE.bazel` make the public crate available as
`@evenstep//engine:evenstep`, together with its specifications and proofs:

```starlark
bazel_dep(name = "evenstep", version = "0.8.17")
bazel_dep(name = "rattle")
local_path_override(module_name = "rattle", path = "/path/to/rattle/rattle")
```

Rattle is in no registry, so that override names a checkout of
[Rattle 3237c1496](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)
whose `./bootstrap.sh` has built `rattle/build/rattle`. Add the registry to
`.bazelrc` to resolve `evenstep` itself, or attach the release archive with
`archive_override`. The [library guide](docs/engine.md#use-evenstep-as-a-rattle-library)
shows both, and the [replay executable](engine/replay/BUILD.bazel) is a
working consumer.

### Compare two actions

Drop a unit box from a height of three units under gravity of −10 units/s².
Give one copy a sideways impulse and let the other fall straight down.
Both worlds start with identical bodies, geometry and gravity.

Evenstep uses signed Q16.16 values. **65,536 represents one unit** and
32,768 represents half a unit. Positive Y points up. Each rigid body has
a matching `Spin` entry containing its initial angle and angular velocity.

```rust
use evenstep::{Aabb, Body, Spin, World};

fn compare() -> Option<(i32, i32)> {
    let mut bodies = Vec::new();
    bodies.push(Body {
        position: (0, 196608), velocity: (0, 0),
        half_size: (32768, 32768), mass: 65536, restitution: 0,
    });
    let mut spins = Vec::new();
    spins.push(Spin::new(0, 0));
    let mut walls = Vec::new();
    walls.push(Aabb { x: (-327680, 327680), y: (-65536, 0) });

    let mut baseline = World::new_rigid(bodies, spins, walls, -655360)?;
    let mut pushed = baseline.fork();
    pushed.impulse(0, 65536, 0)?;

    for _ in 0..60 {
        baseline.step();
        pushed.step();
    }
    Some((baseline.body(0)?.position.0, pushed.body(0)?.position.0))
}

#[unconfined]
fn main() -> u8 {
    let Some((a, b)) = compare() else { return 1; };
    println!("Final X positions in raw units are {} and {}", a, b);
    0
}
```

After one simulated second, the first box should still be at X = 0.
The pushed box should be about one unit to the right. Friction defaults
to zero. Try [adding friction](docs/engine.md#static-and-dynamic-friction)
before the fork to see how much of the slide happens after landing.

See [running the example](docs/engine.md#run-the-readme-example) for the
Bazel target. For longer experiments, use [rollback history](docs/engine.md#branch-a-world-in-rattle)
to revisit a tick or send a snapshot to another process.

## Run the same scene from the command line

This runs the pushed branch using the repository's replay executable.
It prints the final frame as CSV and saves a checkpoint for inspection.

```sh
mkdir -p build
docker compose run --rm -T -v "$PWD/build:/snapshots" rattle \
  bazel --batch run //engine/replay -- \
  rigid-final --hashes --save 60 /snapshots/drop.evs -655360 60 1 \
  0 196608 0 0 32768 32768 65536 0 0 0 \
  -327680 -65536 327680 0 at 1 impulse 0 65536 0

python3 tools/snapshot.py build/drop.evs --observations
```

The `B` row starts with tick, body ID, X and Y. The `HS` row includes the
state hash. For the unpushed branch, remove `at 1 impulse 0 65536 0` and
change the filename to `baseline.evs` to keep both runs. Use `rigid` in
place of `rigid-final` to see every tick.

The [replay reference](docs/replay.md) explains scene arguments, scheduled
actions and CSV records. The [snapshot guide](tools/SNAPSHOTS.md) covers
Python access, JSON export and comparing two checkpoints.

## AI agents

For headless experiments, [save a world once and try two actions](docs/engine.md#save-once-try-two-actions).
Use [Python observations](tools/SNAPSHOTS.md#python-access) to score each
rollout and keep the original checkpoint to reproduce it.

For work on the engine, start with [AGENTS.md](AGENTS.md). It maps the
source files, simulation rules and checks. In Codex, open this repository
and try one of these prompts. Each skill also works as a standalone guide.

| Skill | Example prompt |
| --- | --- |
| [Simulation](.agents/skills/evenstep-simulation/SKILL.md) | `$evenstep-simulation Compare two impulses from the same snapshot and report where the box lands.` |
| [Formal verification](.agents/skills/evenstep-verification/SKILL.md) | `$evenstep-verification Trace the friction budget from the solver contract to its AnTT proof and negative test.` |
| [Profiling](.agents/skills/evenstep-profiling/SKILL.md) | `$evenstep-profiling Compare the latest benchmark to baseline v5 and explain the slowest phase in the tower scene.` |

## Test, verify and profile

| Task | Command |
| --- | --- |
| Run the Python reference checks | `docker compose run --rm reference` |
| Build with proofs and run the replay suite | `docker compose run --rm -T rattle` |
| Build the library and check its proofs | `docker compose run --rm -T rattle bazel --batch build //engine:evenstep` |
| Report explicit contracts by module | `python3 tools/verification.py engine` |
| Check that incorrect implementations fail verification | `docker compose run --rm -T rattle python3 -B /tests/check_verification.py` |
| Benchmark a tower settling | `docker compose run --rm -T rattle bash /tests/bench.sh --scene tower --backend tree` |
| Profile the same workload by phase | `docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene tower` |

[Benchmarks](docs/performance.md) write JSON Lines to `benchmarks/`.
The [phase profiler](tools/profiler/README.md) writes an interactive HTML
report and raw data to `benchmarks/profiles/`. The viewer and profiler
run separately from the library.

## Research goals

The [specifications](engine/specs/Lib.antt) and [proofs](engine/proofs/Lib.antt)
start with properties we can state precisely. For example, expanding two
touching boxes must preserve contact. A friction impulse must fit the
normal loads that the solver actually returns. The [verification guide](docs/verification.md)
explains how Rattle checks those claims and what the coverage report counts.

Several questions remain open.

- How much constraint error can remain in a stack after a fixed number of solver passes?
- When can a continuous sweep safely rule out a collision between samples of a rotating box?
- Can future parallel, SIMD and GPU implementations reproduce the scalar CPU state at every tick?

The current implementation runs on a single CPU thread. Replays exercise
whole scenes, while formal guarantees cover selected operations. The
[engineering targets](docs/engine-direction.md) describe how to evaluate
future implementations.

Rattle and AnTT are [research previews](https://github.com/anthropics/rattle#security-considerations).
Use trusted code and a private build cache.

## License

Evenstep is released under the [MIT license](LICENSE). The library, replay
CLI, viewer, profiler and scripts in this repository share the same terms.
Rattle and AnTT are separate projects with their own licenses; the pinned
toolchain and its dependencies keep their own notices.
