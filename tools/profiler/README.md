# Evenstep phase profiler

Run from the repository root. The default set covers the tower, dense
cluster, gears and fast impacts against thin walls, with three samples each.
The tree backend also includes the sparse and mixed 10,000-body grids
and the 1,024-body moving collision grid. Use `--scene dense-10000` to
inspect simultaneous impacts at the largest scale.

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh
```

Open the timestamped HTML report in `benchmarks/profiles/`. Choose a
workload, then click a spike or use the tick slider. **All ticks** returns
to the full run. The matching JSON Lines file contains one record per
workload. The terminal shows progress and file locations.

Select specific [benchmark workloads](../../docs/performance.md) or load
the same text files used by the [viewer](../viewer/README.md).

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh \
  --scene cluster --scene gears --scene mixed-10000 --samples 5

docker compose run --rm -T rattle bash /tools/profiler/run.sh \
  --input /tools/viewer/tower-strike.txt \
  --input /tools/viewer/scenes/gear-train.txt
```

`--all` selects the full benchmark set. `--backend exhaustive` switches
benchmark cases to the reference scan. As in the benchmark, the full
exhaustive set skips the large grids. Input files retain their own
backend, flags and scheduled events. Give paths as seen inside Compose.
Remove `--save` from repeated runs to avoid overwriting snapshots.

## Reading the report

Each step has one monotonic clock origin. Switching phases closes the
previous interval. A phase can recur across substeps and CCD splits.
There are no clock reads inside the per-pair or per-row loops.

| Phase | Work included |
| --- | --- |
| Setup | Active bodies, substep scheduling, drives, breaks and final load bookkeeping |
| Motion | Prediction, flight paths, accepted poses and cold scratch initialization |
| Sweeps | Shared endpoint transforms and conservative swept bounds |
| Sweep index | Swept proxy containment, insertion, removal and balancing |
| Sweep pairs | Neighbor discovery and pruning after swept bounds are committed |
| CCD | Swept candidate enumeration, impact and sensor searches, shortened endpoints and budgets |
| Transforms | Matching or updating the quantized pose after integration and position correction |
| Proxies | Tight bound publication and index updates |
| Proxy pairs | Neighbor discovery and pruning after tight bounds are committed |
| Contacts | Candidate enumeration, filters, manifold generation or reuse, event and load reconciliation |
| Islands | Material mixing, island construction, activation and propagation |
| Prepare | Solver rows, direct support balancing, warm starts, result storage and impact reporting |
| Iterations | Coupled joint and contact passes |
| Correction | Overlap projection between contact refreshes |
| Sleep | Quiet timers and final activation decisions |
| Other | Remaining step time including idle steps, resets and timer boundaries |

The legacy `scene` path groups both axis solves under iterations and its
contact refresh and support work under contacts. Use `rigid` for the
detailed breakdown. Candidate lookups are interleaved with narrow-phase
work. To compare with older reports, combine `sweeps`, `sweep_index`
and `sweep_pairs` for the former sweep time. Combine `proxies` with
`proxy_pairs` and `motion` with `transforms` for the corresponding totals.

Select a tick to compare unchanged poses, translated geometry, full
transform builds and tree activity. Counts cover shared endpoint and
quantization requests. They exclude edit-time initialization and private
shapes used by interval searches. A collider may be sampled several times
per step. Pose reuse measures work saved by the engine. CPU cache misses
require hardware counters.

**Analytical sweeps** counts physical and sensor searches answered by the
linear box test, including misses. Compare it with CCD time and physical
interval counts on `thin-walls` or `dense-1024`. **Reused constraint rows**
counts exact matches that skipped rebuilding the contact lever arms and
mass coefficients. Inspect `cluster` for steady contacts and `tower` for
the transition to sleep. Both counters are available per tick and over
the entire rollout as `linear_sweeps` and `prepared_reuses`.

Phase shares use the sum of all samples divided by total measured step
time. The timeline shows the mean for each tick. The table uses all
samples in the current selection and nearest-rank p95. In JSON,
`ticks_data[].phase_ns` contains one array per sample, in the order of the
`phases` keys. All times are nanoseconds. Work counts describe one
rollout. The final hash is a decimal string to preserve all bits.

## Optional hardware counters

On Linux with a compatible `perf` executable and access to CPU events,
add `--perf` to run one separate `perf stat` measurement per scene.

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene mixed-10000 --perf
```

The measurement covers the whole ordinary replay process, including the
launcher, setup and output. It stays separate from step times. The tool
requests cycles, instructions, L1 data loads and misses, generic cache
references and misses. It checks `perf list` for a supported L2 event
pair. Generic cache events never stand in for L2. The HTML report and
`hardware.cache_rates` show misses divided by requests, with separate
rows for each CPU performance monitoring unit. Check the event names
and time running before interpreting a rate. Demand reads, refills and
all requests cover different traffic.

For a CPU-specific L2 pair, pass `--l2-events REQUESTS MISSES`. Both
events must describe the same traffic. For example, on machines that
advertise these two events, run

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene dense-1024 \
  --l2-events l2_rqsts.all_demand_data_rd l2_rqsts.demand_data_rd_miss
```

Repeat `--perf-event NAME` to replace the default event list and disable
automatic L2 selection. An explicit L2 pair is added to that list. If
`perf` rejects the added pair, the tool retries the base events and saves
the diagnostic in `hardware.l2_error`. Missing, ambiguous or unsupported
counters and zero denominators leave the rate unavailable.

For before-and-after comparisons, collect a profile with `--perf` on
the first checkout. Repeat the same workloads on the same CPU with
the prior profiler file mounted under `/benchmarks/profiles/`. Substitute
its actual filename below.

```sh
docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene mixed-10000 \
  --cache-baseline /benchmarks/profiles/phases-before.jsonl
```

This enables hardware collection and shows the change in percentage
points (`change_pp`, current minus previous). Comparison requires a
single matching scene, backend, tick count and final hash, plus matching
event names. Keep inputs, CPU affinity, compiler and container settings
consistent. Repeat measurements to assess noise. The ordinary v5
benchmark has no hardware events and cannot supply this baseline.

The published compiler image may lack `perf`. The local
[toolchain Dockerfile](../../docker/Dockerfile) installs `linux-perf`.
To use that build, run

```sh
docker build -t evenstep-local ./docker
RATTLE_IMAGE=evenstep-local docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene mixed-10000 --perf
```

Docker, WSL or the host can still restrict counter access. The tool
records unavailable counters and retains phase timings. It leaves host
permissions and container privileges unchanged.

## How it works

The tool stages a separate Bazel package inside the disposable container.
[instrument.py](instrument.py) expands explicit phase boundaries and
marks the affected functions for Rattle I/O in that copy. It adds
[clock.rt](clock.rt) and a per-tick `PT` row to the timed build. The
ordinary engine, viewer and `--profile` CSV keep their original timing
boundaries. No generated source is written to the checkout.

Every sample must match the ordinary replay's frames, emitted hashes,
work counters and tracked capacities. Benchmark cases use final frames.
Viewer scenes can emit a hash at each tick. The profiler rejects missing
or overlapping intervals and inconsistent reuse counts. An interrupted
collection leaves completed workloads in a `.jsonl.partial` file.

Use the profiler to find expensive phases. Use `/tests/bench.sh` for
speed comparisons against an ordinary benchmark baseline because these
additional clock reads and the separate compilation affect latency.
