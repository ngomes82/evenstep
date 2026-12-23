# Working on Evenstep

Evenstep is a deterministic 2D rigid-body physics engine written in Rattle.
The research goal is to maintain machine-checked properties as the simulation,
solver and data layout evolve. The [README](README.md) introduces the library.

## Choose a workflow

| Task | Repository skill |
| --- | --- |
| Build a scene, inspect a tick, compare actions or reproduce a rollback bug | [`$evenstep-simulation`](.agents/skills/evenstep-simulation/SKILL.md) |
| Add a contract, debug an AnTT proof goal or check verification coverage | [`$evenstep-verification`](.agents/skills/evenstep-verification/SKILL.md) |
| Compare benchmark runs, investigate a slow frame or measure a change | [`$evenstep-profiling`](.agents/skills/evenstep-profiling/SKILL.md) |

Read the relevant skill directly if your client does not load skills. Run
commands from the repository root. The pinned toolchain uses Docker Compose
v2 and Linux x86-64 with AVX2. On Windows, use a WSL2 shell with Linux containers.

## Find the code

Start with the [public exports](engine/src/lib.rt). The library lives in
`engine/src/`. The [replay CLI](engine/replay/) is a separate consumer.

| Area | Entry points under `engine/src/` |
| --- | --- |
| World construction, tick order, edits and sleep | [`scene.rt`](engine/src/scene.rt) defines `World` and `IndexedWorld::step_with`. Follow rigid steps into [`rigid.rt`](engine/src/rigid.rt). |
| Motion and integration | `body_motion.rt`, `integrator.rt`, `motion.rt`, `rotation.rt` |
| Candidate pairs, tree storage and spatial queries | `broad_phase.rt`, `tree.rt`, `query.rt` |
| Collider geometry and continuous collision detection (CCD) | `collider.rt`, `obb.rt`, `convex.rt`, `rounded.rt`, `terrain.rt`, `ccd.rt` |
| Contacts and constraints | `contacts.rt`, `rigid_solver.rt`, `joint_solver.rt`, `constraints.rt` for axis-aligned worlds |
| Checkpoints, validation and state hashes | `snapshot.rt`, `snapshot_check.rt` |
| Work counters and instrumented builds | `profile.rt`, [`tools/profiler/`](tools/profiler/) |

The repository is also a Bazel module. [MODULE.bazel](MODULE.bazel) declares
`evenstep` and depends on `rattle`, and every BUILD file and script refers to
it as `//engine:evenstep`, or `@evenstep//engine:evenstep` from another
module. Load the rules as `@rattle//bazel:rules.bzl` and depend on
`@rattle//library/std`; that keeps `engine/` building both as this module and
when Compose mounts it in Rattle's workspace. Keep the `version` in
`MODULE.bazel` equal to [VERSION](VERSION): the release workflow refuses to
publish when they disagree.

## Preserve simulation semantics

- A tick is 1/60 second. Signed Q16.16 uses 65,536 raw units per unit.
  Positive Y is up and positive angles are counterclockwise in radians.
  Preserve rounding, widening and saturation when simplifying arithmetic.
- Keep body and collider IDs stable. Preserve deterministic pair ordering,
  tie breaks and event order when changing traversal or storage.
- Touching bounds are candidates. Strict penetration uses a different
  predicate. Keep CCD limits observable when an island stops early.
- For new persistent state, check fork, save, restore, validation and hash
  behavior together. Keep temporary buffers and timing out of snapshots
  and hashes. See [checkpoint contents](tools/SNAPSHOTS.md#what-a-checkpoint-preserves).
- Describe proof claims at the scope of the actual contracts. A solver
  operation can have a proof while stack convergence remains an open question.

## Check a change

- For physics changes, capture the smallest failing scene and add a regression
  to the relevant [replay check](tests/). Check its registration in
  [`check-rattle.sh`](tests/check-rattle.sh). Run `docker compose run --rm -T rattle`
  for the proof-enabled build and replay suite.
- For contracts, run the [proof build and negative checks](docs/verification.md#check-the-proofs).
  The contract inventory counts declarations. Report proof results separately.
- For performance changes, compare matching scenes and verify state hashes
  before interpreting timings. Keep the original baseline intact.
- Update the [library guide](docs/engine.md) for public API changes and
  the [replay reference](docs/replay.md) for CLI changes. Record release
  notes in [CHANGELOG.md](CHANGELOG.md). [VERSION](VERSION) controls releases.
  Change it only for a requested version bump.
- Report what you checked and any checks left to run. Respect requests to
  leave compilation, testing, staging or commits to the user.
