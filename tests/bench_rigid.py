"""Repeatable headless workloads. Emit JSON lines for comparing builds."""

import json
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

from check_broad_phase import grid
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

    cluster = [box(2 * ONE * (i % 12), 2 * ONE * (i // 12)) for i in range(144)]
    yield "cluster", 30, cluster, {"friction": (ONE, ONE // 2)}
    for count in (1024, 10_000):
        for mixed in (False, True):
            label = "mixed" if mixed else "sparse"
            yield f"{label}-{count}", 10, grid(count, mixed), {}


def measure(launcher, name, ticks, bodies, options, backend):
    # Capture work counts and sleep behavior outside the timed path.
    large = len(bodies) >= 1000
    frames = replay(launcher, ticks, bodies, stats=True, broad_phase=backend,
                    final=large, **options)
    totals = {key: sum(frame["stats"][key] for frame in frames.values())
              for key in frames[ticks]["stats"]}
    work = {key: sum(frame["broad"][key] for frame in frames.values())
            for key in ("queries", "visits", "candidates", "reinserts", "rotations")}
    quality = {k: v for k, v in frames[ticks]["broad"].items() if k not in work}
    sleep = None if large else next((n for n, f in frames.items()
                                     if all(b[-1] for b in f["B"].values())), None)
    cmd = replay_command(launcher, ticks, bodies, final=True, broad_phase=backend, **options)
    reference = subprocess.check_output(cmd)
    if backend == "exhaustive":
        tree = replay_command(launcher, ticks, bodies, final=True, broad_phase="tree", **options)
        assert reference == subprocess.check_output(tree), name
    samples = []
    for _ in range(5):
        start = perf_counter_ns()
        result = subprocess.check_output(cmd)
        samples.append(perf_counter_ns() - start)
        assert result == reference, name
    return {"scene": name, "backend": backend, "bodies": len(bodies), "ticks": ticks,
            "first_all_asleep": sleep, "counter_scope": "last_tick" if large else "all_ticks",
            "broad_phase": work, "final_quality": quality,
            "median_process_ns": median(samples), "samples_ns": samples, "totals": totals}


if __name__ == "__main__":
    for case in scenes():
        backends = ("tree", "exhaustive") if len(case[2]) < 1000 else ("tree",)
        for backend in backends:
            print(json.dumps(measure(sys.argv[1], *case, backend), sort_keys=True), flush=True)
