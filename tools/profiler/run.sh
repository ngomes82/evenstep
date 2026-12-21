#!/usr/bin/env bash
# Run inside a fresh Compose container from the upstream Bazel workspace.
set -euo pipefail
tools="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Preparing the phase profiler..."
python3 -B "$tools/instrument.py" evenstep phase_build/evenstep

build() {
    echo "Building $1..."
    if ! bazel --batch run --script_path="$work/$1" "$2" >"$work/$1.log" 2>&1; then
        cat "$work/$1.log" >&2
        exit 1
    fi
}
build reference //evenstep/replay:replay
build timed //phase_build/evenstep/replay:replay
python3 -B "$tools/collect.py" "$work/reference" "$work/timed" "$@"
