---
name: evenstep-simulation
description: Build and replay Evenstep physics scenes, debug a tick in the viewer, or compare actions from a shared snapshot. Use for headless AI rollouts, state hashes, rollback, and reproducing unexpected body motion.
---

# Simulate and branch an Evenstep world

Run commands from the repository root. Choose the shortest path to the requested observation.

- For a visual question, start with the [viewer](../../../tools/viewer/README.md).
  Try `python3 tools/viewer/serve.py --demo branch-point`. Read the
  [scene script](../../../tools/viewer/scenes/branch-point.txt) for the chosen demo.
  Check scheduled actions before diagnosing unexpected motion.
- For a reproducible trace, use the [replay CLI](../../../docs/replay.md#scene-format).
  Use `rigid` for every tick and `rigid-final` for a final observation.
- In Rattle, use [`World::fork` and `Rollback`](../../../docs/engine.md#branch-a-world-in-rattle)
  for in-memory branches. Use `snapshot()` and `World::from_snapshot` across processes.

## Run a controlled comparison

Keep the starting world, integration method, broad phase and horizon fixed.
Positions, velocities, half-extents, mass and angles use signed Q16.16
(65,536 per unit). Ticks and IDs are integers. One second is 60 ticks.

This Bash example drops a unit box, saves tick 10 and compares two 50-tick
continuations. The mounted directory keeps each experiment separate.

```bash
mkdir -p build
snapshots=$(mktemp -d "$PWD/build/evenstep.XXXXXX")
run_evenstep() {
  docker compose run --rm -T -v "$snapshots:/snapshots" rattle \
    bazel --batch run //evenstep/replay -- "$@"
}

run_evenstep rigid-final --hashes --save 10 /snapshots/start.evs -655360 10 1 \
  0 196608 0 0 32768 32768 65536 0 0 0 \
  -327680 -65536 327680 0
run_evenstep rigid-final --hashes --save 50 /snapshots/control.evs \
  --load /snapshots/start.evs 50
run_evenstep rigid-final --hashes --save 50 /snapshots/pushed.evs \
  --load /snapshots/start.evs 50 at 1 impulse 0 65536 0
python3 tools/snapshot.py "$snapshots/pushed.evs" --observations
python3 tools/snapshot.py "$snapshots/control.evs" --diff "$snapshots/pushed.evs"
```

After loading, `at 1` applies before world step 11. A query for local tick 1
sees the result of that step. Both final frames should be at world tick 60.
Keep [actions](../../../docs/replay.md#commands) sorted by tick and preserve
their order within a tick. Save the action list alongside the checkpoint.

## Interpret the result

- Use [CSV records](../../../docs/replay.md#replay-records) `B` for position and
  velocity, `R` for spin and `HS` for local tick, world tick and state hash.
  Keep hashes as exact integers or decimal strings. Different actions can
  produce different hashes. For identical inputs compare each tick and
  isolate the first divergence. Add `--check-rollback` to check restoration.
- For a missing collision or a freeze, replay with `rigid --stats --events --hashes`.
  Look for `L` (an island stopped early), `D` (CCD counters) and `F` (affected IDs).
- For [Python observations](../../../tools/SNAPSHOTS.md#python-access), mask
  retired rows with `live` and preserve row indices as body IDs. Scale only
  physical quantities. Restore from the binary `.evs` file.
- Report the scene, initial world tick, action timing, horizon and measured
  outcome for each branch. Include the reproducer for any unexpected result.
