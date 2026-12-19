"""Repeatable headless workloads. Emit JSON lines for comparing builds."""

import json
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

from check_rotation import ONE, box, replay, replay_command


def scenes():
    # Same density at each size. The individual rotors cannot touch.
    for count in (16, 64, 128):
        rotors = [box(x=4 * ONE * i, omega=ONE, h=ONE // 8) for i in range(count)]
        yield f"sparse-{count}", 60, rotors, {}

    tower = [box(y=(2 * i + 1) * ONE) for i in range(8)]
    yield "tower", 240, tower, {"gravity": -642908, "wall": (-4 * ONE, -ONE, 4 * ONE, 0)}

    resting = [box(x=3 * ONE * i, y=ONE) for i in range(32)]
    yield "sleep", 300, resting, {"gravity": -7200, "wall": (-2 * ONE, -ONE, 100 * ONE, 0)}

    needles = [box(y=i * ONE, vx=240 * ONE, w=4, h=64, e=ONE) for i in range(8)]
    corridor = (-2 * ONE - 1, -ONE, -2 * ONE, 9 * ONE, 2 * ONE, -ONE, 2 * ONE + 1, 9 * ONE)
    yield "thin-walls", 60, needles, {"wall": corridor}


def measure(launcher, name, ticks, bodies, options):
    # Capture work counts and sleep behavior outside the timed path.
    frames = replay(launcher, ticks, bodies, stats=True, **options)
    totals = {key: sum(frame["stats"][key] for frame in frames.values())
              for key in frames[0]["stats"]}
    sleep = next((n for n, f in frames.items() if all(b[-1] for b in f["B"].values())), None)
    cmd = replay_command(launcher, ticks, bodies, final=True, **options)
    reference = subprocess.check_output(cmd)
    samples = []
    for _ in range(5):
        start = perf_counter_ns()
        result = subprocess.check_output(cmd)
        samples.append(perf_counter_ns() - start)
        assert result == reference, name
    return {"scene": name, "bodies": len(bodies), "ticks": ticks, "first_all_asleep": sleep,
            "median_process_ns": median(samples), "samples_ns": samples, "totals": totals}


if __name__ == "__main__":
    for case in scenes():
        print(json.dumps(measure(sys.argv[1], *case), sort_keys=True), flush=True)
