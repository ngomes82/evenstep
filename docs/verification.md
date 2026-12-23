# Verification and testing

[Project overview](../README.md) · [Library and simulation guide](engine.md) · [Changelog](../CHANGELOG.md)

Run all commands from the repository root. The [proof build](#check-the-proofs)
checks the runtime contracts. The [replay suite](#build-and-check-rattle)
exercises complete scenes. A [Python reference check](#quick-cpu-check)
is available without the Rattle compiler.

## Formal verification

Consider a box just touching a platform. The broad phase must keep the
pair as a candidate, while scene validation must allow the box to start
there. The [interval specifications](../engine/specs/Lib.antt) express those
two rules with inclusive and strict comparisons. The
[padding proof](../engine/proofs/Lib.antt) shows that replacing each interval
with an enclosing interval preserves contact. Applying it on both axes
explains why extra padding cannot separate an overlapping pair.

| Area | What the contracts ask Rattle to check |
| --- | --- |
| [Fixed-point motion](../engine/src/motion.rt) and [conversions](../engine/src/obb.rt) | Displacements truncate toward zero before addition. Positions saturate at the signed 32-bit limits. Conversion from sweep coordinates rounds half ties toward positive infinity. |
| [Built-in integrators](../engine/src/integrator.rt) | For constant acceleration, `rk4_axis` and `euler_axis` return the specified full-tick displacement slope and end velocity for the requested duration. |
| [Bounds](../engine/src/broad_phase.rt) and [tree padding](../engine/src/tree.rt) | A union encloses both inputs, a translation sweep encloses both endpoints, and predictive padding retains the original bounds. |
| [Linear CCD](../engine/src/ccd.rt) | The slab routine implements integer entry rounding. A positive hit time is within the remaining duration, equals the later axis entry and passes both slab checks. |
| [Collider IDs](../engine/src/collider.rt) and [proxy lanes](../engine/proofs/Invariants.antt) | Appending preserves existing parts, lookup reverses the primary-slot offset, and a 32-lane scan emits at most 32 IDs. |
| [Contact impulses](../engine/src/rigid_solver.rt) | Separating and below-threshold contacts get no bounce target. Normal loads stay nonnegative, single-point contacts leave the second load at zero, and accepted stack pressure splits sum to the requested load. |
| [Friction](../engine/src/rigid_solver.rt) | The search terminates and the returned tangent impulse fits the budget of the returned normal loads. Sliding and reattachment use the dynamic limit. Rolling resistance caps the accumulated angular impulse. |
| [Joint limits and motors](../engine/src/joint_solver.rt) | With ordered limits, projected impulses stay in range. Equal limits prescribe the impulse. A nonnegative ramp step moves toward the target without overshooting it. |
| [Cached contacts](../engine/src/contacts.rt) | Clearing a contact resets the impulses, solved load and sliding flag while preserving body and collider IDs, geometry and friction coefficients. |

The `.rt` files bind these rules to the runtime with `requires` and
`ensures`. Callers must establish the preconditions. Postconditions describe
what holds on return. `#[total]` additionally asks Rattle to check termination
and freedom from panics under those preconditions. The build uses the core
proof tactic alongside the [explicit proofs](../engine/proofs/Lib.antt) and
[loop invariants](../engine/proofs/Invariants.antt). For example, the
`tick_residual` proof bounds the rounding error in one axis of free
motion. Before saturation, truncation loses less than one raw unit
(1/65,536 of a world unit) per tick.

### What can we prove about one solver pass?

Imagine a box resting on two corners. A trial friction impulse can lift
one corner, changing the normal loads and the friction budget. With a
coefficient of ½, a total load of 10 permits a tangent impulse of 5. If
the trial reduces the load to 6, only 3 is admissible. Checking against
the old load would accept too much friction.

The [search invariant](../engine/proofs/Invariants.antt) keeps the accepted
impulse together with the pair of loads that justifies it. Rejecting a
trial preserves that pair. The termination proof also accounts for the
first probe, which can be zero before the search interval starts shrinking.

The [projection proofs](../engine/proofs/Lib.antt) cover a different question.
With fixed limits, projecting a value twice gives the same result as
projecting it once. Projection also cannot increase the distance between
two trial values. Other contacts can change the next trial and its limits,
so convergence of a whole stack remains an open problem.

These guarantees cover individual operations. Proving that every tree
traversal visits every relevant pair, that CCD never misses an impact or
that the entire world step is deterministic remains open. Replays still
exercise those behaviors, including custom integrators and rotating shapes.

### Check the proofs

Run from the repository root. The first command builds the library with
proofs enabled. The second prints the per-module contract inventory.
The third builds an unchanged temporary copy, then checks six deliberately
incorrect implementations. They change the tick rate, count touching as
penetration, delay slab entry, reverse a limit comparison, stall the
friction search on adjacent integers and accept an over-budget impulse.
The mounted engine sources stay read-only.

```sh
docker compose run --rm -T rattle bazel --batch build //engine:evenstep
python3 tools/verification.py engine
docker compose run --rm -T rattle python3 -B /tests/check_verification.py
```

CI publishes the [inventory](../tools/verification.py) in the build summary
and runs the [negative checks](../tests/check_verification.py) before packaging.
The inventory counts functions with explicit contracts and flags missing
solver clauses by name. A successful proof build establishes the stated
properties. The [replay suite](../tests/check-rattle.sh) runs with
`docker compose run --rm -T rattle`, which includes the proof build.
The inventory and negative checks run separately.

## Quick CPU check

From the repository root, run the reference tests with Docker Compose.

```sh
docker compose run --rm reference
```

With Python 3.10 or newer, the same check runs directly.

```sh
python3 -B tests/test_replay.py
```

The [reference](../tests/test_replay.py) uses closed-form arithmetic for constant
motion and measures the distance to each obstacle for gravity replays.
The [dynamics fixtures](../tests/dynamics_reference.py) use exact fractions and
known impact times to check integration and collision response.
Run the separate compiler check below to test the Rattle code itself.

## Build and check Rattle

Use Linux on x86-64 with AVX2 and Docker Compose v2. On Windows, use Linux
containers with WSL2. Compose uses the pinned Rattle Toolchain 0.1 image.
The first Bazel build needs network access for dependencies.

```sh
docker compose run --rm rattle
```

Compose mounts [engine/](../engine) read-only as the
`//engine` package inside Rattle's Bazel workspace and retains a local cache.

The [runner](../tests/check-rattle.sh) checks the reference, builds with proofs
enabled and compares independent runs of the [motion](../tests/check_motion.py),
[stacking and sleep](../tests/check_scene.py), [rotation](../tests/check_rotation.py)
and [continuous collision](../tests/check_ccd.py) replays. The
[stability checks](../tests/check_stability.py) cover acceleration reversals,
island limits, momentum, kinetic energy and seeded stress cases.
The [friction checks](../tests/check_friction.py) cover breakaway, stopping
distance, material mixing, wake behavior and tangential impact response.
The [joint checks](../tests/check_joints.py) cover lock masks, drive limits,
substep budgets, continuous hinge angles, sliders, ropes, springs and
sleeping or removing connected bodies.
The [advanced joint checks](../tests/check_advanced_joints.py) exercise wheel
travel, gear phase and ratio edits, break loads, brakes, ramps and servo caps.
The [polygon checks](../tests/check_polygons.py) cover hull ordering, mass
and inertia, corner distances, contact IDs, casts and continuous sweeps.
The [compound checks](../tests/check_compounds.py) cover parallel-axis inertia,
sibling exclusion, independent contacts and materials, slot removal,
queries and rotating attachments.
The [terrain checks](../tests/check_terrain.py) cover seams, peaks, back-face
passage and casts. The [runtime checks](../tests/check_runtime.py) cover
ID stability, mass changes, joint anchors, sensor events and static edits.
The [outline checks](../tests/check_outlines.py) cover deterministic partitions,
mass integrals, hidden edges, casts through recesses, CCD and edited seams.
The [body motion checks](../tests/check_body_motion.py) cover type changes,
kinematic sweeps, sleeping riders, joint anchors, drag and force duration.
The rigid checks compare physical replay rows against the exhaustive
backend, allowing work counts to change. The [broad-phase cases](../tests/check_broad_phase.py)
exercise sorted insertion, overlapping walls, edits, sleeping bodies and
rotating sweeps. The [query checks](../tests/check_queries.py) cover filters,
boundaries, thin walls, hit ordering and exact rational reference cases.
To include the optional 10,000-body workloads, run
`docker compose run --rm rattle bash /tests/check-rattle.sh --stress`.

Use `docker compose run --rm rattle bash /tests/check-rattle.sh --bench`
to save optional benchmark results under `benchmarks/`. Small scenes run on both backends.
The 1,024 and 10,000 body grids use the tree. Profiles include every tick
even when the replay only prints the final body poses. The [engineering targets](engine-direction.md)
describe how to evaluate each subsystem against Box2D and Rapier. No
cross-engine performance comparison has been established.

To use another compiler, set `RATTLE_IMAGE` to its image name. For example,
to bootstrap from the [Dockerfile](../docker/Dockerfile) locally, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm rattle
```

Use a private build cache and trusted code only. Rattle and AnTT are
[research previews with known limitations](https://github.com/anthropics/rattle#security-considerations).

## Builds and release packages

The [workflow](../.github/workflows/release.yml) builds and checks every
push to `main`. Successful runs retain downloadable artifacts for seven
days. Adding or increasing the repository [VERSION](../VERSION) file in
`MAJOR.MINOR.PATCH` format also publishes a GitHub release for the pushed
commit. A version such as `0.8.17` produces the tag `v0.8.17`. Unchanged
versions skip publishing. Existing tags and published artifacts are never
replaced. The workflow refuses to publish unless
[MODULE.bazel](../MODULE.bazel) declares the same `version`, because a registry
checks that the archive's module matches the entry.

Each release includes two assets and `SHA256SUMS`:

- `evenstep-0.8.17.tar.gz`, the Bazel module: a plain `git archive` of the
  tag with the prefix `evenstep-0.8.17/`, so it is the archive a registry can
  serve and a consumer can attach with `archive_override` or `bazel_dep`.
- `evenstep-v0.8.17-linux-amd64.tar.gz`, the six Rattle library files in
  `evenstep/lib/` with the toolchain revision in `evenstep/toolchain.txt`.

Both carry the [MIT license](../LICENSE): the module archive at its root, and
the binary bundle as `evenstep/LICENSE`. Match precompiled files to the
compiler revision and image in `evenstep/toolchain.txt`.
