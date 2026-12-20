"""Decode Evenstep's public scene arguments and frame stream. No physics here."""

import csv
from collections import Counter, defaultdict


EVENT_ARGS = {
    "velocity": 4, "target": 4, "force": 3, "force-at": 5, "damping": 3, "gravity-scale": 2,
    "gravity": 1, "wake": 1, "remove": 1, "remove-solid": 1, "torque": 2,
    "kick": 5, "spin": 3, "impulse": 3, "move": 3, "material": 3,
    "friction": 3, "solid-friction": 3, "surface": 4, "filter": 5, "wall-filter": 5,
    "motor": 3, "servo": 5, "drive": 2, "stop": 1, "limits": 3, "unlimit": 1,
    "brake": 2, "ramp": 4, "limited-servo": 6, "break": 3, "ratio": 2,
    "remove-collider": 1, "remove-sensor": 1, "remove-chain": 1,
    "length": 2, "tune": 3, "remove-joint": 1, "lock": 2,
}
JOINT_ARGS = {"revolute": 0, "prismatic": 1, "weld": 0, "rope": 1, "distance": 1,
              "spring": 3, "wheel": 4, "gear": 1}
QUERY_ARGS = {"point": 2, "aabb": 4, "circle": 3, "box": 5, "ray": 4, "distance": 2,
              "ray-all": 4, "cast": 7, "cast-all": 7}
BODY_TYPES = ("dynamic", "static", "kinematic")
CONTACT_EDITS = {"contact-material", "wall-material", "rule", "wall-rule"}
FIELDS = {"W": 1, "B": 8, "BM": 5, "R": 4, "D": 7, "Q": 9, "L": 0, "F": 1, "J": 13,
          "N": 7, "Z": 0, "M": 2, "I": 8, "X": 3, "G": 7, "V": 6, "K": 5, "A": 8,
          "P": 8, "T": 7, "C": 6, "U": 2, "H": 11, "O": 3, "E": 5, "S": 3, "Y": 1,
          "IM": 9, "RM": 6, "HS": 2, "JB": 5, "JM": 2, "PF": 9, "PW": 13, "PM": 7}
GEOMETRY_EDITS = {"spawn", "attach", "sensor", "remove-collider", "remove-sensor",
                  "add-solid", "add-trigger", "add-chain", "remove-chain"}
DEFAULT_FILTER = (1, 4294967295, 0, 0)


def scene(args, piece_counts=None):
    """Recover immutable geometry and scheduled edits omitted from B/R rows."""
    source_args = tuple(args)
    tokens = iter(source_args)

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
    profile = head == "--profile"
    if profile:
        head = take()
    if mode == "rigid" and head == "--stats":
        head = take()
    report = head == "--events"
    if report:
        head = take()
    hashes = head == "--hashes"
    if hashes:
        head = take()
    if head == "--check-rollback":
        head = take()
    substeps, iterations = None, 8
    friction = [0, 0]
    impact_threshold = 65536
    if mode == "rigid":
        if head == "--impact-threshold":
            impact_threshold, head = int(take()), take()
            if impact_threshold < 0:
                raise ValueError("negative impact threshold")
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
                if flag == "--friction":
                    friction = numbers(2)
                else:
                    for _ in range(size):
                        take()
                head = take()
    method = "rk4"
    if head in ("rk4", "euler"):
        method, head = head, take()
    gravity = int(head)
    ticks, count = numbers(2)
    if count < (0 if mode == "rigid" else 1) or ticks < 0:
        raise ValueError("invalid body or tick count")
    bodies = [numbers(10) if mode == "rigid" else numbers(8) + [0, 0] for _ in range(count)]
    if any(b[4] <= 0 or b[5] <= 0 for b in bodies):
        raise ValueError("body half sizes must be positive")
    walls, events, queries = [], [], []
    shapes = ["box"] * count
    motion = [[0, 65536, 0, 0] for _ in bodies]
    parts = [[i, 0, 0, 0, *b[4:7]] for i, b in enumerate(bodies)]
    surfaces = [None] * count
    materials, wall_materials, rules = [None] * count, [], []
    filters, wall_filters = [DEFAULT_FILTER] * count, []
    joints, locks = [], [0] * count
    body_birth = [0] * count
    primary = list(range(count))
    part_birth, part_end = [0] * count, [ticks + 1] * count
    outlines, generated = [], []
    expanded = False
    edges, wall_birth, wall_end = [], [], []

    def add_wall(bounds, tick, edge=None, sensor=False):
        walls.append(bounds)
        wall_birth.append(tick)
        wall_end.append(ticks + 1)
        wall_filters.append((1, 4294967295, 0, int(sensor)))
        edges.append(edge)
        wall_materials.append(None)

    def add_chain(tick):
        style, n = take(), int(take())
        if style not in ("open", "loop") or n < (3 if style == "loop" else 2):
            raise ValueError("invalid chain mode or point count")
        points = [numbers(2) for _ in range(n)]
        if style == "loop":
            points.append(points[0])
        first = len(walls)
        for (x, y), (u, v) in zip(points, points[1:]):
            if x == u and y == v:
                raise ValueError("zero-length chain segment")
            add_wall([min(x, u), min(y, v), max(x, u), max(y, v)], tick,
                     [first, len(points) - 1, x, y, u, v])
        return first

    def add_part(row, kind, tick, sensor=False):
        owner, x, y, angle, w, h, mass = row
        if not 0 <= owner < len(bodies) or min(w, h) <= 0 or mass < 0:
            raise ValueError("invalid part owner, size or mass")
        if (kind == "circle" and w != h) or (kind == "capsule" and h > w):
            raise ValueError("invalid half sizes for " + kind)
        parts.append(row)
        shapes.append(kind)
        filters.append((1, 4294967295, 0, int(sensor)))
        surfaces.append(None)
        materials.append(None)
        part_birth.append(tick)
        part_end.append(ticks + 1)

    def expand():
        # The engine appends generated pieces after authored colliders and
        # before runtime slots. Wait for X rows instead of partitioning twice.
        nonlocal expanded
        if expanded or piece_counts is None:
            return
        expanded = True
        for owner in outlines:
            generated.append(owner)
            for _ in range(piece_counts[owner] - 1):
                generated.append(len(parts))
                add_part([owner, 0, 0, 0, 1, 1, 0], "polygon", 0)
                filters[-1] = filters[owner]
                surfaces[-1] = surfaces[owner]
                materials[-1] = materials[owner]

    def contact_edit(action, tick):
        if mode != "rigid" or queries or (not tick and events):
            raise ValueError("place contact settings in rigid scenes before queries")
        wall = action.startswith("wall-")
        target = wall_materials if wall else materials
        deferred = tick and outlines and piece_counts is None
        if action.endswith("rule"):
            a, b = numbers(2)
            kind = take()
            if kind not in ("ignore", "default", "surface"):
                raise ValueError("unknown pre-solve rule")
            if not deferred and (not 0 <= a < len(parts) or not 0 <= b < len(target)
                                 or (not wall and parts[a][0] == parts[b][0])):
                raise ValueError("invalid rule pair")
            values = [a, b, kind]
            if kind == "surface":
                bounce, static, dynamic = numbers(3)
                if not 0 <= bounce <= 65536 or not 0 <= dynamic <= static:
                    raise ValueError("invalid rule surface")
                values.extend((bounce, static, dynamic))
            if not tick:
                rules.append([action, *values])
        else:
            slot, speed, length, one_way = numbers(4)
            if length < 0 or one_way not in (0, 1) or (not deferred and not 0 <= slot < len(target)):
                raise ValueError("invalid contact material")
            if one_way and not deferred and (edges[slot] if wall else shapes[slot] != "box"):
                raise ValueError("one-way platforms require a box or rectangular wall")
            values = [slot, speed, length, one_way]
            if not tick:
                target[slot] = values[1:]
        if tick:
            events.append([tick, action, *values])

    for token in tokens:
        if token in ("at", "query"):
            expand()
        if token in CONTACT_EDITS:
            contact_edit(token, 0)
        elif token in ("type", "gravity-scale", "damping"):
            owner = int(take())
            if mode != "rigid" or events or queries or not 0 <= owner < count:
                raise ValueError("place body settings before edits and queries in rigid scenes")
            if token == "type":
                motion[owner][0] = BODY_TYPES.index(take())
            elif token == "gravity-scale":
                motion[owner][1] = int(take())
            else:
                motion[owner][2:] = numbers(2)
                if min(motion[owner][2:]) < 0:
                    raise ValueError("negative damping")
        elif token in ("joint", "lock", "limits", "motor", "drive", "servo", "collide",
                       "break", "brake", "ramp", "limited-servo"):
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
                if kind == "gear" and (b < 0 or not args[0]):
                    raise ValueError("gears need two bodies and a nonzero ratio")
                if kind == "wheel" and min(args[2:]) < 0:
                    raise ValueError("negative suspension frequency or damping")
                joints.append(dict(kind=kind, a=a, b=b, pa=[ax, ay], pb=[bx, by],
                                   params=args, limits=None, motor=None, collide=False, thresholds=None))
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
                elif token == "break":
                    joints[index]["thresholds"] = numbers(2)
                elif token == "collide":
                    joints[index]["collide"] = bool(int(take()))
                else:
                    joints[index]["motor"] = [token, *numbers(EVENT_ARGS[token] - 1)]
        elif token == "outline":
            owner, size = int(take()), take()
            if size == "simplify":
                tolerance, n = numbers(2)
                if tolerance < 0:
                    raise ValueError("negative outline tolerance")
            else:
                n = int(size)
            if (mode != "rigid" or events or queries or not 0 <= owner < count
                    or shapes[owner] != "box" or not 3 <= n <= 64 or bodies[owner][6] <= 0):
                raise ValueError("outline needs an unused rigid primary, positive mass and 3..64 points")
            numbers(n * 2)
            outlines.append(owner)
            shapes[owner] = "polygon"
        elif token in ("chain", "part"):
            if mode != "rigid" or events or queries:
                raise ValueError("place rigid geometry before edits and queries")
            if token == "chain":
                add_chain(0)
            else:
                add_part(numbers(7), "box", 0)
        elif token in ("shape", "filter", "wall-filter", "density", "surface"):
            if mode != "rigid" or events or queries:
                raise ValueError("place rigid collider definitions before edits and queries")
            target = wall_filters if token == "wall-filter" else filters
            index = int(take())
            if not 0 <= index < len(target):
                raise ValueError("unknown collider ID")
            if token in ("density", "shape") and index in outlines:
                raise ValueError("outline uses the body's total mass and replaces its primary shape")
            if token == "surface":
                bounce, static, dynamic = numbers(3)
                if not 0 <= bounce <= 65536 or not 0 <= dynamic <= static:
                    raise ValueError("invalid collider surface")
                surfaces[index] = [bounce, static, dynamic]
            elif token == "density":
                if shapes[index] != "polygon" or int(take()) <= 0:
                    raise ValueError("density needs a polygon and a positive value")
            elif token == "shape":
                kind = take()
                w, h = parts[index][4:6]
                if kind == "polygon":
                    radius, samples = numbers(2)
                    if radius < 0 or not 3 <= samples <= 64:
                        raise ValueError("invalid polygon radius or sample count")
                    numbers(samples * 2)  # G/V records supply the engine's canonical hull.
                elif kind not in ("box", "circle", "capsule"):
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
            if action in GEOMETRY_EDITS and mode != "rigid":
                raise ValueError("runtime geometry edits require rigid mode")
            if action in CONTACT_EDITS:
                contact_edit(action, tick)
                continue
            if action in ("type", "gravity-scale", "velocity", "target", "force", "force-at", "damping"):
                if mode != "rigid":
                    raise ValueError("body motion commands require rigid mode")
                owner = int(take())
                if not 0 <= owner < len(bodies):
                    raise ValueError("unknown body ID")
                values = [BODY_TYPES.index(take())] if action == "type" else numbers(EVENT_ARGS[action] - 1)
                if action == "damping" and min(values) < 0:
                    raise ValueError("negative damping")
                events.append([tick, action, owner, *values])
                continue
            if action in ("spawn", "attach", "sensor"):
                owner = len(bodies) if action == "spawn" else int(take())
                kind = take()
                if action == "spawn":
                    mode_id = BODY_TYPES.index(kind) if kind in BODY_TYPES else 0
                    if kind in BODY_TYPES:
                        kind = take()
                    motion.append([mode_id, 65536, 0, 0])
                if kind == "polygon":
                    radius, n = numbers(2)
                    if radius < 0 or not 3 <= n <= 64:
                        raise ValueError("invalid runtime polygon")
                    numbers(2 * n)
                elif kind not in ("box", "capsule", "circle"):
                    raise ValueError("invalid runtime shape")
                slot = len(parts)
                if action == "spawn":
                    body = numbers(10)
                    bodies.append(body)
                    body_birth.append(tick)
                    primary.append(slot)
                    locks.append(0)
                    row = [owner, 0, 0, 0, *body[4:7]]
                else:
                    row = [owner, *numbers(5), 0 if action == "sensor" else int(take())]
                add_part(row, kind, tick, action == "sensor")
                events.append([tick, action, owner if action == "spawn" else slot])
                continue
            if action in ("add-chain", "add-solid", "add-trigger"):
                slot = len(walls)
                if action == "add-chain":
                    add_chain(tick)
                else:
                    add_wall(numbers(4), tick, sensor=action == "add-trigger")
                events.append([tick, action, slot])
                continue
            if action not in EVENT_ARGS:
                raise ValueError("unknown action " + action)
            args = numbers(EVENT_ARGS[action])
            slot = args[0]
            if action in ("remove-collider", "remove-sensor"):
                if not outlines or piece_counts is not None:
                    if not 0 <= slot < len(parts) or part_end[slot] <= tick:
                        raise ValueError("unknown or removed collider")
                    part_end[slot] = tick
            elif action == "remove-chain":
                if not 0 <= slot < len(edges) or not edges[slot] or edges[slot][0] != slot:
                    raise ValueError("remove-chain needs the first wall ID")
                for i in range(slot, slot + edges[slot][1]):
                    wall_end[i] = tick
            elif action == "remove-solid" and 0 <= slot < len(walls):
                wall_end[slot] = tick
            events.append([tick, action, *args])
        elif token == "query":
            tick, kind = int(take()), take()
            if not 0 <= tick <= ticks:
                raise ValueError("query tick is outside the replay")
            distance = kind == "distance" and mode == "rigid"
            while kind in ("bodies", "walls", "awake", "physical", "mask", "skip-body", "skip-wall"):
                if kind.startswith("skip-") or kind == "mask":
                    take()
                kind = take()
            if kind not in QUERY_ARGS:
                raise ValueError("unknown query " + kind)
            params = numbers(QUERY_ARGS[kind])
            if kind == "distance" and (not distance or params[0] == params[1]
                                       or any(i < 0 or i >= len(bodies) for i in params)):
                raise ValueError("distance needs two distinct rigid body IDs without filters")
            queries.append([tick, kind, *params])
        else:
            if events or queries:
                raise ValueError("place wall bounds before edits and queries")
            add_wall([int(token), *numbers(3)], 0)
    expand()
    return dict(mode=mode, method=method, gravity=gravity, ticks=ticks, bodies=bodies, motion=motion,
                outlines=outlines, generated=generated,
                outlineArgs=source_args if outlines and piece_counts is None else None,
                walls=walls, events=events, queries=queries, shapes=shapes, report=report, hashes=hashes,
                initialCount=count, bodyBirth=body_birth, primary=primary, edges=edges,
                wallBirth=wall_birth, wallEnd=wall_end, partBirth=part_birth, partEnd=part_end,
                parts=parts, surfaces=surfaces, friction=friction,
                materials=materials, wallMaterials=wall_materials, rules=rules, impactThreshold=impact_threshold,
                filters=filters, wallFilters=wall_filters, joints=joints, locks=locks,
                substeps=substeps, iterations=iterations, profile=profile)


def frames(stream, meta):
    """A new W header closes the previous tick. EOF closes the final tick."""
    frame = None
    expected = 0
    body_ids, spin_ids = set(), set()
    live = set()
    births = defaultdict(list)
    for i, t in enumerate(meta["bodyBirth"]):
        births[t].append(i)
    edits = {t for t, action, *_ in meta["events"] if action in GEOMETRY_EDITS}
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
        nonlocal meta
        tick = frame["tick"]
        if tick and meta["profile"] and not all(key in frame for key in ("PF", "PW", "PM")):
            raise ValueError(f"incomplete profile at tick {tick}")
        if meta["hashes"] and "stateHash" not in frame:
            raise ValueError(f"missing state hash at tick {tick}")
        if tick == 0 and meta["outlineArgs"]:
            counts = Counter(owner for _, owner, _ in frame["X"])
            if set(counts) != set(meta["outlines"]) or max(counts.values(), default=0) > 62:
                raise ValueError("outline pieces disagree with the scene")
            meta = scene(meta["outlineArgs"], counts)
            # Only these fields depend on the number of generated slots.
            keys = ("parts", "partBirth", "partEnd", "filters", "surfaces", "materials", "primary",
                    "shapes", "events", "generated")
            frame["resolved"] = {key: meta[key] for key in keys}
            edits.update(t for t, action, slot, *_ in meta["events"]
                         if action == "filter" and slot in meta["generated"])
        live.update(births.get(tick, ()))
        live.difference_update(removals.get(tick, ()))
        if body_ids != live:
            raise ValueError(f"body IDs disagree with the scene at tick {tick}")
        seen = set()
        for owner, kind, _, linear, angular in frame["BM"]:
            if (meta["mode"] != "rigid" or owner not in live or owner in seen
                    or not 0 <= kind < len(BODY_TYPES) or min(linear, angular) < 0):
                raise ValueError(f"invalid body motion at tick {tick}")
            seen.add(owner)
        linked.difference_update(removed_joints.get(tick, ()))
        if tick in removals:
            for i, joint in enumerate(meta["joints"]):
                if joint["a"] not in live or (joint["b"] >= 0 and joint["b"] not in live):
                    linked.discard(i)
        previous = (0, -1)
        for joint_id, substep, *_ in frame["JB"]:
            if (joint_id not in linked or not tick or not 1 <= substep <= (meta["substeps"] or 4)
                    or (substep, joint_id) <= previous):
                raise ValueError(f"invalid joint break at tick {tick}")
            linked.remove(joint_id)
            previous = (substep, joint_id)
        ramped = [row[0] for row in frame["JM"]]
        if ramped != sorted(set(ramped) & linked):
            raise ValueError(f"invalid ramped motor at tick {tick}")
        if [row[0] for row in frame["J"]] != sorted(linked):
            raise ValueError(f"joint IDs disagree with the scene at tick {tick}")
        if meta["mode"] == "rigid" and body_ids != spin_ids:
            raise ValueError(f"missing or inconsistent rotation data at tick {tick}")
        if [q[0] for q in frame["U"]] != queries.get(tick, []):
            raise ValueError(f"missing or inconsistent queries at tick {tick}")
        if frame.get("snapshot", False) != (tick in edits):
            raise ValueError(f"missing or unexpected geometry snapshot at tick {tick}")
        if tick == 0 or tick in edits:
            if [m[0] for m in frame["M"]] != (sorted(live) if tick else []):
                raise ValueError("inconsistent mass snapshot")
            terrain = [[i, *e] for i, e in enumerate(meta["edges"]) if e
                       and meta["wallBirth"][i] <= tick < meta["wallEnd"][i]]
            if frame["N"] != terrain:
                raise ValueError(f"chain edges disagree with the scene at tick {tick}")
            parts = meta["parts"]
            active = [i for i, p in enumerate(parts) if p[0] in live
                      and meta["partBirth"][i] <= tick < meta["partEnd"][i]]
            expected_parts = active if tick or len(active) > meta["initialCount"] else []
            if [row[0] for row in frame["I"]] != expected_parts:
                raise ValueError("collider IDs disagree with the scene")
            for slot, owner, x, y, angle, w, h, mass in frame["I"]:
                if owner != parts[slot][0] or min(w, h) <= 0 or mass < 0:
                    raise ValueError("invalid collider geometry or owner")
            polygons = {i for i in active if meta["shapes"][i] == "polygon"}
            if [g[0] for g in frame["G"]] != sorted(polygons):
                raise ValueError("polygon IDs disagree with the scene")
            generated = set(meta["generated"])
            expected = [(i, parts[i][0]) for i in active if i in generated]
            if [(i, owner) for i, owner, _ in frame["X"]] != expected:
                raise ValueError("outline collider IDs disagree with the scene")
            sizes = {row[0]: row[-1] for row in frame["G"]}
            if any(mask < 0 or mask.bit_length() > sizes[i] for i, _, mask in frame["X"]):
                raise ValueError("invalid outline seam mask")
            expected_vertices = []
            for body, area, mass, cx, cy, radius, count in frame["G"]:
                if not 3 <= count <= 16 or radius < 0 or mass < 0:
                    raise ValueError("invalid polygon geometry")
                expected_vertices.extend((body, i) for i in range(count))
            if [(v[0], v[1]) for v in frame["V"]] != expected_vertices:
                raise ValueError("incomplete polygon vertices")
        elif any(frame[k] for k in ("G", "V", "I", "N", "M", "X")):
            raise ValueError("unexpected geometry outside an edit frame")
        for a, b, wall, *_ in frame["IM"] + frame["RM"]:
            targets = meta["walls"] if wall else meta["parts"]
            if wall not in (0, 1) or not 0 <= a < len(meta["parts"]) or not 0 <= b < len(targets):
                raise ValueError(f"unknown material pair at tick {tick}")
        for row in frame["H"] + frame["O"]:
            targets = meta["walls"] if row[1] else meta["parts"]
            if not 0 <= row[2] < len(targets):
                raise ValueError(f"unknown query target at tick {tick}")
        hits = Counter(row[0] for tag in ("H", "O", "A") for row in frame[tag])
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
            frame = {"tick": tick, "active": values[0], "B": [], "BM": [], "R": [], "P": [], "J": [],
                     "IM": [], "RM": [], "JB": [], "JM": [],
                     "N": [], "M": [], "I": [], "X": [], "G": [], "V": [], "K": [], "A": [],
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
        if tag in ("U", "H", "O", "A"):
            if not 0 <= values[0] < len(meta["queries"]) or meta["queries"][values[0]][0] != tick:
                raise ValueError(f"query on line {line} does not match scene arguments")
            distance = meta["queries"][values[0]][1] == "distance"
            if (tag == "U" and distance and values[1] != 1) or (tag != "U" and (tag == "A") != distance):
                raise ValueError(f"inconsistent distance query on line {line}")
        if tag in ("IM", "RM"):
            if tag == "IM" and (not meta["report"] or values[-2] <= meta["impactThreshold"] or values[-1] <= 0):
                raise ValueError(f"invalid impact on line {line}")
            if tag == "RM" and values[-2] < 0:
                raise ValueError(f"invalid rolling resistance on line {line}")
        if tag in ("PF", "PW", "PM"):
            if (not meta["profile"] or not tick or tag in frame or min(values) < 0
                    or (tag == "PF" and values[1] != frame["active"])):
                raise ValueError(f"invalid {tag} profile at tick {tick}")
            frame[tag] = values
        elif tag == "HS":
            absolute, value = values
            if "stateHash" in frame or absolute != tick or not 0 <= value < 1 << 64:
                raise ValueError(f"invalid state hash at tick {tick}")
            frame["stateHash"] = f"{value:016x}"
        elif tag in ("D", "Q"):
            frame[tag] = values
        elif tag == "Y":
            frame["sensorLimits"] = values[0]
        elif tag == "Z":
            frame["snapshot"] = True
        elif tag == "L":
            frame["limited"] = True
        else:
            # Preserve integer precision for large impulses and inertia in JS.
            if tag in ("P", "R", "C", "IM", "RM"):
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
