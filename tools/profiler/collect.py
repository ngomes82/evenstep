"""Profile existing benchmarks and viewer inputs with an isolated timed replay."""

import argparse
import csv
from datetime import datetime, timezone
from math import ceil
import json
import os
from pathlib import Path
import re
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
L1_EVENTS = DEFAULT_EVENTS[2:4]
# Only select a pair advertised by this perf installation. The generic
# cache counters have no portable level and are never used for L2.
L2_PAIRS = (
    ("l2_rqsts.all_demand_data_rd", "l2_rqsts.demand_data_rd_miss"),
    ("l2d_cache_rd", "l2d_cache_refill_rd"),
    ("l2_rqsts.references", "l2_rqsts.miss"),
)


def l2_pair(listing):
    names = set(re.findall(r"[a-z0-9_.-]+", listing.lower()))
    return next((pair for pair in L2_PAIRS if names.issuperset(pair)), None)


def discover_l2():
    try:
        listing = subprocess.run(["perf", "list"], capture_output=True, text=True, timeout=10,
                                 env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return l2_pair(listing.stdout) if not listing.returncode else None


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
            wanted.update(("sparse-10000", "mixed-10000", "dense-1024"))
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


def cache_rates(events, level, pair):
    """Pair like-for-like loads and misses, keeping PMUs and modifiers apart."""
    if not pair:
        return []
    grouped = {}
    for row in events:
        name = row["event"].lower()
        for i, alias in enumerate(pair):
            alias = alias.lower()
            if name == alias:
                scope = name.split("/", 1)[0] if "/" in name else ""
            elif name.startswith(alias + ":"):
                scope = name[len(alias):]
            elif name.count("/") == 2 and name.split("/", 2)[1] == alias:
                pmu, _, modifier = name.split("/")
                scope = pmu + (":" + modifier if modifier else "")
            else:
                continue
            grouped.setdefault(scope, [[], []])[i].append(row)
    rates = []
    for scope, (requests, misses) in grouped.items():
        if len(requests) != 1 or len(misses) != 1:
            continue
        total, missed = requests[0]["count"], misses[0]["count"]
        if total is None or missed is None or total <= 0 or not 0 <= missed <= total:
            continue
        rates.append({"level": level, "scope": scope, "requests": total, "misses": missed,
                      "request_event": requests[0]["event"], "miss_event": misses[0]["event"],
                      "miss_rate": missed / total})
    return rates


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
            message = run.stderr.strip() or (output.read_text().strip() if output.exists() else "")
            return {"unavailable": message[:500] or f"perf exited with {run.returncode}"}
        _, frames, steps = decode(run.stdout.splitlines())
        if frames != reference or work_signature(steps) != work_signature(baseline):
            raise ValueError("hardware counter replay diverged from the ordinary replay")
        counters = parse_events(output.read_text().splitlines()) if output.exists() else []
        if not counters:
            return {"unavailable": "perf returned no counters"}
        return {"scope": "whole_process", "events": counters}


def measure_caches(options, args, reference, baseline):
    events = options.perf_event or DEFAULT_EVENTS
    l2 = options.l2_events
    selected = list(dict.fromkeys([*events, *(l2 or ())]))
    report = hardware(options.reference, args, selected, reference, baseline)
    if "unavailable" in report and l2 and selected != list(events):
        # An unsupported symbolic event can make perf reject the entire list.
        reason = report["unavailable"]
        report = hardware(options.reference, args, events, reference, baseline)
        report["l2_error"] = reason
    if "events" in report:
        rows = report["events"]
        report["cache_rates"] = cache_rates(rows, "L1D", L1_EVENTS) + cache_rates(rows, "L2", l2)
        report["l2_events"] = l2
    return report


def compare_caches(current, previous):
    """Attach miss-rate changes only to counters measuring the same events."""
    hw = current["hardware"]
    if "events" not in hw:
        return
    matches = [p["hardware"] for p in previous
               if all(p.get(k) == current[k] for k in ("scene", "backend", "ticks", "final_hash"))
               and p.get("hardware", {}).get("scope") == hw["scope"]]
    if len(matches) != 1:
        hw["comparison"] = "Expected one matching hardware profile with identical final state."
        return
    # Also accept older phase reports containing raw perf rows only.
    old = matches[0].get("events", [])
    pairs = cache_rates(old, "L1D", L1_EVENTS) + cache_rates(old, "L2", hw["l2_events"])
    compared = 0
    for row in hw["cache_rates"]:
        for prior in pairs:
            if all(row[k] == prior[k] for k in ("level", "request_event", "miss_event")):
                row["baseline_miss_rate"] = prior["miss_rate"]
                row["change_pp"] = 100 * (row["miss_rate"] - prior["miss_rate"])
                compared += 1
    if not compared:
        hw["comparison"] = "No comparable cache counter pairs."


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
    if options.perf or options.perf_event or options.l2_events:
        result["hardware"] = measure_caches(options, args, reference, baseline)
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
    parser.add_argument("--l2-events", nargs=2, metavar=("REQUESTS", "MISSES"),
                        help="add an explicit matching perf event pair for L2")
    parser.add_argument("--cache-baseline", type=Path,
                        help="compare perf miss rates to an earlier phase profile JSONL")
    options = parser.parse_args()
    if options.cache_baseline:
        options.perf = True
    if options.l2_events and options.l2_events[0].lower() == options.l2_events[1].lower():
        parser.error("L2 requests and misses must be distinct events")
    if options.perf and not options.perf_event and not options.l2_events:
        options.l2_events = discover_l2()
    if options.samples < 1:
        parser.error("expected a positive sample count")
    try:
        if options.cache_baseline:
            previous = [json.loads(line) for line in options.cache_baseline.read_text().splitlines()
                        if line.strip()]
            if not any(p.get("hardware", {}).get("events") for p in previous):
                raise ValueError("cache baseline needs a profiler JSONL with recorded perf counters")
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
                if options.cache_baseline:
                    result["hardware"]["baseline"] = options.cache_baseline.name
                    compare_caches(result, previous)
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
