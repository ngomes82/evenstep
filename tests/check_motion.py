"""Compare two fresh executions of each signed replay with exact arithmetic."""

import subprocess
import sys

from dynamics_reference import scenarios
from test_replay import MAX_I32, MIN_I32, fixed_trace, gravity_trace
from world_reference import world_trace


def compare_runs(launcher, prefix, case, expected):
    for run in (1, 2):
        actual = subprocess.check_output(["bash", launcher, *prefix, *map(str, case)])
        if actual != expected:
            raise SystemExit(f"Replay mismatch for {prefix} {case} on run {run}")


def compare(launcher, prefix, cases, reference):
    for case in cases:
        compare_runs(launcher, prefix, case, reference(*case))


def reject(launcher, mode, cases):
    for case in cases:
        result = subprocess.run(
            ["bash", launcher, mode, *map(str, case)], capture_output=True
        )
        if result.returncode != 2 or result.stdout:
            raise SystemExit(f"Expected a usage error before tick zero for {mode} {case}")


def check(launcher: str) -> None:
    signed = [
        (MIN_I32, MAX_I32, 0, 0, 0),
        (-65536, 32768, 1966110, -983099, 3),
        (1, -1, -59, 59, 60),
        (0, 0, -119, 119, 60),
        (MAX_I32 - 1, MIN_I32 + 1, 120, -120, 3),
        (MIN_I32, MAX_I32, 60, -60, 3),
        (0, 0, MIN_I32, MAX_I32, 64),
        (MAX_I32, 0, 60, -65536, 600),
    ]
    floor = (-50, -1, 50, 0)
    near, far = (3, -5, 4, 5), (8, -5, 9, 5)
    gravity = [
        (0, 0, 0, 0, 1, 1, -642908, 0),
        (0, 65536, -120, 65536, 100, 100, -642908, 120),
        (0, 4, 60, 0, 1, 1, -3600, 3, *floor),
        (0, 1, 0, 120, 1, 1, -3600, 600, *floor),
        (0, 4, 60, 0, 1, 1, -3600, 5, *floor, *near),
        (0, 0, 6000, 60, 1, 1, 0, 1, *near, *far),
        (0, 0, 6000, 60, 1, 1, 0, 1, *far, *near),
        (20, 0, -6000, 0, 2, 1, 0, 1, *near, *far),
        (0, 2, 120, -120, 1, 1, 0, 1, 2, -1, 10, 0),
        (0, 0, 0, 6000, 1, 2, -3600, 3, -5, 4, 5, 5),
        (0, 1, 120, 0, 1, 1, -3600, 5, -10, -1, 3, 0, 3, -1, 20, 0),
        (0, 0, 0, MIN_I32, 1, 1, MIN_I32, 2, -10, -5, 10, -4),
        (MAX_I32, MIN_I32, 0, MAX_I32, 5, 5, MAX_I32, 2),
    ]
    worlds = [
        # Tick zero, contact while separating, and touching only at a corner.
        (0, 0, 2, -1, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1),
        (0, 2, 2, 0, 0, -60, 0, 1, 1, 2, 0, 60, 0, 1, 1),
        (0, 2, 2, 0, 0, 600, 0, 1, 1, 2, 2, -600, 0, 1, 1),
        # Fractional hit times, a faster follower and a vertical impact.
        (0, 3, 2, -4, 0, 300, 60, 1, 1, 4, 0, -300, -60, 1, 1),
        (0, 4, 2, 8, 0, 120, 0, 2, 1, 0, 0, 540, 0, 1, 1),
        (-3600, 4, 2, 0, -5, 0, 480, 1, 1, 0, 5, 0, -240, 1, 2),
        # A chain, simultaneous impacts, a stack, and a wall before a pair.
        (0, 2, 3, 0, 0, 600, 0, 1, 1, 4, 0, 0, 0, 1, 1, 8, 0, 0, 0, 1, 1),
        (0, 3, 3, 0, 0, 0, 0, 1, 1, 4, 0, -240, 0, 1, 1, -4, 0, 240, 0, 1, 1),
        (-3600, 60, 2, 0, 1, 0, 0, 1, 1, 0, 3, 0, 0, 1, 1, *floor),
        (0, 2, 2, 0, 0, 600, 0, 1, 1, 8, 0, 0, 0, 1, 1, 4, -2, 5, 2),
        # Closing speeds below one raw unit per tick and full-range velocities.
        (0, 2, 2, 0, 0, 59, 0, 1, 1, 2, 0, -59, 0, 1, 1),
        (0, 2, 2, -5, 0, MAX_I32, 0, 1, 1, 5, 0, MIN_I32, 0, 1, 1),
    ]
    compare(launcher, [], signed, fixed_trace)
    compare(launcher, ["gravity"], gravity, gravity_trace)
    compare(launcher, ["world"], worlds, world_trace)
    simulations = list(scenarios())
    for case, expected in simulations:
        compare_runs(launcher, ["simulate"], case, expected)

    reject(launcher, "gravity", [
        (0, 0, 0, 0, 0, 1, 0, 1),                  # zero half-width
        (0, 0, 0, 0, 1, 1, 0, 1, *floor),          # initial overlap
        (0, 0, 0, 0, 1, 1, 0, 1, 5, 5, 4, 6),      # reversed bounds
        (0, 0, 0, 0, 1, 1, 0, 1, 5, 5, 6),         # incomplete solid
    ])
    reject(launcher, "world", [
        (0, 1, 0),
        (0, 1, 2, 0, 0, 0, 0, 1, 1),
        (0, 1, 2, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 1, 1),
        (0, 1, 2, 0, 4, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1, *floor),
    ])
    reject(launcher, "simulate", [
        (0, 1, 1, 0, 0, 0, 0, 1, 1, 0, 0),
        (0, 1, 1, 0, 0, 0, 0, 1, 1, -1, 0),
        (0, 1, 1, 0, 0, 0, 0, 1, 1, 1, -1),
        (0, 1, 1, 0, 0, 0, 0, 1, 1, 1, 65537),
        ("unknown", 0, 1, 1, 0, 0, 0, 0, 1, 1, 1, 0),
    ])
    total = len(signed) + len(gravity) + len(worlds) + len(simulations)
    print(f"Both runs of all {total} motion replays match the reference.")


if __name__ == "__main__":
    check(sys.argv[1])
