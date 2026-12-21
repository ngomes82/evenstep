"""Profile existing benchmarks and viewer inputs with an isolated timed replay."""

import argparse
import csv
from datetime import datetime, timezone
from math import ceil
import json
import os
from pathlib import Path
import shlex
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory

from instrument import COUNTERS, PHASES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE.parent), str(ROOT / "tests")]
from bench_rigid import scenes  # noqa: E402
from check_rotation import replay_command  # noqa: E402
from step_profile import read_profile, summary, work_signature  # noqa: E402

COLUMNS = (*PHASES, "other")
DEFAULT_EVENTS = ("cycles", "instructions", "L1-dcache-loads", "L1-dcache-load-misses",
                  "cache-references", "cache-misses")


def arguments(tokens):
    args = list(tokens)
    if not args or args[0] not in ("rigid", "scene", "rigid-final", "scene-final"):
        raise ValueError("expected a persistent rigid or scene replay")
    if "--save" in args:
        raise ValueError("remove --save before profiling a replay repeatedly")
    if args[1:2] == ["--profile"]:
        args.pop(1)
    # The replay parses switches in a fixed order.
    pos = 1
    for flag in ("--stats", "--events"):
        if args[pos:pos+1] == [flag]:
            pos += 1
    if args[pos:pos+1] != ["--hashes"]:
        args.insert(pos, "--hashes")
    args.insert(1, "--profile")
    return args


def jobs(options):
    wanted = set(options.scene or ())
    if not wanted and not options.input:
        wanted = {"tower", "cluster", "gears", "thin-walls"}
        if options.backend == "tree":
            wanted.update(("sparse-10000", "mixed-10000"))
    if options.all or wanted:
        for name, ticks, bodies, settings in scenes():
            if options.all and options.backend == "exhaustive" and len(bodies) >= 1000:
                continue
            if not options.all and name not in wanted:
                continue
            wanted.discard(name)
            args = replay_command("", ticks, bodies, final=True, broad_phase=options.backend, **settings)
            yield name, arguments(args[2:])
            if not options.all and not wanted:
                break
    if wanted:
        raise ValueError(f"unknown workloads: {', '.join(sorted(wanted))}")
    for path in options.input:
        yield path.stem, arguments(shlex.split(path.read_text(encoding="utf-8-sig"), comments=True))


def phase_rows(lines, steps):
    rows = []
    for line in lines:
        if not line.startswith("PT,"):
            continue
        tick, *values = map(int, line.split(",")[1:])
        if (tick != len(rows) + 1 or tick > len(steps) or len(values) != len(PHASES) + len(COUNTERS)
                or min(values) < 0):
            raise ValueError(f"invalid PT row at tick {tick}")
        counters = dict(zip(COUNTERS, values[len(PHASES):], strict=True))
        values = values[:len(PHASES)]
        rest = steps[tick - 1]["step_ns"] - sum(values)
        if rest < 0:
            raise ValueError(f"overlapping phase intervals at tick {tick}")
        rows.append((values + [rest], counters))
    if len(rows) != len(steps):
        raise ValueError("missing PT rows from the profiler build")
    return rows


def replay(launcher, args):
    lines = subprocess.check_output(["bash", launcher, *args], text=True).splitlines()
    return decode(lines)


def decode(lines):
    frames = [line for line in lines if not line.startswith(("PF,", "PW,", "PM,", "PT,"))]
    return lines, frames, read_profile(lines)


def parse_events(lines):
    """Keep hybrid PMUs separate. A missing event is never a zero count."""
    results = []
    for row in csv.reader(lines, delimiter=";"):
        if len(row) < 5 or row[0].lstrip().startswith("#"):
            continue
        value, unit, event, _, percent = (field.strip() for field in row[:5])
        if not event:
            continue
        try:
            count = int(value)
        except ValueError:
            count = None
        results.append({"event": event, "unit": unit, "count": count,
                        "status": value if count is None else "ok",
                        "running_percent": percent or None})
    return results


def hardware(launcher, args, events, reference, baseline):
    """One separate whole-process measurement of the ordinary replay."""
    with TemporaryDirectory() as tmp:
        output = Path(tmp) / "events.csv"
        command = ["perf", "stat", "-x", ";", "--no-big-num", "-o", str(output)]
        for event in events:
            command.extend(("-e", event))
        command.extend(("--", "bash", launcher, *args))
        try:
            run = subprocess.run(command, capture_output=True, text=True, env=dict(os.environ, LC_ALL="C"))
        except OSError as exc:
            return {"unavailable": str(exc)}
        if run.returncode:
            return {"unavailable": run.stderr.strip()[:500] or f"perf exited with {run.returncode}"}
        _, frames, steps = decode(run.stdout.splitlines())
        if frames != reference or work_signature(steps) != work_signature(baseline):
            raise ValueError("hardware counter replay diverged from the ordinary replay")
        counters = parse_events(output.read_text().splitlines()) if output.exists() else []
        if not counters:
            return {"unavailable": "perf returned no counters"}
        return {"scope": "whole_process", "events": counters}


def measure(name, args, options):
    _, reference, baseline = replay(options.reference, args)
    hashes = [line.split(",")[-1] for line in reference if line.startswith("HS,")]
    if not hashes:
        raise ValueError(f"{name} has no state hash")
    samples, timers = [], []
    for n in range(options.samples):
        lines, frames, steps = replay(options.timed, args)
        if frames != reference or work_signature(steps) != work_signature(baseline):
            raise ValueError(f"{name} sample {n + 1} diverged from the ordinary replay")
        rows = phase_rows(lines, steps)
        if timers and [x[1] for x in timers[0]] != [x[1] for x in rows]:
            raise ValueError(f"{name} cache counters differed between repeats")
        samples.append(steps)
        timers.append(rows)

    result = summary(samples)
    if options.perf or options.perf_event:
        result["hardware"] = hardware(options.reference, args, options.perf_event or DEFAULT_EVENTS,
                                      reference, baseline)
        if "unavailable" in result["hardware"]:
            print("  Hardware counters unavailable. Details saved in report.", flush=True)
    total = sum(result["step_loop_samples_ns"])
    phases = {}
    for i, key in enumerate(COLUMNS):
        times = sorted(row[i] for sample in timers for row, _ in sample)
        phases[key] = {"mean_ns": sum(times) / len(times), "median_ns": median(times),
                       "p95_ns": times[ceil(.95 * len(times)) - 1],
                       "share": sum(times) / total if total else 0}
    backend = args[args.index("--broad-phase") + 1] if "--broad-phase" in args else "tree"
    if args[0].startswith("scene"):
        backend = "linear"
    return {
        "scene": name, "backend": backend, "rattle_revision": os.environ.get("RATTLE_REV"),
        "final_hash": hashes[-1], "phases": phases, **result,
        **{key: sum(counters[key] for _, counters in timers[0]) for key in COUNTERS},
        "ticks_data": [
            {"tick": t + 1, "active": s["active"], "visits": s["row_visits"],
             "impacts": s["impacts"], "candidates": s["candidates"],
             "reused": timers[0][t][1]["manifold_reuses"], **timers[0][t][1],
             "reinserts": s["reinserts"], "rotations": s["rotations"], "node_visits": s["visits"],
             "phase_ns": [sample[t][0] for sample in timers]}
            for t, s in enumerate(baseline)
        ],
    }


def write_html(path, reports):
    data = json.dumps({"keys": COLUMNS, "runs": reports}, separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "report.html").read_text(encoding="utf-8")
    with path.open("x", encoding="utf-8") as output:
        output.write(template.replace("__PROFILE_DATA__", data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", help=argparse.SUPPRESS)
    parser.add_argument("timed", help=argparse.SUPPRESS)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scene", action="append", help="repeat for multiple benchmark workloads")
    group.add_argument("--all", action="store_true", help="all benchmark workloads for this backend")
    parser.add_argument("--backend", choices=("tree", "exhaustive"), default="tree", help="benchmark backend")
    parser.add_argument("--input", type=Path, action="append", default=[], help="viewer scene file, repeatable")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--perf", action="store_true", help="also collect Linux perf stat for the reference process")
    parser.add_argument("--perf-event", action="append", help="replace the default perf events, repeatable")
    options = parser.parse_args()
    if options.samples < 1:
        parser.error("expected a positive sample count")
    try:
        cases = list(jobs(options))
        directory = Path(os.environ.get("EVENSTEP_BENCH_DIR", ROOT / "benchmarks")) / "profiles"
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("phases-%Y%m%dT%H%M%S.%fZ")
        data = directory / f"{stamp}.jsonl"
        partial = directory / f"{stamp}.jsonl.partial"
        reports = []
        with partial.open("x", encoding="utf-8") as output:
            for i, (name, args) in enumerate(cases, 1):
                print(f"[{i}/{len(cases)}] {name} ({options.samples} samples)", flush=True)
                result = measure(name, args, options)
                reports.append(result)
                print(json.dumps(result), file=output, flush=True)
        partial.rename(data)
        report = directory / f"{stamp}.html"
        write_html(report, reports)
        print(f"Saved {report} and {data}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
