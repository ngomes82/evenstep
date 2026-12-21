# Evenstep phase profiler

Run from the repository root. The default set covers the tower, dense
cluster, gears and fast impacts against thin walls, with three samples each.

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
| Motion | Prediction, flight paths, accepted poses and quantized transforms |
| Sweeps | CCD endpoint transforms, conservative bounds, proxy publication and pair maintenance |
| CCD | Swept candidate enumeration, impact and sensor searches, shortened endpoints and budgets |
| Proxies | Tight bounds, contact proxy publication and pair maintenance |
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
work. The proxies phase alone measures only tight index updates.

Phase shares use the sum of all samples divided by total measured step
time. The timeline shows the mean for each tick. The table uses all
samples in the current selection and nearest-rank p95. In JSON,
`ticks_data[].phase_ns` contains one array per sample, in the order of the
`phases` keys. All times are nanoseconds. Work counts describe one
rollout. The final hash is a decimal string to preserve all bits.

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
