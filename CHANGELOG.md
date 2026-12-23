# Evenstep changelog

[Project overview](README.md) · [Library guide](docs/engine.md) · [Published releases](https://github.com/ngomes82/evenstep/releases)

This history follows the project versions in the source tree. See
[VERSION](VERSION) for this checkout and [release packaging](docs/verification.md#builds-and-release-packages)
for the files distributed with a release.

## v0.8.17 · Bazel module packaging

- Published Evenstep as a Bazel module. `MODULE.bazel` declares `evenstep`
  0.8.17 and depends on `rattle`, so another module depends on
  `@evenstep//engine:evenstep` instead of vendoring a commit. Added `.bazelrc`,
  `user.bazelrc.example` and `REPO.bazel` for the Rattle override.
- Link the crate rules and the standard library through `@rattle//...`. The
  `engine/` package stays reachable as `//engine:evenstep` both inside this module and
  when mounted in Rattle's workspace, and the replay, profiler, viewer and
  test scripts follow the new label.
- Releases add `evenstep-<version>.tar.gz`, a plain `git archive` of the tag
  that a Bazel registry can serve. The workflow refuses to publish when
  `MODULE.bazel` and `VERSION` disagree.
- Released Evenstep under the [MIT license](LICENSE). All release archives
  include the license.

## v0.8.16 · Formal verification foundations

- Added mathematical specifications for fixed-point conversion, rounding,
  saturation, RK4 and semi-implicit Euler integration.
- Added contracts for inclusive and strict overlap, swept and predictive
  bounds, linear collision times, collider slots and proxy block indexing.
- Extended verification to normal loads, friction search termination,
  pressure splits, contact cache resets, joint limits and motor ramps.
- Added a [contract inventory](tools/verification.py) and six
  [negative proof checks](tests/check_verification.py) to CI. The
  [verification guide](docs/verification.md) explains the scope of the proofs.
- Added [agent guidance](AGENTS.md) and [repository skills](README.md#ai-agents)
  for simulation, formal verification and profiling.

## v0.8.15 · Performance and profiling

- Added per-step work counts, memory statistics, repeatable
  [benchmarks](docs/performance.md) and a standalone [phase profiler](tools/profiler/README.md).
- Reused scratch buffers, collider transforms, contact geometry and prepared
  constraint rows. Kept reusable storage and timing data outside state hashes.
- Grouped bounds and motion data into 32-slot blocks, staggered predictive
  tree updates and added an analytical sweep for translating axis-aligned boxes.
- Improved resting contact handling and stack settling. An unchanged solver
  pass can finish early. The snapshot format remains EVSN 2.

## v0.8.14 · Advanced constraints

- Added [wheel suspension and gears](docs/engine.md#wheel-suspension-and-gears),
  breakable joints, brakes, acceleration ramps and speed-limited servos.
- **Snapshot compatibility.** EVSN format 2 stores the additional joint
  state. The engine and inspector can read format 1. Rebuild hash baselines
  after upgrading because the format version and new fields affect the hash.

## v0.8.13 · Snapshots and rollback

- Added [world forks, checkpoint history and rewind](docs/engine.md#snapshots-and-rollback),
  binary EVSN snapshots, restoration and state hashing.
- Added a [Python inspector](tools/SNAPSHOTS.md) for body tables, observation
  matrices, JSON export and checkpoint comparisons.

## v0.8.12 · Contact materials and impact events

- Added [conveyors, rolling resistance and one-way platforms](docs/engine.md#surface-motion-and-rolling-resistance).
- Added pair-specific pre-solve rules and impact events with a configurable speed threshold.

## v0.8.11 · Body types and moving platforms

- Added [dynamic, static and kinematic motion](docs/engine.md#body-types-and-moving-platforms),
  moving platforms, force application, damping and per-body gravity scaling.

## v0.8.10 · Geometry tooling

- Added [automatic convex decomposition](docs/engine.md#automatic-convex-decomposition)
  for ordered outlines, with validation, optional simplification and internal seam handling.

## v0.8.9 · Terrain and runtime editing

- Added directed [terrain chains](docs/engine.md#build-a-chain) with neighbor-aware
  contact normals to prevent spurious collisions at shared vertices.
- Added [runtime creation and removal](docs/engine.md#edit-a-running-world) of
  bodies, colliders, sensors and static rectangles with stable IDs.

## v0.8.8 · Compound bodies

- Added [multiple colliders per body](docs/engine.md#compound-bodies-and-multiple-colliders),
  local transforms, aggregate mass and inertia, and per-collider filtering and queries.

## v0.8.7 · Convex and rounded polygons

- Added [convex hulls, rounded polygons and mass properties](docs/engine.md#convex-and-rounded-polygons),
  separating-axis contact generation and GJK distance queries.

## v0.8.6 · Joints and substeps

- Integrated [joint constraints](docs/engine.md#joints-motors-and-substepping)
  with the contact solver. Added motors, servos, limits, motion locks and substepping.

## v0.8.5 · Filters, sensors and round shapes

- Added circles, capsules, [collision filters and sensors](docs/engine.md#shapes-and-filters),
  plus events for contact transitions.

## v0.8.4 · Spatial queries and visualization

- Added [raycasts, box casts and overlap queries](docs/engine.md#raycasts-box-casts-and-spatial-queries).
- Added the standalone [simulation viewer](tools/viewer/README.md) for inspecting live and recorded replays.

## v0.8.3 · Replaceable broad phase

- Added a [dynamic AABB tree](docs/engine.md#replaceable-broad-phase), a public
  broad-phase interface and an exhaustive reference backend.

## v0.8.2 · Friction

- Added [static and dynamic friction](docs/engine.md#static-and-dynamic-friction),
  material mixing and persistent tangential impulses.

## v0.8.1 · Continuous collision stability

- Extended sweeps to accelerated trajectories, isolated safety limits by
  island and added diagnostics for early stops.
- Made the repository version file drive release creation.

## v0.8 · Continuous collision detection

- Added [continuous sweeps](docs/engine.md#continuous-collision-detection)
  for fast-moving and rotating boxes, including multiple impacts within a tick.
- Added CI builds and packaging for the Rattle library and its source.

## Earlier milestones

| Version | Change |
| --- | --- |
| v0.7 | Added rotation, angular inertia, torque and oriented box collisions. |
| v0.6 | Added persistent contacts, stacking, islands, sleeping and wake propagation. |
| v0.5 | Added mass, restitution, constant-acceleration RK4 and a custom integrator interface. |
| v0.4 | Added collisions and momentum transfer between moving bodies. |
| v0.3 | Added gravity and collision response against static rectangles. |
| v0.2 | Added signed fixed-point motion. |
| v0.1 | Established the headless Rattle workspace and the first CPU replay fixture. |
