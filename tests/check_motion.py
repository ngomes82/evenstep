"""Compare two fresh executions of each signed replay with exact arithmetic."""

import subprocess
import sys

from test_replay import MAX_I32, MIN_I32, fixed_trace, gravity_trace


def compare(launcher, prefix, cases, reference):
    for case in cases:
        expected = reference(*case)
        for run in (1, 2):
            actual = subprocess.check_output(["bash", launcher, *prefix, *map(str, case)])
            if actual != expected:
                raise SystemExit(f"Replay mismatch for {prefix} {case} on run {run}")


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
    compare(launcher, [], signed, fixed_trace)
    compare(launcher, ["gravity"], gravity, gravity_trace)

    for case in [
        (0, 0, 0, 0, 0, 1, 0, 1),                  # zero half-width
        (0, 0, 0, 0, 1, 1, 0, 1, *floor),          # initial overlap
        (0, 0, 0, 0, 1, 1, 0, 1, 5, 5, 4, 6),      # reversed bounds
        (0, 0, 0, 0, 1, 1, 0, 1, 5, 5, 6),         # incomplete solid
    ]:
        result = subprocess.run(
            ["bash", launcher, "gravity", *map(str, case)], capture_output=True
        )
        if result.returncode != 2 or result.stdout:
            raise SystemExit(f"Expected a usage error before tick zero for {case}")
    print(f"Both runs of all {len(signed) + len(gravity)} motion replays match the reference.")


if __name__ == "__main__":
    check(sys.argv[1])
