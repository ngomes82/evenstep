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
    "constraints": "compress project_interval",
    "contacts": "clear",
    "joint_solver": "budget ramp_target joint_impulse",
    "rigid_solver": "bounce positive normal rolling limit directed next_trial bounded project",
}

# Keep the physical guarantees visible even if a function retains a weaker
# postcondition. pressure has an on-return contract, without a totality claim.
REQUIRED_ENSURES = {
    ("constraints", "compress"): "unilateral released unloading",
    ("constraints", "project_interval"): "bounds unchanged pinned",
    ("contacts", "clear"): "normals friction resting bodies colliders geometry material",
    ("joint_solver", "ramp_target"): "increasing decreasing",
    ("joint_solver", "joint_impulse"): "bounds prescribed",
    ("rigid_solver", "bounce"): "separating resting impact",
    ("rigid_solver", "normal"): "unilateral single inactive symmetric",
    ("rigid_solver", "rolling"): "bound free",
    ("rigid_solver", "next_trial"): "progress",
    ("rigid_solver", "bounded"): "unilateral single budget",
    ("rigid_solver", "project"): "unilateral single sliding reattachment friction",
    ("rigid_solver", "pressure"): "conserved",
}

FUNCTION = re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?fn\s+(\w+)")
CLAUSE = re.compile(r"^(ensures|requires)\b(?:\s+(\w+))?")


def inventory(path):
    """Scan the source spelling, including default trait bodies and macro templates once."""
    counts = Counter()
    contracts = []
    total = False
    name = None
    clauses = set()
    postconditions = set()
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
            postconditions.clear()
        clause = CLAUSE.match(line)
        if clause:
            clauses.add(clause[1])
            if clause[1] == "ensures" and clause[2]:
                postconditions.add(clause[2])
            continue
        # A signature may span lines, including array types with a semicolon.
        # Contracts here start on their own line and precede the body brace.
        if "{" not in line and not line.endswith(";"):
            continue
        if "{" in line:
            counts["bodies"] += 1
            counts["total"] += total
            counts.update(clauses)
            complete = total and "ensures" in clauses
            counts["both"] += complete
            contracts.append((name, complete, frozenset(postconditions)))
        total = False
        name = None
    return counts, contracts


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
    coverage = {}
    for path in sorted((root / "src").rglob("*.rt")):
        counts, contracts = inventory(path)
        module = path.relative_to(root / "src").with_suffix("").as_posix()
        for name, complete, postconditions in contracts:
            coverage.setdefault((module, name), []).append((complete, postconditions))
        row(module, counts)
        totals.update(counts)
    row("**Library**", totals)
    print("\nSource counts exclude the replay CLI and declarations without bodies. "
          "Macro bodies count once. Each column counts functions, regardless of clause count. "
          "These counts describe annotations. Rattle checks the obligations during the build.")
    required = {(module, name) for module, names in REQUIRED.items() for name in names.split()}
    for key in sorted(required | REQUIRED_ENSURES.keys()):
        # Never satisfy a check by combining clauses from different impls.
        expected = set(REQUIRED_ENSURES.get(key, "").split())
        candidates = coverage.get(key, [])
        if key in required:
            candidates = [(total, names) for total, names in candidates if total]
        if not any(expected <= names for _, names in candidates):
            reason = "#[total] with ensures" if key in required else "ensures"
            labels = " ".join(sorted(expected))
            errors.append(f"Expected {reason} {labels} on {key[0]}::{key[1]}")
    if errors:
        raise SystemExit("\n".join(errors))


def row(label, counts):
    values = [counts[key] for key in ("bodies", "requires", "ensures", "total", "both")]
    print("|", label, "|", " | ".join(map(str, values)), "|")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("engine"))
    report(parser.parse_args().root)
