#!/usr/bin/env bash
# Build once. Reserve stdout for one JSON object per workload and backend.
set -euo pipefail
tests="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
bazel --batch run --script_path="$work/run" //evenstep/replay:replay >&2
python3 -B "$tests/bench_rigid.py" "$work/run" "$@"
