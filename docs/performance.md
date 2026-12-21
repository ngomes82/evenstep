# Profiling Evenstep

Start with a workload that resembles your simulation. The benchmark builds
the replay once and prints progress by workload and broad phase.
From the repository root, try a short run first.

```sh
docker compose run --rm -T rattle bash /tests/bench.sh \
  --scene polygons --scene gears --backend tree --samples 5
```

Each run creates `benchmarks/bench-<UTC timestamp>.jsonl` in the project.
Compose mounts this directory at `/benchmarks`, so the report survives
`--rm`. Each line holds one workload and backend. An interrupted run
leaves a `.jsonl.partial` file with the completed rows. Git ignores both.
The optional `check-rattle.sh --bench` run uses the same directory.

For a comparison, run the same command on each checkout using the same
machine, compiler image and power settings.
Use at least 30 repeats for a longer comparison and check the physics
suite on each revision first.

```sh
docker compose run --rm rattle
docker compose run --rm -T rattle bash /tests/bench.sh --samples 30
```

| Workload | What it exercises |
| --- | --- |
| `sparse-16`, `sparse-64`, `sparse-128` | Isolated rotating boxes and index traversal |
| `polygons` | 64 rotating hexagons and transformed vertex storage |
| `tower`, `sleep` | Eight stacked boxes and 32 independent sleepers. Both should sleep at tick 30 without CCD impacts or limit stops |
| `thin-walls` | Multiple time-of-impact searches in one tick |
| `cluster` | Dense touching boxes with friction |
| `gears` | 32 pinned shafts, paired gear rows, motors and four substeps |
| `sparse-1024`, `mixed-1024`, `sparse-10000`, `mixed-10000` | Large grids, tree only |

Omit `--scene` for the full set. Omit `--backend` to compare tree and
exhaustive traversal on small workloads. The benchmark checks repeated
output, compares profiled and ordinary final frames, and checks tree output
against exhaustive output when running the exhaustive workload.

## Reading the numbers

For a per-phase breakdown, use the standalone
[phase profiler](../tools/profiler/README.md). It creates a separate
instrumented build. Keep using `bench.sh` for before-and-after comparisons.

Each sample starts a fresh process and rebuilds the same initial scene.
The benchmark makes separate runs for end-to-end timing and profiling.

- `median_process_ns` includes launcher startup, setup and final CSV output.
  `samples_ns` contains the raw end-to-end measurements.
- `step_loop_samples_ns` contains the sum of step timings for each run.
  `steps_per_second` uses the median of those sums. Step times include
  the first step and scratch growth. The monotonic clock brackets only
  `step()` or `step_with()`. Edits, rollback verification, saving, queries,
  hashing, diagnostics and printing are outside it.
- `median_step_ns`, `p95_step_ns` and `max_step_ns` pool individual ticks
  across repeats. The p95 uses nearest rank. `median_active_step_ns`
  excludes ticks that started with no active bodies. Compare `idle_ticks`
  before interpreting throughput. Very short steps can approach clock
  overhead, and profiling between steps can affect cache behavior.
- `work`, `broad_phase` and `totals` sum one rollout. The tool checks
  work counts and tracked capacity for agreement across repeats. Inspect
  CCD safety limits and state hashes before accepting a timing change.
- Tree `queries` count searches to update potential pairs and direct
  searches for dense lists. Cached pairs can contribute `candidates`
  without any tree visits. Compare `reinserts` and step times alongside
  visits to see how much work moving proxies require.
- `peak_tracked_bytes` is the largest sum of the seven tracked categories
  at a tick boundary. `final_capacity_bytes` gives the final breakdown.
  `capacity_growth_ticks_after_first` counts ticks when any category grew
  compared with the previous tick. A steady value can coexist with
  allocations inside a tick.

## Profile a custom scene

Place `--profile` first after `rigid`, `rigid-final`, `scene` or
`scene-final`. This example captures a falling box. Use `--ticks` on the
Python tool for individual JSON rows, or omit it for a summary.

```sh
docker compose run --rm -T rattle bazel --batch run //evenstep/replay -- \
  rigid-final --profile --hashes -642908 180 1 \
  0 262144 0 0 65536 65536 65536 0 0 0 \
  -327680 -65536 327680 0 > fall.csv
python3 tools/step_profile.py fall.csv
python3 tools/step_profile.py fall.csv --ticks
```

### Replay rows

The replay emits one triplet per completed step, including sleeping ticks.
There is no triplet for tick zero. Final-only modes still emit the triplets
for intermediate ticks. Only the elapsed time is clock-dependent. Remove
the three diagnostic row types before comparing ordinary CSV output.

| Tag | Fields after the local tick, in order |
| --- | --- |
| `PF` | elapsed nanoseconds, active bodies, substeps, flights, contact refreshes, solves, contact rows, joint rows, row visits |
| `PW` | queries, visits, candidates, reinserts, rotations, CCD pairs, intervals, impacts, exhausted event budgets, exhausted searches, precision stops, unresolved sensor sweeps, limited bodies |
| `PM` | retained bytes for body arrays, joints, contact buffers, flight buffers, solver buffers, CCD buffers, other step storage |

A flight is one prediction and continuous sweep. An impact may split a
substep into several flights. A solve includes calls with no active rows.
Each prepared contact block counts once even if it has two points.
Row visits count once per directly balanced support and once per executed
iteration for each remaining constraint. A complete pass with no change
in accumulated impulses ends the iteration loop. This includes rolling
impulses and joint drives. The persistent AABB path counts the two axis
solves and has no rigid CCD flights.

## Memory and rollback

The library exposes `world.step_stats()`, `world.broad_phase_stats()`,
`world.ccd_stats()` and `world.memory_stats()`. The last method scans
the shape cache on demand. The byte counts use vector capacity times
element size on the current target, including unused slots.

| Category | Included storage |
| --- | --- |
| Bodies | Body, control, spin and per-body friction arrays |
| Joints | Joint slots including the five inline impulse values |
| Contacts | Both generations of contacts, previous collider poses, overlap pairs and one-way crossing state |
| Flights | Predictions, paths, fractional carry, flags, saved impulses, impact candidates, transformed shapes, vertices, seams, exact pose and tight bounds cache, owner and live slot arrays, and AABB paths |
| Solver | Contact blocks, support graph, scalar joint rows, watched loads, AABB rows and index lists |
| CCD | Interval stack, physical and sensor hits, sensor candidates, frozen-island flags and budgets |
| Other | Previous positions, activation flags, quiet timers, gravity loads, AABB normals and packed proxy blocks |

This is a partial view of retained storage. It excludes tree nodes, the
pair cache, source collider geometry, solids, event queues, stack space,
allocator metadata and short-lived geometry such as individual pair search
endpoints. It cannot establish total heap use or a count of allocator calls.

The default tree mirrors fat leaf bounds in 32-slot blocks with separate
minimum and maximum arrays per axis. Each block contains 1 KiB of coordinates.
Bounds that fit in signed 64 bits retain every fixed-point guard bit. Large
bounds use the original 128-bit leaf. Cached lists of 5 to 64 peers use a
horizontal mask before testing vertical intervals. Block classification
is read-only and tree edits commit in collider ID order. Processing remains
single-threaded. These derived blocks stay with the index across
`release_scratch()` and are rebuilt on demand after a fork or restore.

When comparing with baseline v4, allow for the new transform and block
storage in the capacity totals. See the [phase profiler](../tools/profiler/README.md)
for per-tick cache use, reinsertions and optional Linux hardware counters.

When the exact collider centers and orientations match, the engine can
reuse the previous contact manifold. Filters, one-way checks and sensor
transitions still run. Geometry edits clear the stored poses.
`world.step_stats().manifold_reuses` counts hits and can differ after a
cold restore. It stays outside hashes and the standard replay rows.

Worlds retain working buffers for reuse. Call `world.release_scratch()`
between episodes to discard these buffers after an unusually large scene.
The next step refills them. Current contacts, active pairs, cached loads and
stable IDs remain live. Forks copy the potential pairs. Restoring a snapshot
rebuilds them from the validated tree without adding to the saved work
counters. Both start with empty simulation scratch and zeroed step
counters. EVSN format 2 still encodes a joint's five impulses with a
length prefix. The profiler and spare capacity have no representation in
the state hash.

Use `--check-rollback` to compare the running world's next snapshot against
a fork, a rewound branch and a fresh decode at each tick. For timing runs,
omit this option to avoid the extra work between measured steps.
