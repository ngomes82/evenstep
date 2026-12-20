"""Analytic checks for the rigid replay, run against two fresh processes."""

from itertools import zip_longest
import subprocess
import sys

ONE = 65536
TURN = 411775
QUARTER = 102944
DIAGONAL = 51472
FLOOR = (-5 * ONE, -ONE, 5 * ONE, 0)


def box(x=0, y=0, vx=0, vy=0, w=ONE, h=ONE, mass=ONE, e=0, angle=0, omega=0):
    return x, y, vx, vy, w, h, mass, e, angle, omega


def replay_command(launcher, ticks, bodies, *events, gravity=0, wall=(), method="rk4",
                   final=False, stats=False, limits=None, friction=None, broad_phase=None, queries=(),
                   colliders=(), report=False, substeps=None, iterations=None, impact_threshold=None):
    args = ["--stats"] if stats else []
    if report:
        args.append("--events")
    if impact_threshold is not None:
        args.extend(("--impact-threshold", impact_threshold))
    if substeps is not None:
        args.extend(("--substeps", substeps))
    if iterations is not None:
        args.extend(("--iterations", iterations))
    if broad_phase is not None:
        args.extend(("--broad-phase", broad_phase))
    if limits is not None:
        args.extend(("--limits", *limits))
    if friction is not None:
        args.extend(("--friction", *friction))
    args.extend((method, gravity, ticks, len(bodies)))
    for body in bodies:
        args.extend(body)
    args.extend(wall)
    for spec in colliders:
        args.extend(spec)
    for event in events:
        args.extend(("at", *event))
    for request in queries:
        args.extend(("query", *request))
    mode = "rigid-final" if final else "rigid"
    return ["bash", launcher, mode, *map(str, args)]


def physical_rows(raw):
    """Keep ordering, contact loads and CCD outcomes. Only work counts vary."""
    for line in raw.splitlines():
        if line.startswith(b"Q,"):
            continue
        if line.startswith(b"D,"):
            fields = line.split(b",")
            line = b",".join(fields[:2] + fields[4:])
        yield line


def replay(launcher, ticks, bodies, *events, gravity=0, wall=(), method="rk4", final=False,
           invalid=False, stats=False, limits=None, friction=None, broad_phase=None, queries=(),
           colliders=(), report=False, substeps=None, iterations=None, impact_threshold=None):
    command = replay_command(launcher, ticks, bodies, *events, gravity=gravity, wall=wall,
                             method=method, final=final, stats=stats, limits=limits,
                             friction=friction, broad_phase=broad_phase, queries=queries,
                             colliders=colliders, report=report, substeps=substeps, iterations=iterations,
                             impact_threshold=impact_threshold)
    reference = None
    if broad_phase is None:
        reference = replay_command(launcher, ticks, bodies, *events, gravity=gravity, wall=wall,
                                   method=method, final=final, stats=stats, limits=limits,
                                   friction=friction, broad_phase="exhaustive", queries=queries,
                                   colliders=colliders, report=report, substeps=substeps, iterations=iterations,
                                   impact_threshold=impact_threshold)
    if invalid:
        for cmd in (command, reference):
            if cmd is not None:
                result = subprocess.run(cmd, capture_output=True)
                assert result.returncode == 2, (cmd, result)
        return
    raw = subprocess.check_output(command)
    assert raw == subprocess.check_output(command), ("rigid replay diverged", command)
    if reference is not None:
        expected = subprocess.check_output(reference)
        for actual, baseline in zip_longest(physical_rows(raw), physical_rows(expected)):
            assert actual == baseline, ("broad-phase mismatch", actual, baseline, command)
    frames = {}
    counts = {}
    for line in raw.decode("ascii").splitlines():
        tag, tick, *values = line.split(",")
        tick = int(tick)
        row = tuple(map(int, values))
        if tag == "W":
            frames[tick] = {"active": row[0], "B": {}, "R": {}, "P": [], "T": [],
                            "limited": False, "frozen": []}
        elif tag == "D":
            fields = ("pairs", "intervals", "impacts", "events_exhausted",
                      "searches_exhausted", "precision_stops", "limited_bodies")
            frames[tick]["stats"] = dict(zip(fields, row, strict=True))
        elif tag == "Q":
            fields = ("queries", "visits", "candidates", "reinserts", "rotations",
                      "body_height", "wall_height", "body_ratio", "wall_ratio")
            frames[tick]["broad"] = dict(zip(fields, row, strict=True))
        elif tag == "F":
            frames[tick]["frozen"].append(row[0])
        elif tag == "L":
            frames[tick]["limited"] = True
        elif tag in ("B", "R"):
            frames[tick][tag][row[0]] = row[1:]
        elif tag == "BM":
            assert len(row) == 5 and row[0] not in frames[tick].get(tag, {}), line
            frames[tick].setdefault(tag, {})[row[0]] = row[1:]
        elif tag == "Z":
            assert not row, line
            frames[tick]["snapshot"] = True
        elif tag == "X":
            assert len(row) == 3 and row[0] not in frames[tick].get(tag, {}), line
            frames[tick].setdefault(tag, {})[row[0]] = row[1:]
        elif tag in ("M", "N"):
            assert len(row) == (2 if tag == "M" else 7) and row[0] not in frames[tick].get(tag, {}), line
            frames[tick].setdefault(tag, {})[row[0]] = row[1] if tag == "M" else row[1:]
        elif tag in ("P", "T"):
            frames[tick][tag].append(row)
        elif tag in ("IM", "RM"):
            assert len(row) == (9 if tag == "IM" else 6), line
            assert tag != "IM" or (report and row[-2] > 0 and row[-1] > 0), line
            frames[tick].setdefault(tag, []).append(row)
        elif tag in ("G", "I"):
            assert len(row) == (7 if tag == "G" else 8) and row[0] not in frames[tick].get(tag, {}), line
            frames[tick].setdefault(tag, {})[row[0]] = row[1:]
        elif tag == "V":
            points = frames[tick].setdefault("V", {}).setdefault(row[0], [])
            assert len(row) == 6 and row[1] == len(points), line
            points.append(row[2:])
        elif tag == "K":
            assert len(row) == 5, line
            frames[tick].setdefault("K", []).append(row)
        elif tag in ("JB", "JM"):
            assert len(row) == (5 if tag == "JB" else 2), line
            frames[tick].setdefault(tag, []).append(row)
        elif tag == "J":
            assert len(row) == 13 and row[0] not in frames[tick].get("J", {}), line
            frames[tick].setdefault("J", {})[row[0]] = row[1:]
        elif tag == "Y":
            assert report and len(row) == 1 and row[0] > 0, line
            frames[tick]["sensor_limits"] = row[0]
        elif tag in ("E", "S"):
            assert report and len(row) == (5 if tag == "E" else 3), line
            frames[tick].setdefault(tag, []).append(row)
        elif tag == "U":
            index, count = row
            assert 0 <= index < len(queries) and queries[index][0] == tick and index not in counts
            counts[index] = count
            frames[tick].setdefault("queries", {})[index] = []
        elif tag in ("O", "H", "A"):
            assert len(row) == {"O": 3, "H": 11, "A": 8}[tag], line
            frames[tick]["queries"][row[0]].append(row[1:])
        else:
            raise AssertionError(line)
    assert list(frames) == ([ticks] if final else list(range(ticks + 1)))
    for index, request in enumerate(queries):
        assert len(frames[request[0]]["queries"][index]) == counts[index], request
    for frame in frames.values():
        assert frame["B"].keys() == frame["R"].keys()
        assert ("stats" in frame) == stats
        assert ("broad" in frame) == stats
        if stats:
            assert frame["stats"]["limited_bodies"] == len(frame["frozen"]), frame
            assert frame["limited"] == bool(frame["frozen"]), frame
    return frames


def check(launcher):
    # A 2x2 square of mass 3 has I=2. Two torques sum for one tick,
    # producing alpha=7200, delta omega=120 and RK4 displacement=1.
    heavy = box(mass=3 * ONE)
    torque = (1, "torque", 0, 7200)
    frames = replay(launcher, 2, [heavy], torque, torque)
    assert frames[1]["R"][0] == (1, 120, 2 * ONE), frames[1]
    assert frames[2]["R"][0] == (3, 120, 2 * ONE)
    assert frames[2]["B"][0][:4] == (0, 0, 0, 0)
    euler = replay(launcher, 1, [heavy], torque, torque, method="euler", final=True)
    assert euler[1]["R"][0] == (2, 120, 2 * ONE)
    edited = replay(launcher, 1, [heavy], (1, "material", 0, 6 * ONE, 0), torque, torque)
    assert edited[1]["R"][0] == (0, 60, 4 * ONE)

    # Same momentum, different lever arm. A rightward kick above the
    # center rotates clockwise and wraps through zero.
    kick = replay(launcher, 1, [heavy], (1, "kick", 0, 3 * ONE, 0, 0, ONE))[1]
    center = replay(launcher, 1, [heavy], (1, "impulse", 0, 3 * ONE, 0))[1]
    assert kick["B"][0][:4] == center["B"][0][:4] == (ONE // 60, 0, ONE, 0)
    assert kick["R"][0] == (TURN - 1638, -3 * ONE // 2, 2 * ONE)
    assert center["R"][0] == (0, 0, 2 * ONE)
    wrapped = replay(launcher, 1, [heavy], (1, "spin", 0, -1, 120))
    assert wrapped[1]["R"][0][:2] == (1, 120)

    # Fractional inertia below a single displayed unit must still be usable.
    tiny = replay(launcher, 1, [box(w=1, h=1)], (1, "torque", 0, 1))[1]
    assert tiny["R"][0][2] == 0 and tiny["R"][0][1] > 0, tiny

    # The enclosing AABBs overlap, but the parallel thin boxes have a
    # separating axis. Conversely, rotating a horizontal bar can bury it
    # in a floor that its unrotated shape cleared.
    bar = dict(w=2 * ONE, h=ONE // 4, angle=DIAGONAL)
    separated = replay(launcher, 0, [box(**bar), box(-ONE, ONE, **bar)])[0]
    assert separated["P"] == [] and separated["B"][1][4] == 1
    replay(launcher, 0, [box(**bar), box(0, ONE // 2, **bar)], invalid=True)
    replay(launcher, 0, [box(y=ONE, w=2 * ONE, h=ONE // 4, angle=QUARTER)],
           wall=FLOOR, invalid=True)
    replay(launcher, 1, [box(y=ONE, w=2 * ONE, h=ONE // 4)],
           (1, "spin", 0, QUARTER, 0), wall=FLOOR, invalid=True)

    # Two equal squares meet along their common 45-degree normal. The
    # two-point elastic response exchanges velocities without a spin kick.
    pair = [box(vx=61440, vy=61440, angle=DIAGONAL, e=ONE),
            box(92682, 92682, angle=DIAGONAL, e=ONE)]
    diagonal = replay(launcher, 1, pair)
    points = diagonal[0]["P"]
    assert len(points) == 2 and all(p[5:7] == (46341, 46341) for p in points), points
    after = diagonal[1]
    for i, expected in enumerate((0, 61440)):
        assert all(abs(v - expected) <= 8 for v in after["B"][i][2:4]), after
        assert abs(after["R"][i][1]) <= 8, after

    # An elevated diamond hits a flat face. Only the lower square sees
    # a substantial lever arm. Total x momentum is conserved.
    pair = [box(vx=61440), box(ONE + 92682 + 1024, ONE // 2, angle=DIAGONAL)]
    hit = replay(launcher, 1, pair)[1]
    assert len(hit["P"]) == 1 and hit["P"][0][-1] > 0, hit
    assert hit["R"][0][1] > 0 and abs(hit["R"][1][1]) <= 4, hit
    assert 0 < hit["B"][1][2] < 61440 and sum(b[2] for b in hit["B"].values()) == 61440

    # A corner swings into the floor with zero incoming center velocity.
    rotor = box(y=ONE // 2 + 1024, w=2 * ONE, h=ONE // 2, omega=61440)
    turn = replay(launcher, 1, [rotor], wall=FLOOR)[1]
    assert turn["B"][0][3] > 0 and 0 < turn["R"][0][1] < 61440, turn
    # The CCD impulse can separate the corner before the frame ends.
    assert not turn["limited"] and turn["B"][0][1] > rotor[1], turn
    assert all(point[5:7] == (0, ONE) for point in turn["P"]), turn

    # A resting face balances gravity with two equal impulses. Torque
    # wakes the sleeping box, and removal preserves the other body's ID.
    stack = replay(launcher, 32, [box(y=ONE)], (32, "torque", 0, 60 * ONE),
                   gravity=-7200, wall=FLOOR)
    assert stack[31]["active"] == 0 and stack[31]["B"][0][-1] == 1, stack[31]
    assert [p[-1] for p in stack[31]["P"]] == [60 * ONE, 60 * ONE]
    assert stack[32]["active"] == 1 and stack[32]["R"][0][1] > 0, stack[32]
    removed = replay(launcher, 1, [box(), box(3 * ONE)], (1, "remove", 0))[1]
    assert set(removed["R"]) == {1}
    print("Rigid rotation, inertia, torque, oriented impacts and wake checks match.")


if __name__ == "__main__":
    check(sys.argv[1])
