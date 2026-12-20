"""Summarize Evenstep --profile CSV from a file or stdin. Standard library only."""

import argparse
import json
import sys
from math import ceil
from statistics import median


STEP = ("step_ns", "active", "substeps", "flights", "refreshes", "solves",
        "contact_rows", "joint_rows", "row_visits")
BROAD = ("queries", "visits", "candidates", "reinserts", "rotations")
CCD = ("pairs", "intervals", "impacts", "events_exhausted", "searches_exhausted",
       "precision_stops", "sensor_limits", "limited_bodies")
MEMORY = ("bodies", "joints", "contacts", "flights", "solver", "ccd", "other")
FIELDS = {"PF": STEP, "PW": BROAD + CCD, "PM": MEMORY}


def read_profile(lines):
    """Require exactly one ordered triplet per completed local tick."""
    result = []
    expected = "PF"
    for line in lines:
        tag, _, tail = line.partition(",")
        if tag not in FIELDS:
            continue
        tick, *values = map(int, tail.split(","))
        if (tag != expected or tick != len(result) + 1 or len(values) != len(FIELDS[tag])
                or min(values) < 0):
            raise ValueError(f"invalid {tag} row, expected {expected} for tick {len(result) + 1}")
        row = dict(zip(FIELDS[tag], values, strict=True))
        if tag == "PF":
            step = row
            expected = "PW"
        elif tag == "PW":
            step.update(row)
            expected = "PM"
        else:
            step["memory"] = row
            result.append(step)
            expected = "PF"
    if not result or expected != "PF":
        raise ValueError("missing or incomplete profile, use --profile with at least one tick")
    return result


def work_signature(steps):
    return [{key: value for key, value in step.items() if key != "step_ns"} for step in steps]


def summary(samples):
    """Pool step latency across identical runs. Report work for one rollout."""
    steps = samples[0]
    signature = work_signature(steps)
    for sample in samples[1:]:
        if work_signature(sample) != signature:
            raise ValueError("work or buffer capacity differed between repeats")
    ns = sorted(s["step_ns"] for sample in samples for s in sample)
    active = [s["step_ns"] for sample in samples for s in sample if s["active"]]
    durations = [sum(s["step_ns"] for s in sample) for sample in samples]
    growth = [tick for tick, (prev, cur) in enumerate(zip(steps, steps[1:]), 2)
              if any(cur["memory"][k] > prev["memory"][k] for k in MEMORY)]

    def totals(keys):
        return {key: sum(step[key] for step in steps) for key in keys}

    return {
        "ticks": len(steps), "repeats": len(samples), "step_loop_samples_ns": durations,
        "median_step_ns": median(ns), "p95_step_ns": ns[ceil(.95 * len(ns)) - 1],
        "max_step_ns": ns[-1], "median_active_step_ns": median(active) if active else None,
        "steps_per_second": len(steps) * 1e9 / median(durations) if median(durations) else None,
        "idle_ticks": sum(s["active"] == 0 for s in steps),
        "work": totals(STEP[2:]), "broad_phase": totals(BROAD), "totals": totals(CCD),
        "peak_tracked_bytes": max(sum(s["memory"].values()) for s in steps),
        "final_capacity_bytes": steps[-1]["memory"],
        "capacity_growth_ticks_after_first": len(growth),
        "last_capacity_growth_tick_after_first": growth[-1] if growth else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=argparse.FileType("r"), nargs="?", default=sys.stdin)
    parser.add_argument("--ticks", action="store_true", help="emit one JSON object per tick")
    args = parser.parse_args()
    try:
        steps = read_profile(args.file)
        if args.ticks:
            for tick, step in enumerate(steps, 1):
                print(json.dumps({"tick": tick, **step}, sort_keys=True))
        else:
            print(json.dumps(summary([steps]), indent=2, sort_keys=True))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
