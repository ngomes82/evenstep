#!/usr/bin/env bash
# Run from the Rattle Bazel workspace with engine/ mounted at ./evenstep.
set -euo pipefail
tests="$(cd "$(dirname "$0")" && pwd)"
python3 -B "$tests/test_replay.py"
python3 -B /tools/profiler/test_profiler.py
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Compile the CLI as a downstream user of the public Evenstep crate.
bazel --batch run --script_path="$work/run" //evenstep/replay:replay
bash "$work/run" > "$work/first.csv"
bash "$work/run" > "$work/second.csv"
diff -u "$tests/replay.csv" "$work/first.csv"
diff -u "$work/first.csv" "$work/second.csv"
cat "$work/first.csv"
echo "Both Evenstep runs match the reference."
python3 -B "$tests/check_motion.py" "$work/run"
python3 -B "$tests/check_scene.py" "$work/run" "$@"
python3 -B "$tests/check_rotation.py" "$work/run"
python3 -B "$tests/check_ccd.py" "$work/run"
python3 -B "$tests/check_stability.py" "$work/run"
python3 -B "$tests/check_friction.py" "$work/run"
python3 -B "$tests/check_broad_phase.py" "$work/run" "$@"
python3 -B "$tests/check_queries.py" "$work/run"
python3 -B "$tests/check_colliders.py" "$work/run"
python3 -B "$tests/check_joints.py" "$work/run"
python3 -B "$tests/check_advanced_joints.py" "$work/run"
python3 -B "$tests/check_polygons.py" "$work/run"
python3 -B "$tests/check_compounds.py" "$work/run"
python3 -B "$tests/check_terrain.py" "$work/run"
python3 -B "$tests/check_runtime.py" "$work/run"
python3 -B "$tests/check_outlines.py" "$work/run"
python3 -B "$tests/check_body_motion.py" "$work/run"
python3 -B "$tests/check_materials.py" "$work/run"
python3 -B "$tests/check_snapshots.py" "$work/run"
python3 -B "$tests/check_profile.py" "$work/run"
if [[ " $* " == *" --bench "* ]]; then
    python3 -B "$tests/bench_rigid.py" "$work/run"
fi
