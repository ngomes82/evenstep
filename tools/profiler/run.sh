#!/usr/bin/env bash
# Run inside a fresh Compose container from the upstream Bazel workspace.
set -euo pipefail
tools="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
echo "Preparing the phase profiler..."
python3 -B "$tools/instrument.py" engine phase_build/engine

build() {
    echo "Building $1..."
    if ! bazel --batch run --script_path="$work/$1" "$2" >"$work/$1.log" 2>&1; then
        cat "$work/$1.log" >&2
        exit 1
    fi
}
build reference //engine/replay:replay
build timed //phase_build/engine/replay:replay
python3 -B "$tools/collect.py" "$work/reference" "$work/timed" "$@"
