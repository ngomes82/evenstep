"""Scratch reuse, replay identity and profile accounting. No latency thresholds."""

from pathlib import Path
import subprocess
import sys

from check_joints import DISK, PIN
from check_polygons import polygon, rectangle
from check_rotation import ONE, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from step_profile import read_profile, summary  # noqa: E402


def compare(launcher, mode, *args):
    def run(*flags):
        cmd = ["bash", launcher, mode, *flags, *map(str, args)]
        return subprocess.check_output(cmd).decode("ascii").splitlines()

    # Normal frames include hashes. Only the opt-in diagnostic rows may differ.
    base = run("--hashes")
    hot = run("--profile", "--hashes")
    cold = run("--profile", "--hashes", "--check-rollback")
    for lines in (hot, cold):
        assert [line for line in lines if not line.startswith(("PF,", "PW,", "PM,"))] == base
    profiles = [read_profile(lines) for lines in (hot, cold)]
    return profiles[0], summary(profiles)


def checks(launcher):
    # Two pin rows in both passes, plus one motor row on the prediction.
    steps, result = compare(launcher, "rigid-final", "--substeps", 4, "--iterations", 6,
                            0, 12, 1, *box(), *DISK, *PIN, "motor", 0, ONE, 10 * ONE)
    assert len(steps) == 12 and result["capacity_growth_ticks_after_first"] == 0, result
    for step in steps:
        assert step["substeps"] == step["flights"] == 4
        assert step["solves"] == 8 and step["joint_rows"] == 20
        assert step["contact_rows"] == 0 and step["row_visits"] == 120
        assert step["memory"]["solver"] > 0 and step["memory"]["joints"] > 0
    # The inactive path reports zero work while retaining reusable buffers.
    steps, _ = compare(launcher, "rigid", 0, 36, 1, *box())
    assert steps[-1]["active"] == steps[-1]["flights"] == steps[-1]["solves"] == 0
    assert steps[-1]["memory"] == steps[0]["memory"]
    # Repeated time-of-impact searches must not inherit a pending interval.
    steps, _ = compare(launcher, "rigid", 0, 4, 1, *box(vx=360 * ONE, e=ONE),
                       -4 * ONE, -2 * ONE, -3 * ONE, 2 * ONE,
                       3 * ONE, -2 * ONE, 4 * ONE, 2 * ONE)
    assert sum(s["impacts"] for s in steps) >= 2 and steps[0]["memory"]["ccd"] > 0
    # Both swept poses and the final quantized pose rewrite the same vertices.
    steps, result = compare(launcher, "rigid", 0, 8, 1, *box(omega=ONE),
                            *polygon(0, rectangle(), ONE // 8))
    assert result["capacity_growth_ticks_after_first"] == 0
    assert steps[-1]["memory"]["flights"] > 0
    # Edits grow the workspace and change contact counts. Retired IDs stay holes.
    compare(launcher, "rigid", -10 * ONE, 8, 1, *box(y=ONE), -5 * ONE, -ONE, 5 * ONE, 0,
            "at", 2, "spawn", "circle", *box(3 * ONE, ONE), "at", 4, "remove", 0,
            "at", 5, "spawn", "box", *box(-2 * ONE, ONE), "at", 6, "remove-solid", 0)
    steps, _ = compare(launcher, "scene", -10 * ONE, 5, 1, *box(y=ONE)[:8],
                       -4 * ONE, -ONE, 4 * ONE, 0)
    assert steps[0]["solves"] == 2 and steps[0]["flights"] == 0
    assert steps[0]["contact_rows"] > 0


if __name__ == "__main__":
    checks(sys.argv[1])
    print("Step profiles, scratch reuse, cold restores and unprofiled traces match.")
