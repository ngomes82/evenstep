# Evenstep engineering targets

Evenstep uses a fixed 60 Hz step and signed Q16.16 arithmetic on a scalar
CPU. We check replayability, performance and contact quality separately.
The following targets guide future changes. We have yet to benchmark
Evenstep against other engines under matched conditions.

## What to measure

| Domain | Current implementation | Next design decision and evidence required |
| --- | --- | --- |
| Time and arithmetic | 60 Hz, signed fixed point, wide intermediate products, RK4 and semi-implicit Euler | Keep integrators replaceable. Measure position, speed and energy error against closed-form motion over long runs. Cover saturation, very small inertia and near-zero angular speed. |
| Broad phase and queries | Replaceable AABB trees, conservative swept bounds, deterministic ray and box casts, point, disk and rectangle intersections, and an exhaustive replay reference | Compare tree and spatial hash update cost, candidate counts, allocations and memory on sparse, mixed-size, clustered and fast scenes. Measure the benefit of shortening closest-hit traversal as hits arrive. |
| Geometry and contact caching | Boxes, circles, capsules, convex polygons, compound bodies and terrain chains. Clipped contacts retain impulses by feature ID. | Measure distance errors on rounded shapes. Track cache survival, normal continuity and penetration as a box slides past a corner or across a terrain seam. |
| Continuous collision | Swept pair intervals including translation, spin, gravity and torque. Limited islands stop at a safe prefix. | Count missed hits, false hits, impact time error, interval visits and lost simulation time separately. Include very thin targets, grazing motion, full turns, direction reversals and interacting fast pairs. Use analytic time-of-impact fixtures and an independent high-precision oracle for new shape types. |
| Contact solver | Coupled normal loads and a shared tangent impulse per rigid contact face, warm starting and separate position correction | Compare sustained stacks at equal CPU cost using more solver iterations versus shorter substeps and compliant constraints. Measure overlap, jitter, island sleep time and energy injection. Keep the simple analytic impact cases as hard checks. |
| Materials and joints | Restitution, static and dynamic [friction](../tests/check_friction.py), rolling resistance and [joint constraints](engine.md#joints-motors-and-substepping) share the contact solver. | Measure creep and breakaway on inclines. Track drift and motor work under mass ratios from 1 to 1000. |
| Activation and events | Persistent contacts, stable IDs, island sleep and wake, local CCD limits, contact and impact events | Profile incremental merges, deferred splits and separate sleeping storage. Require unaffected islands to finish each tick. Check event ordering for contacts that appear and vanish within a tick. |
| Determinism and rollback | Stable pair traversal, independent process comparisons, [snapshots, forks and rewind](engine.md#snapshots-and-rollback) | Compare every tick across compiler versions, CPU types and worker counts before claiming portability. Restore mid-impact sequences and require exact replay of the remaining ticks. |
| Parallelism and hardware | Scalar CPU, reusable world buffers, inline joint caches and [step profiles](performance.md) | Measure active-array compaction and batching before changing traversal order. Use stable graph coloring for independent constraints. Require identical per-tick state before enabling parallel, SIMD or GPU backends. Measure sustained simulation steps per second and memory per active body. |
| Formal verification | [Contracts and proofs](verification.md) for arithmetic, bounds, linear CCD, solver operations and loop invariants. CI also checks deliberately incorrect implementations. | Bound residual error after a fixed number of solver iterations. Establish when a rotating sweep can safely exclude a collision. |
| Library and delivery | Public Rattle target, separate CLI consumer, proof-enabled builds and versioned module and library archives | Track data format and API changes in the [changelog](../CHANGELOG.md). Exercise clean downstream builds, supported compiler revisions and replay compatibility. |

## Reference points

- [Box2D collision documentation](https://box2d.org/documentation/md_collision.html)
  describes its dynamic tree, distance queries, manifolds and rotational
  limitations of time-of-impact tests. Use the same inputs for translational
  and rotational sweeps and report the two categories separately.
- [Box2D simulation](https://box2d.org/documentation/md_simulation.html)
  documents island management, contact events, Coulomb friction and
  substeps. [Solver2D](https://box2d.org/posts/2024/02/solver2d/) compares
  solver strategies for difficult contacts. Evaluate their accuracy and
  cost together before replacing the existing block solver.
- [Box2D friction mixing](https://box2d.org/documentation/md_simulation.html)
  uses the geometric mean. Evenstep mixes each coefficient independently.
  Compare [Box2D's accumulated contact impulses](https://github.com/erincatto/box2d/blob/main/src/contact_solver.c)
  and [PhysX static and dynamic friction](https://nvidia-omniverse.github.io/PhysX/physx/5.4.1/docs/RigidBodyDynamics.html#friction-and-restitution)
  when evaluating slip, rest and the cost of solving a contact patch.
- [Rapier CCD](https://rapier.rs/docs/user_guides/rust/rigid_body_ccd/)
  distinguishes dynamic sweeps from static sweeps and describes its
  impact budget. Record the enabled body classes and allowed CCD substeps
  in every comparison.
- [Box2D determinism](https://box2d.org/posts/2024/08/determinism/) and
  [Rapier determinism](https://rapier.rs/docs/user_guides/rust/determinism/)
  distinguish the guarantees associated with platform and execution
  configuration. Record each tested configuration with the replay results.

## Comparison protocol

1. Run `docker compose run --rm rattle bash /tests/check-rattle.sh --bench`.
   The [benchmark scenes](../tests/bench_rigid.py) specify all initial
   values in raw units. Each JSON row includes separate end-to-end and
   step-only timings, final tree quality, retained capacity and all-tick
   broad-phase, CCD and solver counts. Small scenes also report the first
   tick when every body sleeps. See the [profiling guide](performance.md)
   for sampling, scope and repeatability checks.
2. For cross-engine measurements, port those scenes to version-pinned
   Box2D and Rapier 2D runners. Divide physical inputs by 65,536. Match
   mass, center inertia, gravity, zero friction, restitution, bounce
   thresholds, sleep policy and 1/60 second ticks. Document any setting
   that cannot be matched. Run the default configuration and a matched
   accuracy configuration separately.
3. Time just the step loop in each engine on the same machine with fixed
   thread counts. Exclude builds, process startup, scene setup and output.
   Warm up with a separate world and recreate the starting state for every
   sample. Record at least 30 samples, median and p95, toolchain, engine
   commit, compiler flags and hardware. Report high-percentile step latency,
   memory and worst penetration alongside throughput.
4. Publish a comparison only for shared workloads with matched behavior.
   Treat a missed collision, unexpected time loss or replay mismatch as
   a correctness failure. Compare different engines against analytic
   tolerances. Require byte-identical results across repeated Evenstep
   runs of the same configuration. Keep raw results so a future change
   can be compared against the same workloads.
