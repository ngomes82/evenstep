"""Expand explicit profiling markers in a disposable copy of the two crates."""

from collections import Counter
from pathlib import Path
import shutil
import sys

PHASES = ("setup", "motion", "sweeps", "sweep_index", "sweep_pairs", "ccd",
          "transforms", "proxies", "proxy_pairs", "contacts", "islands",
          "prepare", "iterations", "correction", "sleep")
COUNTERS = ("manifold_reuses", "transform_reuses", "transform_translations", "transform_builds",
            "linear_sweeps", "prepared_reuses")

DIRECTIVES = {
    "io": "#[unconfined]",
    "field": "pub clock: PhaseClock,",
    "init": "clock: PhaseClock::new(),",
    "report": "p.clock.report(tick, " + ", ".join("p." + name for name in COUNTERS) + ");",
}


def instrument(source, destination):
    # The original //engine:evenstep stays mounted read-only. Keep a stable
    # target path so the separate build can use Bazel's incremental action cache.
    shutil.copytree(source, destination)
    build = destination / "replay/BUILD.bazel"
    deps = build.read_text(encoding="utf-8")
    if deps.count('"//engine:evenstep"') != 1:
        raise ValueError("expected the replay to import //engine:evenstep exactly once")
    build.write_text(deps.replace('"//engine:evenstep"', '"//phase_build/engine:evenstep"'), encoding="utf-8")
    seen = Counter()
    for path in destination.rglob("*.rt"):
        lines = []
        receiver = "self.profile" if path.name == "scene.rt" else "profile"
        for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
            body = line.lstrip()
            if body.startswith(("// @timer ", "// @phase ")):
                _, marker, name = body.split()
                if marker == "@phase":
                    code = f"{receiver}.clock.enter({(*PHASES, 'end').index(name)});"
                else:
                    code = DIRECTIVES[name]
                seen[name] += 1
                line = line[:len(line) - len(body)] + code + "\n"
            lines.append(line)
        path.write_text("".join(lines), encoding="utf-8")
    if any(seen[name] != 1 for name in ("field", "init", "report")) or seen["end"] != 2:
        raise ValueError("incomplete timer integration")
    if set(PHASES) - seen.keys():
        raise ValueError(f"missing phase markers: {set(PHASES) - seen.keys()}")
    with (destination / "src/profile.rt").open("a", encoding="utf-8") as stream:
        stream.write("\n" + Path(__file__).with_name("clock.rt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    instrument(Path(sys.argv[1]), Path(sys.argv[2]))
