"""Scratch reuse, replay identity and profile accounting. No latency thresholds."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from bench_rigid import dense_grid
from check_joints import DISK, PIN
from check_polygons import polygon, rectangle
from check_rotation import ONE, box, replay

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
    # Two block boundaries, a partial tail, retired lanes and a new slot.
    # A decoded world has no cached predictions or solver matrices.
    bodies = [box(i * 4 * ONE, vx=61 * (i - 32), vy=29 - i) for i in range(65)]
    for method in ("euler", "rk4"):
        compare(launcher, "rigid", "--substeps", 3, method, -7291, 5, len(bodies),
                *(v for b in bodies for v in b), "at", 2, "remove", 31,
                "at", 2, "lock", 32, 5, "at", 3, "remove", 63,
                "at", 4, "spawn", "box", *box(-4 * ONE, vx=-137))
    # Change effective mass and friction on unchanged contact geometry.
    compare(launcher, "rigid", -60 * ONE, 8, 1, *box(y=ONE), -4 * ONE, -ONE, 4 * ONE, 0,
            "at", 2, "lock", 0, 4, "at", 3, "friction", 0, ONE, ONE // 2,
            "at", 3, "solid-friction", 0, ONE, ONE // 2, "at", 4, "impulse", 0, ONE, 0,
            "at", 5, "lock", 0, 0)
    # replay also compares the tree and exhaustive physical traces.
    movers, settings = dense_grid(4)
    frames = replay(launcher, 6, movers, stats=True, **settings)
    assert sum(f["stats"]["impacts"] for f in frames.values()) >= len(movers)
    assert all(not f["limited"] for f in frames.values())

    # Two pin rows in both passes, plus one motor row on the prediction.
    steps, result = compare(launcher, "rigid-final", "--substeps", 4, "--iterations", 6,
                            0, 12, 1, *box(), *DISK, *PIN, "motor", 0, ONE, 10 * ONE)
    assert len(steps) == 12 and result["capacity_growth_ticks_after_first"] == 0, result
    for step in steps:
        assert step["substeps"] == step["flights"] == 4
        assert step["solves"] == 8 and step["joint_rows"] == 20
        assert step["contact_rows"] == 0 and 20 <= step["row_visits"] <= 120, step
        assert step["memory"]["solver"] > 0 and step["memory"]["joints"] > 0
    assert any(step["row_visits"] < 120 for step in steps)
    # A motionless pin and two touching boxes have an exact fixed point
    # on pass one. Each solve must still visit every non-direct row once.
    for bodies, spec, key in (([box()], PIN, "joint_rows"),
                              ([box(), box(2 * ONE)], (), "contact_rows")):
        steps, _ = compare(launcher, "rigid", "--iterations", 16, 0, 3, len(bodies),
                           *(value for body in bodies for value in body), *spec)
        for step in steps:
            assert step[key] > 0 and step["row_visits"] == step[key], step
    # Exercise cached faces on both sides of a moving contact. A fresh
    # rollback branch has empty pose storage and must get the same state.
    compare(launcher, "rigid", 0, 7, 3, *box(), *box(2 * ONE), *box(4 * ONE),
            "at", 2, "move", 0, -ONE, 0, "at", 3, "move", 0, 0, 0,
            "at", 4, "filter", 1, 1, 1, 0, 1, "at", 5, "filter", 1, 1, 1, 0, 0,
            "at", 6, "remove", 1)
    # The inactive path reports zero work while retaining reusable buffers.
    steps, _ = compare(launcher, "rigid", 0, 36, 1, *box())
    assert steps[-1]["active"] == steps[-1]["flights"] == steps[-1]["solves"] == 0
    assert steps[-1]["memory"] == steps[0]["memory"]
    # Each flat support is visited once per solve, even after a cold
    # rollback and with multiple substeps. Sleep is counted in public ticks.
    stack = [v for i in range(8) for v in box(y=(2 * i + 1) * ONE)]
    steps, result = compare(launcher, "rigid-final", "--substeps", 4,
                            -642908, 32, 8, *stack, -4 * ONE, -ONE, 4 * ONE, 0)
    assert result["idle_ticks"] == 2 and result["capacity_growth_ticks_after_first"] == 0, result
    for step in steps[:30]:
        assert step["flights"] == 4 and step["solves"] == 8, step
        assert step["row_visits"] == step["contact_rows"] == 64, step
        assert step["impacts"] == step["intervals"] == step["limited_bodies"] == 0, step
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
    # Translating polygon vertices and an offset sensor share the same
    # fractional body drift. Cross a turn boundary, then change geometry
    # at an unchanged pose. Cold rollback branches rebuild from the COM.
    compare(launcher, "rigid", "--substeps", 3, 0, 8, 1,
            *box(vx=-137, vy=91, angle=411770),
            "part", 0, 3 * ONE, -ONE, 102944, ONE, ONE // 4, 0,
            *polygon(0, rectangle(), ONE // 8), "filter", 1, 1, 1, 0, 1,
            "at", 3, "velocity", 0, 83, -97, 900,
            "at", 6, "remove-sensor", 1)
    # Edits grow the workspace and change contact counts. Retired IDs stay holes.
    compare(launcher, "rigid", -10 * ONE, 8, 1, *box(y=ONE), -5 * ONE, -ONE, 5 * ONE, 0,
            "at", 2, "spawn", "circle", *box(3 * ONE, ONE), "at", 4, "remove", 0,
            "at", 5, "spawn", "box", *box(-2 * ONE, ONE), "at", 6, "remove-solid", 0)
    steps, _ = compare(launcher, "scene", -10 * ONE, 5, 1, *box(y=ONE)[:8],
                       -4 * ONE, -ONE, 4 * ONE, 0)
    assert steps[0]["solves"] == 2 and steps[0]["flights"] == 0
    assert steps[0]["contact_rows"] > 0


def report_files(launcher):
    # Exercise the same entry point used by both shell scripts. Keep the
    # fixture report out of the user's directory of measured runs.
    with TemporaryDirectory() as directory:
        env = dict(os.environ, EVENSTEP_BENCH_DIR=directory)
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("bench_rigid.py")), launcher,
               "--scene", "tower", "--samples", "1"]
        output = subprocess.check_output(cmd, env=env, text=True)
        report, = Path(directory).iterdir()
        assert report.suffix == ".jsonl" and report.name in output, output
        assert "[1/2] tower (tree)" in output and "[2/2] tower (exhaustive)" in output, output
        assert "median_step_ns" not in output
        rows = [json.loads(line) for line in report.read_text(encoding="utf-8").splitlines()]
        assert [r["backend"] for r in rows] == ["tree", "exhaustive"], rows
        for row in rows:
            assert row["final_hash"].isdigit(), row
            assert row["first_all_asleep"] == 30 and row["idle_ticks"] == 210, row
            assert row["work"]["flights"] == 30 and not any(row["totals"].values()), row


if __name__ == "__main__":
    checks(sys.argv[1])
    report_files(sys.argv[1])
    print("Step profiles, scratch reuse, cold restores and benchmark reports match.")
