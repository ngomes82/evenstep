#!/usr/bin/env bash
# Run inside the Compose toolchain. Reserve stdout for the archive.
set -euo pipefail

bazel --batch build //evenstep:evenstep >&2
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/evenstep/lib"
cp /LICENSE "$stage/evenstep/LICENSE"
test -s "$stage/evenstep/LICENSE"

# The default Rattle library group includes dependencies too. Ship just
# our crate's interface, layouts, bodies, exports and two object formats.
for suffix in rti rtc rtb rtg rto rts; do
    output="bazel-bin/evenstep/evenstep.$suffix"
    if [[ ! -f "$output" ]]; then
        echo "Missing Rattle output $output" >&2
        exit 1
    fi
    cp -L "$output" "$stage/evenstep/lib/"
done
test -s "$stage/evenstep/lib/evenstep.rti"
test -s "$stage/evenstep/lib/evenstep.rto"
test -s "$stage/evenstep/lib/evenstep.rts"

{
    echo "target=//evenstep:evenstep"
    echo "version=${3:-local}"
    echo "platform=linux-amd64"
    echo "commit=${1:?expected the Evenstep commit}"
    echo "rattle=${RATTLE_REV:?expected a pinned toolchain}"
    echo "image=${2:?expected the toolchain image}"
} > "$stage/evenstep/toolchain.txt"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -C "$stage" -czf - evenstep
