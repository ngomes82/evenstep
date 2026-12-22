"""Negative proof checks, run inside the pinned Rattle Bazel workspace."""

from pathlib import Path
import re
import shutil
import subprocess
import tempfile


# Each replacement is well typed and changes just one physical rule.
MUTATIONS = (
    ("motion", "advance_axis", "position.saturating_add(velocity / 60)",
     "position.saturating_add(velocity / 59)"),
    ("world", "overlap", "a.0 < b.1 && b.0 < a.1", "a.0 <= b.1 && b.0 < a.1"),
    ("ccd", "slab_time", "if gap <= 0 { return 0; }", "if gap <= 0 { return 1; }"),
    ("constraints", "project_interval", "low(hi, high(lo, trial))", "low(hi, low(lo, trial))"),
    ("rigid_solver", "next_trial", "lo + (hi - lo).saturating_add(1) / 2",
     "lo + (hi - lo) / 2"),
    ("rigid_solver", "bounded", "if remaining < 0 || z > bound {", "if remaining < 0 {"),
)


def build(target, expected=None):
    run = subprocess.run(
        ["bazel", "--batch", "build", "--color=no", "--curses=no", target],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if expected is None:
        if run.returncode:
            raise SystemExit("Unmodified proof build failed\n" + run.stdout)
        return
    if not run.returncode:
        raise SystemExit(f"Rattle accepted the incorrect implementation of {expected}")
    # A parse error, dependency failure or unrelated proof failure cannot
    # stand in for rejection of the mutated return value. An excessive
    # trial may also fail when it becomes the loop's accepted witness.
    diagnostic = rf"`{re.escape(expected)}` has goals that its tactic doesn't prove"
    match = re.search(diagnostic, run.stdout)
    goals = "returns|search-preserved" if expected == "rigid_solver-bounded" else "returns"
    if not match or not re.search(rf"\bgoal ({goals})\b", run.stdout[match.end():].split("error:", 1)[0]):
        raise SystemExit(f"Expected a failed proof for {expected}\n{run.stdout}")
    print(f"Rattle rejected the incorrect implementation of {expected}", flush=True)


def check():
    # Keep the mounted sources read-only. The temporary package retains
    # the target name so Rattle.evenstep still resolves to the copied crate.
    with tempfile.TemporaryDirectory(prefix="evenstep_proofs_", dir=Path.cwd()) as temp:
        root = Path(temp)
        shutil.copytree("evenstep", root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("replay"))
        target = f"//{root.name}:evenstep"
        print("Checking the unmodified library in the temporary package", flush=True)
        build(target)
        for module, function, before, after in MUTATIONS:
            path = root / "src" / f"{module}.rt"
            source = path.read_text(encoding="utf-8")
            if source.count(before) != 1:
                raise SystemExit(f"Update the mutation for {module}::{function}")
            path.write_text(source.replace(before, after), encoding="utf-8")
            try:
                build(target, f"{module}-{function}")
            finally:
                path.write_text(source, encoding="utf-8")


if __name__ == "__main__":
    check()
