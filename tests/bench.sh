#!/usr/bin/env bash
# Build once. Only show the build log if compilation fails.
set -euo pipefail
tests="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Building Evenstep replay..."
if ! bazel --batch run --script_path="$work/run" //evenstep/replay:replay >"$work/build.log" 2>&1; then
    cat "$work/build.log" >&2
    exit 1
fi
python3 -B "$tests/bench_rigid.py" "$work/run" "$@"
