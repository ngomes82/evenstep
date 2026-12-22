"""Inventory explicit library contracts. Only a Rattle build checks their proofs."""

import argparse
from collections import Counter
from pathlib import Path
import re


# Keep the principal entry points covered even when the number of other
# contracts grows. A module-wide count alone could hide a lost guarantee.
REQUIRED = {
    "motion": "coordinate advance_axis step",
    "integrator": "scaled rk4_drift rk4_axis euler_axis",
    "obb": "neg magnitude raw wide",
    "collision": "fall overlaps clip",
    "world": "span overlap travel",
    "broad_phase": "union expand swept_bounds overlaps contains",
    "tree": "padding predict changes",
    "ccd": "nearest slab_time entry inside_at linear_slabs",
    "collider": "narrow part_index slots",
}

FUNCTION = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?fn\s+(\w+)")
CLAUSE = re.compile(r"^(ensures|requires)\b")


def inventory(path):
    """Scan the source spelling, including default trait bodies and macro templates once."""
    counts = Counter()
    covered = set()
    total = False
    name = None
    clauses = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.partition("//")[0].strip()
        if not line:
            continue
        if line.startswith("#["):
            total |= line == "#[total]"
            continue
        if name is None:
            match = FUNCTION.match(line)
            if not match:
                total = False
                continue
            name = match[1]
            clauses.clear()
        clause = CLAUSE.match(line)
        if clause:
            clauses.add(clause[1])
            continue
        # A signature may span lines, including array types with a semicolon.
        # Contracts here start on their own line and precede the body brace.
        if "{" not in line and not line.endswith(";"):
            continue
        if "{" in line:
            counts["bodies"] += 1
            counts["total"] += total
            counts.update(clauses)
            if total and "ensures" in clauses:
                covered.add(name)
                counts["both"] += 1
        total = False
        name = None
    return counts, covered


def report(root):
    errors = []
    build = (root / "BUILD.bazel").read_text(encoding="utf-8")
    for flag in ("proved", "proves_on_build"):
        if not re.search(rf"(?m)^\s*{flag}\s*=\s*True\s*,", build):
            errors.append(f"Expected {flag} = True in BUILD.bazel")
    if re.search(r"(?m)^\s*unproved\s*=", build):
        errors.append("Review the module exclusions before reporting coverage")

    print("## Evenstep runtime contracts\n")
    print("| Module | Bodies | Requires | Ensures | Total | Total with ensures |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    totals = Counter()
    complete = set()
    for path in sorted((root / "src").rglob("*.rt")):
        counts, names = inventory(path)
        module = path.relative_to(root / "src").with_suffix("").as_posix()
        complete.update((module, name) for name in names)
        row(module, counts)
        totals.update(counts)
    row("**Library**", totals)
    print("\nSource counts exclude the replay CLI and declarations without bodies. "
          "Macro bodies count once. Each column counts functions, regardless of clause count. "
          "These counts describe annotations. Rattle checks the obligations during the build.")
    for module, names in REQUIRED.items():
        for name in names.split():
            if (module, name) not in complete:
                errors.append(f"Missing #[total] or ensures on {module}::{name}")
    if errors:
        raise SystemExit("\n".join(errors))


def row(label, counts):
    values = [counts[key] for key in ("bodies", "requires", "ensures", "total", "both")]
    print("|", label, "|", " | ".join(map(str, values)), "|")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("engine"))
    report(parser.parse_args().root)
