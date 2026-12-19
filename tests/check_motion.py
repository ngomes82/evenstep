"""Compare two fresh executions of each signed replay with exact arithmetic."""

import subprocess
import sys

from test_replay import MAX_I32, MIN_I32, fixed_trace


def check(launcher: str) -> None:
    cases = [
        (MIN_I32, MAX_I32, 0, 0, 0),
        (-65536, 32768, 1966110, -983099, 3),
        (1, -1, -59, 59, 60),
        (0, 0, -119, 119, 60),
        (MAX_I32 - 1, MIN_I32 + 1, 120, -120, 3),
        (MIN_I32, MAX_I32, 60, -60, 3),
        (0, 0, MIN_I32, MAX_I32, 64),
        (MAX_I32, 0, 60, -65536, 600),
    ]
    for case in cases:
        expected = fixed_trace(*case)
        for run in (1, 2):
            actual = subprocess.check_output(["bash", launcher, *map(str, case)])
            if actual != expected:
                raise SystemExit(f"Signed replay mismatch for {case} on run {run}")
    print(f"Both runs of all {len(cases)} signed replays match the reference.")


if __name__ == "__main__":
    check(sys.argv[1])
