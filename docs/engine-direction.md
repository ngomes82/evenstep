# Evenstep engineering targets

The reference implementation is a fixed-step, scalar, Q16.16 box simulator.
Its first contract is replayability. Speed and contact quality are separate
measurements. The following targets guide future changes. Comparative results
against other engines are still unmeasured.

## What to measure

| Domain | Current implementation | Next design decision and evidence required |
| --- | --- | --- |
| Time and arithmetic | 60 Hz, signed fixed point, wide intermediate products, RK4 and semi-implicit Euler | Keep integrators replaceable. Measure position, speed and energy error against closed-form motion over long runs. Cover saturation, very small inertia and near-zero angular speed. |
| Broad phase and queries | Replaceable AABB trees, conservative swept bounds, deterministic ray and box casts, point, disk and rectangle intersections, and an exhaustive replay reference | Compare tree and spatial hash update cost, candidate counts, allocations and memory on sparse, mixed-size, clustered and fast scenes. Measure the benefit of shortening closest-hit traversal as hits arrive. |
| Geometry and contact caching | Axis-aligned walls, rotating rectangles, four separating axes, clipped one- or two-point contacts, cached impulses | Keep specialized box and circle paths. Evaluate support mapping and distance queries for general convex shapes. Track cache survival, normal continuity and penetration as a box slides past a corner. |
| Continuous collision | Swept pair intervals including translation, spin, gravity and torque. Limited islands stop at a safe prefix. | Count missed hits, false hits, impact time error, interval visits and lost simulation time separately. Include very thin targets, grazing motion, full turns, direction reversals and interacting fast pairs. Use analytic time-of-impact fixtures and an independent high-precision oracle for new shape types. |
| Contact solver | Coupled normal loads and a shared tangent impulse per rigid contact face, warm starting and separate position correction | Compare sustained stacks at equal CPU cost using more solver iterations versus shorter substeps and compliant constraints. Measure overlap, jitter, island sleep time and energy injection. Keep the simple analytic impact cases as hard checks. |
| Materials and joints | Restitution, angular inertia and two-coefficient Coulomb friction on rigid bodies and walls. [Replay checks](../tests/check_friction.py) cover breakaway, stopping distance and impact momentum. | Measure creep and breakaway on inclines once rotated static surfaces are available. Add joints with limits and motors using the same island graph. Track drift and motor work under mass ratios from 1 to 1000. |
| Activation and events | Persistent contacts, stable IDs, island sleep and wake, local CCD limits | Profile incremental merges, deferred splits and separate sleeping storage. Require unaffected islands to finish each tick. Add ordered begin, end, impact and sensor events, including contacts that appear and vanish within a tick. |
| Determinism and rollback | Stable pair traversal and independent process comparisons | Compare every tick across compiler versions, CPU types and worker counts before claiming portability. Snapshot poses, velocities, pending inputs, cached impulses, sleep state and ID allocation. Restore mid-impact sequences and require exact replay of the remaining ticks. |
| Parallelism and hardware | Scalar CPU and repeated scans, with temporary allocations per sweep | Profile scratch reuse, contiguous active arrays and batching first. Use stable graph coloring for independent constraints. Require identical per-tick state before enabling parallel, SIMD or GPU backends. Measure sustained simulation steps per second and memory per active body. |
| Library and delivery | Public Rattle target, separate CLI consumer, proof-enabled builds and versioned source and library archives | Track data format and API changes explicitly. Exercise clean downstream builds, supported compiler revisions and replay compatibility. Report which numerical routines have formal contracts separately from the coverage of replay tests. |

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
   values in raw units. Each JSON row includes the backend, five measured
   durations, their median, tree quality and broad-phase and CCD counts.
   Small scenes also report the first tick when every body sleeps.
   Large grids record the last tick's counters only, as indicated by
   `counter_scope`.
   The timing includes launcher startup and final CSV output. Use it to
   detect changes to Evenstep on the same host.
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
