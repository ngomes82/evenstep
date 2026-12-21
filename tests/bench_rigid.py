"""Repeatable headless workloads. Save a JSON Lines report for each run."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

from check_broad_phase import grid
from check_polygons import polygon
from check_rotation import ONE, box, replay, replay_command

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from step_profile import read_profile, summary  # noqa: E402


def dense_grid(side):
    """Elastic rows with exactly representable head-on impacts and rebounds."""
    pitch = 5 * ONE // 4
    edge = side * pitch // 2
    bodies = []
    for row in range(side):
        for col in range(side):
            x = col * pitch + pitch // 2 - edge
            y = row * pitch + pitch // 2 - edge
            speed = 60 * (ONE // 8)
            bodies.append(box(x, y, vx=speed if col % 2 == 0 else -speed,
                              w=ONE // 2, h=ONE // 2, e=ONE))
    walls = (-edge - ONE, -edge, -edge, edge, edge, -edge, edge + ONE, edge)
    return bodies, {"wall": walls}


def scenes():
    # Same density at each size. The individual rotors cannot touch.
    for count in (16, 64, 128):
        rotors = [box(x=4 * ONE * i, omega=ONE, h=ONE // 8) for i in range(count)]
        yield f"sparse-{count}", 60, rotors, {}

    points = [(ONE, 0), (ONE // 2, ONE), (-ONE // 2, ONE), (-ONE, 0),
              (-ONE // 2, -ONE), (ONE // 2, -ONE)]
    polys = [box(x=i * 4 * ONE, omega=ONE) for i in range(64)]
    yield "polygons", 60, polys, {"colliders": [polygon(i, points) for i in range(len(polys))]}

    tower = [box(y=(2 * i + 1) * ONE) for i in range(8)]
    yield "tower", 240, tower, {"gravity": -642908, "wall": (-4 * ONE, -ONE, 4 * ONE, 0)}

    resting = [box(x=3 * ONE * i, y=ONE) for i in range(32)]
    yield "sleep", 300, resting, {"gravity": -7200, "wall": (-2 * ONE, -ONE, 100 * ONE, 0)}

    needles = [box(y=i * ONE, vx=240 * ONE, w=4, h=64, e=ONE) for i in range(8)]
    corridor = (-2 * ONE - 1, -ONE, -2 * ONE, 9 * ONE, 2 * ONE, -ONE, 2 * ONE + 1, 9 * ONE)
    yield "thin-walls", 60, needles, {"wall": corridor}

    cluster = [box(2 * ONE * (i % 12), 2 * ONE * (i // 12)) for i in range(144)]
    yield "cluster", 30, cluster, {"friction": (ONE, ONE // 2)}

    # Force four substeps with sustained joint and motor work.
    shafts = [box(x=i * 4 * ONE) for i in range(32)]
    pins = [("joint", "revolute", i, -1, 0, 0, body[0], 0) for i, body in enumerate(shafts)]
    gears = [("joint", "gear", i, i + 1, 0, 0, 0, 0, 2 * ONE) for i in range(0, len(shafts), 2)]
    motors = [("motor", i, 3 * ONE, 10 * ONE) for i in range(0, len(shafts), 2)]
    yield "gears", 120, shafts, {"colliders": pins + gears + motors}
    for count in (1024, 10_000):
        for mixed in (False, True):
            label = "mixed" if mixed else "sparse"
            yield f"{label}-{count}", 10, grid(count, mixed), {}

    # Keep the v5 workload names and inputs unchanged. Each dense row
    # alternates between simultaneous neighbor hits and boundary rebounds.
    for side in (16, 32, 100):
        bodies, settings = dense_grid(side)
        yield f"dense-{len(bodies)}", 12, bodies, settings


def measure(launcher, name, ticks, bodies, options, backend, repeats):
    large = len(bodies) >= 1000
    frames = replay(launcher, ticks, bodies, stats=True, broad_phase=backend, final=large, **options)
    quality = {k: v for k, v in frames[ticks]["broad"].items() if k.endswith(("_height", "_ratio"))}
    sleep = None if large else next((n for n, f in frames.items()
                                     if all(b[-1] for b in f["B"].values())), None)
    cmd = replay_command(launcher, ticks, bodies, final=True, broad_phase=backend, **options)
    reference = subprocess.check_output(cmd)
    if backend == "exhaustive":
        tree = replay_command(launcher, ticks, bodies, final=True, broad_phase="tree", **options)
        assert reference == subprocess.check_output(tree), name

    # Preserve the original end-to-end series. Collect engine timings in
    # separate processes so profile output cannot inflate that baseline.
    samples, profiles, hashes = [], [], []
    for _ in range(repeats):
        start = perf_counter_ns()
        result = subprocess.check_output(cmd)
        samples.append(perf_counter_ns() - start)
        assert result == reference, name
        raw = subprocess.check_output([*cmd[:3], "--profile", "--hashes", *cmd[3:]])
        rows = raw.splitlines(keepends=True)
        assert b"".join(r for r in rows if not r.startswith((b"PF,", b"PW,", b"PM,", b"HS,"))) == reference, name
        final, = [r.strip().split(b",")[-1].decode("ascii") for r in rows if r.startswith(b"HS,")]
        hashes.append(final)
        steps = read_profile(r.decode("ascii") for r in rows)
        assert len(steps) == ticks
        profiles.append(steps)

    assert len(set(hashes)) == 1, name
    result = summary(profiles)
    if name.startswith("dense-"):
        assert result["totals"]["impacts"] >= len(bodies) and result["work"]["contact_rows"] > 0, name
        assert not result["totals"]["limited_bodies"] and not result["idle_ticks"], name
    return {"scene": name, "backend": backend, "bodies": len(bodies), "final_hash": hashes[0],
            "first_all_asleep": sleep, "counter_scope": "all_ticks", "final_quality": quality,
            "median_process_ns": median(samples), "samples_ns": samples,
            "machine": platform.machine(), "rattle_revision": os.environ.get("RATTLE_REV"),
            **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher")
    parser.add_argument("--scene", action="append", help="restrict to a named workload, repeatable")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--backend", choices=("tree", "exhaustive"))
    parser.add_argument("--suite", choices=("all", "v5", "dense"), default="all",
                        help="select original v5 workloads or the moving collision grids")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    jobs = []
    for case in scenes():
        name, _, bodies, _ = case
        if args.suite != "all" and name.startswith("dense-") != (args.suite == "dense"):
            continue
        if args.scene and name not in args.scene:
            continue
        backends = ("tree", "exhaustive") if len(bodies) < 1000 else ("tree",)
        for backend in backends:
            if args.backend and backend != args.backend:
                continue
            jobs.append((case, backend))
    missing = set(args.scene or ()) - {case[0] for case, _ in jobs}
    if missing:
        parser.error("unknown scene or unavailable backend for " + ", ".join(sorted(missing)))

    directory = Path(os.environ.get("EVENSTEP_BENCH_DIR", Path(__file__).resolve().parents[1] / "benchmarks"))
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    report = directory / f"bench-{stamp}.jsonl"
    partial = report.with_suffix(".jsonl.partial")
    # Flush each completed workload to the bind mount. Only complete runs
    # should match *.jsonl when collecting reports for comparison.
    with partial.open("x", encoding="utf-8") as stream:
        hashes = {}
        print(f"Writing {partial} ({args.samples} samples per workload)", flush=True)
        for index, (case, backend) in enumerate(jobs, 1):
            print(f"[{index}/{len(jobs)}] {case[0]} ({backend})", flush=True)
            result = measure(args.launcher, *case, backend, args.samples)
            assert hashes.setdefault(case[0], result["final_hash"]) == result["final_hash"], case[0]
            print(json.dumps(result, sort_keys=True), file=stream, flush=True)
    partial.rename(report)
    print(f"Saved {report}", flush=True)


if __name__ == "__main__":
    main()
