---
name: evenstep-profiling
description: Analyze Evenstep benchmark JSONL and phase profiles, compare a run with a baseline, investigate tick spikes or regressions, and measure optimization results. Use for solver, CCD, broad-phase, allocation, and hardware cache performance questions.
---

# Profile Evenstep

## Select comparable evidence

For a results question, inspect existing local files first. They can be
ignored by Git. Read JSON Lines one object per line and use the scene names
inside each file to identify the workload.

- `benchmarks/bench-*.jsonl` contains benchmark runs. Pair the requested
  reference, such as `benchmarks/baseline-v5.jsonl`, with the latest **matching**
  run. A newer dense-only run may have no overlap with v5. Preserve baselines.
- `benchmarks/profiles/phases-*.jsonl` and the matching HTML show instrumented
  phase timings. Match the scene, backend, tick count and revision where
  available. Identify missing artifacts and label partial runs explicitly.
- Join benchmark rows by `(scene, backend)`. Check `ticks`, `bodies`, settings,
  `machine`, `rattle_revision` and repeats. Report unmatched or duplicate rows.
  Keep dense workloads separate from the 22 scene/backend pairs in v5.

## Check behavior before timing

Compare `final_hash` as an exact decimal string. Investigate changed hashes
with [per-tick replays](../evenstep-simulation/SKILL.md) before claiming a
speedup. The v5 baseline lacks hashes. Compare available quality and work
counters and disclose that state equivalence is unverified for those pairs.

Check `totals.limited_bodies`, CCD limits, `first_all_asleep`, `idle_ticks`
and `work.contact_rows`. The benchmark tower should sleep at tick 30 with
no CCD impacts or stops. Dense moving scenes should stay active and produce
impacts. Account for work lost to early exits or sleep.

## Quantify and explain

- Use [benchmark timings](../../../docs/performance.md#reading-the-numbers)
  for before/after numbers. Compute typical cost per tick as
  `median(step_loop_samples_ns) / ticks`. Report latency reduction as
  `100 × (1 − new / old)` and throughput gain using `steps_per_second` as
  `100 × (new / old − 1)` for positive baselines. Keep `median_process_ns`
  separate because it includes process startup and I/O.
- Include sample counts and variation. Compare `p95_step_ns`, `max_step_ns`
  and `median_active_step_ns` when spikes or sleeping dominate. For an
  aggregate, state which matched rows and weighting you used.
- Use the [phase report](../../../tools/profiler/README.md#reading-the-report)
  to locate costs. Compare `phases.<name>.mean_ns` alongside `share` (a
  fraction). For spikes, align each sample in `ticks_data[].phase_ns` with
  the original order of `phases` keys. Check reinserts on `mixed-10000`,
  `linear_sweeps` on `thin-walls` or `prepared_reuses` on `cluster`.
- Report the files used, a paired comparison, the largest regressions and
  the next experiment. Separate measured costs from proposed explanations.

## Collect fresh data when needed

From the repository root, start with the relevant scene. Use the suite
commands for broader comparisons on the same machine and compiler image.

```sh
docker compose run --rm -T rattle bash /tests/bench.sh --scene tower --backend tree --samples 5
docker compose run --rm -T rattle bash /tools/profiler/run.sh --scene tower --samples 3
docker compose run --rm -T rattle bash /tests/bench.sh --suite v5 --samples 30
docker compose run --rm -T rattle bash /tests/bench.sh --suite dense --samples 5
```

For a viewer scene, replace `--scene tower` in the profiler command with
`--input /tools/viewer/scenes/gear-train.txt`. For [hardware counters](../../../tools/profiler/README.md#optional-hardware-counters),
add `--perf` where available. If `hardware.unavailable` is present, keep
the phase timings and state which counters are missing. Reuse counts
measure engine work. L1/L2 claims need measured CPU events. Record Docker
and WSL conditions without applying a speculative timing adjustment.
