"""Decode Evenstep's public scene arguments and frame stream. No physics here."""

import csv
from collections import Counter, defaultdict


EVENT_ARGS = {
    "gravity": 1, "wake": 1, "remove": 1, "remove-solid": 1, "torque": 2,
    "kick": 5, "spin": 3, "impulse": 3, "move": 3, "material": 3,
    "friction": 3, "solid-friction": 3, "filter": 5, "wall-filter": 5,
    "motor": 3, "servo": 5, "drive": 2, "stop": 1, "limits": 3, "unlimit": 1,
    "length": 2, "tune": 3, "remove-joint": 1, "lock": 2,
}
JOINT_ARGS = {"revolute": 0, "prismatic": 1, "weld": 0, "rope": 1, "distance": 1, "spring": 3}
QUERY_ARGS = {"point": 2, "aabb": 4, "circle": 3, "box": 5, "ray": 4,
              "ray-all": 4, "cast": 7, "cast-all": 7}
FIELDS = {"W": 1, "B": 8, "R": 4, "D": 7, "Q": 9, "L": 0, "F": 1, "J": 13,
          "P": 8, "T": 7, "C": 6, "U": 2, "H": 11, "O": 3, "E": 5, "S": 3, "Y": 1}
DEFAULT_FILTER = (1, 4294967295, 0, 0)


def scene(args):
    """Recover immutable geometry and scheduled edits omitted from B/R rows."""
    tokens = iter(args)

    def take():
        token = next(tokens, None)
        if token is None:
            raise ValueError("incomplete scene arguments")
        return token

    def numbers(n):
        return [int(take()) for _ in range(n)]

    mode = take()
    if mode not in ("rigid", "scene"):
        raise ValueError("use rigid or scene, with output for every tick")
    head = take()
    if mode == "rigid" and head == "--stats":
        head = take()
    report = head == "--events"
    if report:
        head = take()
    substeps, iterations = None, 8
    if mode == "rigid":
        if head == "--substeps":
            substeps, head = int(take()), take()
            if not 1 <= substeps <= 32:
                raise ValueError("substeps must be in 1..32")
        if head == "--iterations":
            iterations, head = int(take()), take()
            if iterations < 1:
                raise ValueError("iterations must be positive")
        for flag, size in (("--broad-phase", 1), ("--limits", 2), ("--friction", 2)):
            if head == flag:
                for _ in range(size):
                    take()
                head = take()
    method = "rk4"
    if head in ("rk4", "euler"):
        method, head = head, take()
    gravity = int(head)
    ticks, count = numbers(2)
    if count < 1 or ticks < 0:
        raise ValueError("the scene needs at least one body and a nonnegative tick count")
    bodies = [numbers(10) if mode == "rigid" else numbers(8) + [0, 0] for _ in range(count)]
    if any(b[4] <= 0 or b[5] <= 0 for b in bodies):
        raise ValueError("body half sizes must be positive")
    walls, events, queries = [], [], []
    shapes = ["box"] * count
    filters, wall_filters = [DEFAULT_FILTER] * count, []
    joints, locks = [], [0] * count
    for token in tokens:
        if token in ("joint", "lock", "limits", "motor", "drive", "servo", "collide"):
            if mode != "rigid" or events or queries:
                raise ValueError("place joint definitions before edits and queries in rigid scenes")
            if token == "joint":
                kind = take()
                if kind not in JOINT_ARGS:
                    raise ValueError("unknown joint " + kind)
                a, b, ax, ay, bx, by = numbers(6)
                if not 0 <= a < count or not -1 <= b < count or a == b:
                    raise ValueError("invalid joint endpoints")
                args = numbers(JOINT_ARGS[kind])
                joints.append(dict(kind=kind, a=a, b=b, pa=[ax, ay], pb=[bx, by],
                                   params=args, limits=None, motor=None, collide=False))
            elif token == "lock":
                body, mask = numbers(2)
                if not 0 <= body < count or not 0 <= mask <= 7:
                    raise ValueError("invalid body lock")
                locks[body] = mask
            else:
                index = int(take())
                if not 0 <= index < len(joints):
                    raise ValueError("unknown joint ID")
                if token == "limits":
                    joints[index]["limits"] = numbers(2)
                elif token == "collide":
                    joints[index]["collide"] = bool(int(take()))
                else:
                    joints[index]["motor"] = [token, *numbers(EVENT_ARGS[token] - 1)]
        elif token in ("shape", "filter", "wall-filter"):
            if mode != "rigid" or events or queries:
                raise ValueError("place rigid collider definitions before edits and queries")
            target = wall_filters if token == "wall-filter" else filters
            index = int(take())
            if not 0 <= index < len(target):
                raise ValueError("unknown collider ID")
            if token == "shape":
                kind = take()
                w, h = bodies[index][4:6]
                if kind not in ("box", "circle", "capsule"):
                    raise ValueError("unknown shape " + kind)
                if (kind == "circle" and w != h) or (kind == "capsule" and w < h):
                    raise ValueError("invalid half sizes for " + kind)
                shapes[index] = kind
            else:
                target[index] = numbers(4)
        elif token == "at":
            tick, action = int(take()), take()
            if queries or not 1 <= tick <= ticks or (events and tick < events[-1][0]):
                raise ValueError("schedule edits in tick order before queries")
            if action not in EVENT_ARGS:
                raise ValueError("unknown action " + action)
            events.append([tick, action, *numbers(EVENT_ARGS[action])])
        elif token == "query":
            tick, kind = int(take()), take()
            if not 0 <= tick <= ticks:
                raise ValueError("query tick is outside the replay")
            while kind in ("bodies", "walls", "awake", "physical", "mask", "skip-body", "skip-wall"):
                if kind.startswith("skip-") or kind == "mask":
                    take()
                kind = take()
            if kind not in QUERY_ARGS:
                raise ValueError("unknown query " + kind)
            queries.append([tick, kind, *numbers(QUERY_ARGS[kind])])
        else:
            if events or queries:
                raise ValueError("place wall bounds before edits and queries")
            walls.append([int(token), *numbers(3)])
            wall_filters.append(DEFAULT_FILTER)
    return dict(mode=mode, method=method, gravity=gravity, ticks=ticks, bodies=bodies,
                walls=walls, events=events, queries=queries, shapes=shapes, report=report,
                filters=filters, wallFilters=wall_filters, joints=joints, locks=locks,
                substeps=substeps, iterations=iterations)


def frames(stream, meta):
    """A new W header closes the previous tick. EOF closes the final tick."""
    frame = None
    expected = 0
    body_ids, spin_ids = set(), set()
    live = set(range(len(meta["bodies"])))
    removals = defaultdict(list)
    removed_joints = defaultdict(list)
    linked = set(range(len(meta["joints"])))
    for tick, action, target, *_ in meta["events"]:
        if action == "remove":
            removals[tick].append(target)
        if action == "remove-joint":
            removed_joints[tick].append(target)
    queries = defaultdict(list)
    for index, query in enumerate(meta["queries"]):
        queries[query[0]].append(index)

    def validate():
        tick = frame["tick"]
        live.difference_update(removals.get(tick, ()))
        if body_ids != live:
            raise ValueError(f"body IDs disagree with the scene at tick {tick}")
        linked.difference_update(removed_joints.get(tick, ()))
        if tick in removals:
            for i, joint in enumerate(meta["joints"]):
                if joint["a"] not in live or (joint["b"] >= 0 and joint["b"] not in live):
                    linked.discard(i)
        if [row[0] for row in frame["J"]] != sorted(linked):
            raise ValueError(f"joint IDs disagree with the scene at tick {tick}")
        if meta["mode"] == "rigid" and body_ids != spin_ids:
            raise ValueError(f"missing or inconsistent rotation data at tick {tick}")
        if [q[0] for q in frame["U"]] != queries.get(tick, []):
            raise ValueError(f"missing or inconsistent queries at tick {tick}")
        hits = Counter(row[0] for tag in ("H", "O") for row in frame[tag])
        if any(hits[index] != count for index, count in frame["U"]):
            raise ValueError(f"incomplete query result at tick {tick}")

    for line, row in enumerate(csv.reader(stream), 1):
        if not row or (frame is None and row[0] != "W"):
            continue  # Bazel startup output can precede the first frame.
        tag = row[0]
        if tag not in FIELDS or len(row) != FIELDS[tag] + 2:
            raise ValueError(f"unexpected replay row on line {line}: {tag[:30]}")
        tick, *values = map(int, row[1:])
        if tag == "W":
            if tick != expected or tick > meta["ticks"]:
                raise ValueError(f"expected tick {expected}, got {tick}. Check scene arguments.")
            if frame is not None:
                validate()
                yield frame
            frame = {"tick": tick, "active": values[0], "B": [], "R": [], "P": [], "J": [],
                     "C": [], "F": [], "T": [], "H": [], "O": [], "U": [], "S": [], "E": []}
            body_ids, spin_ids = set(), set()
            expected += 1
            continue
        if tick != frame["tick"]:
            raise ValueError(f"row outside its frame on line {line}")
        if tag in ("B", "R"):
            ids = body_ids if tag == "B" else spin_ids
            if not 0 <= values[0] < len(meta["bodies"]) or values[0] in ids:
                raise ValueError(f"unknown or duplicate {tag} ID on line {line}")
            ids.add(values[0])
        if tag in ("U", "H", "O"):
            if not 0 <= values[0] < len(meta["queries"]) or meta["queries"][values[0]][0] != tick:
                raise ValueError(f"query on line {line} does not match scene arguments")
            if tag != "U":
                targets = meta["walls"] if values[1] else meta["bodies"]
                if not 0 <= values[2] < len(targets):
                    raise ValueError(f"unknown query target on line {line}")
        if tag in ("D", "Q"):
            frame[tag] = values
        elif tag == "Y":
            frame["sensorLimits"] = values[0]
        elif tag == "L":
            frame["limited"] = True
        else:
            # Preserve integer precision for large impulses and inertia in JS.
            if tag in ("P", "R", "C"):
                values[-1] = str(values[-1])
            elif tag == "T":
                values[-2] = str(values[-2])
            frame[tag].append(values)
    if frame is None:
        raise ValueError("no replay frames received. Check the launcher output and scene arguments.")
    validate()
    yield frame
    if expected != meta["ticks"] + 1:
        raise ValueError(f"replay stopped at tick {expected - 1} of {meta['ticks']}")
