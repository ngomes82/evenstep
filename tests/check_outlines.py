"""Filled concave geometry. The common replay helper also checks both broad phases."""

import sys

from check_rotation import ONE, QUARTER, box, replay


# 6x4 outer rectangle minus a 4x3 recess. COM (0, -1/2), area 12.
U = [(-3, -2), (3, -2), (3, 2), (2, 2), (2, -1), (-2, -1), (-2, 2), (-3, 2)]


def outline(points, owner=0):
    return ("outline", owner, len(points), *(v * ONE for p in points for v in p))


def properties(launcher):
    def frame(points):
        return replay(launcher, 0, [box(mass=12 * ONE)], colliders=[outline(points)])[0]

    f = frame(U)
    assert frame(U[3:] + U[:3]) == frame(U[::-1]) == f
    assert frame([U[0], U[0], (0, -2), *U[1:], U[0]]) == f
    # Parallel-axis subtraction around the solid's COM gives 110 - 37.
    assert f["R"][0][2] == 73 * ONE, f
    assert sum(g[0] for g in f["G"].values()) == 12 * ONE
    assert sum(p[-1] for p in f["I"].values()) == 12 * ONE
    # A massless authored sensor must leave the exact integral unchanged.
    sensor = ("part", 0, 8 * ONE, 0, 0, ONE, ONE, 0)
    extra = replay(launcher, 0, [box(mass=12 * ONE)], colliders=[
        outline(U), sensor, ("filter", 1, 1, 1, 0, 1)])[0]
    assert extra["R"] == f["R"] and extra["I"][1][1:3] == (8 * ONE, 0)
    assert 1 < len(f["I"]) < len(U) - 2
    assert set(f["I"]) == set(f["X"]) == set(f["G"])
    seams = set()
    for slot, (owner, mask) in f["X"].items():
        area, mass, cx, cy, radius, n = f["G"][slot]
        assert owner == radius == 0 and mass == area
        assert f["I"][slot][1:3] == (cx, cy + ONE // 2)
        assert 3 <= n <= 16 and 0 < mask < 1 << n
        vertices = [(x + cx, y + cy) for x, y, *_ in f["V"][slot]]
        for i, p in enumerate(vertices):
            if mask & (1 << i):
                seams.add((p, vertices[(i + 1) % n]))
    assert len(seams) == 2 * (len(f["I"]) - 1)
    assert all((q, p) in seams for p, q in seams)

    # A convex input should collapse to one ordinary polygon.
    square = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    single = frame(square)
    assert single["X"] == {0: (0, 0)} and single["R"][0][2] == 8 * ONE
    assert single["G"][0][0] == 4 * ONE and "I" not in single
    # A shallow notch is real geometry until explicitly simplified.
    notch = ("outline", 0, 5, -ONE, -ONE, 0, -ONE + 12, ONE, -ONE, ONE, ONE, -ONE, ONE)
    assert len(replay(launcher, 0, [box()], colliders=[notch])[0]["X"]) == 2
    smooth = (*notch[:2], "simplify", 12, *notch[2:])
    assert replay(launcher, 0, [box(mass=12 * ONE)], colliders=[smooth])[0] == single

    # Many reflex vertices, still within the 64-sample budget.
    comb = [(0, 0), (24, 0), (24, 2)]
    for x in range(23, 0, -2):
        comb.extend([(x, 2), (x, 1), (x - 1, 1)])
        if x > 1:
            comb.append((x - 1, 2))
    many = frame(comb)
    assert sum(g[0] for g in many["G"].values()) == 36 * ONE
    assert all(3 <= g[-1] <= 16 for g in many["G"].values())


def queries(launcher):
    requests = [(0, "point", 0, ONE), (0, "circle", 0, ONE, ONE),
                (0, "ray-all", -4 * ONE, -ONE, 4 * ONE, -ONE),
                (0, "ray-all", -4 * ONE, ONE, 4 * ONE, ONE),
                (0, "cast-all", 0, 4 * ONE, ONE // 4, ONE // 4, 0, 0, -3 * ONE),
                (0, "ray", 0, ONE, 0, -2 * ONE)]
    f = replay(launcher, 0, [box()], colliders=[outline(U)], queries=requests)[0]
    q = f["queries"]
    assert not q[0] and not q[1], q
    # Cross the base and both diagonal seams. Only one exterior entry.
    assert len(q[2]) == 1 and q[2][0][5:9] == (-3 * ONE, -ONE, -ONE, 0), q
    # Crossing the open recess should still hit both arms.
    assert [hit[5] for hit in q[3]] == [-3 * ONE, 2 * ONE], q
    assert len(q[4]) == 1 and q[4][0][6:9] == (-ONE // 2, 0, ONE), q
    assert q[5][0][6:9] == (-ONE // 2, 0, ONE), q
    rotated = replay(launcher, 0, [box(angle=QUARTER)], colliders=[outline(U)],
                     queries=[(0, "ray-all", ONE, -4 * ONE, ONE, 4 * ONE)])[0]
    hits = rotated["queries"][0]
    assert len(hits) == 1 and hits[0][5:9] == (ONE, -3 * ONE, 0, -ONE), hits


def motion(launcher):
    specs = [outline(U), ("lock", 0, 7), ("shape", 1, "circle")]
    disk = box(y=4 * ONE, vy=-360 * ONE, w=ONE // 4, h=ONE // 4)
    hit = replay(launcher, 1, [box(), disk], colliders=specs, stats=True)[1]
    assert hit["stats"]["impacts"] >= 1 and not hit["limited"], hit
    assert abs(hit["B"][1][1] + ONE // 4) <= 1 and abs(hit["B"][1][3]) <= 1, hit
    # Glide along the inverted U's uninterrupted outer face.
    disk = box(x=-2 * ONE, y=7 * ONE // 4, vx=4 * ONE, w=ONE // 4, h=ONE // 4)
    inverted = outline([(x, -y) for x, y in U])
    trace = replay(launcher, 60, [box(), disk], colliders=[inverted, *specs[1:]],
                   gravity=-10 * ONE, stats=True)
    for f in trace.values():
        assert not f["limited"] and f["B"][1][2] == 4 * ONE, f
        assert all(p[5] == 0 for p in f["P"]), f


def edits(launcher):
    # Two convex pieces share a diagonal. Disable one, restore it, remove it.
    elbow = [(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)]
    trace = replay(launcher, 3, [box()], (1, "filter", 1, 1, 0, 0, 1),
                   (2, "filter", 1, 1, 4294967295, 0, 0),
                   (3, "remove-collider", 1), colliders=[outline(elbow)])
    assert len(trace[0]["X"]) == 2 and all(mask for _, mask in trace[0]["X"].values())
    assert trace[1]["X"] == {0: (0, 0), 1: (0, 0)}
    assert trace[2]["X"] == trace[0]["X"]
    assert trace[3]["X"] == {0: (0, 0)}
    # Explicit part IDs precede generated slots, then runtime IDs continue.
    manual = ("part", 0, 8 * ONE, 0, 0, ONE, ONE, 0)
    mixed = replay(launcher, 1, [box()], (1, "spawn", "box", *box(12 * ONE)),
                   colliders=[outline(elbow), manual])
    assert list(mixed[0]["X"]) == [0, 2] and mixed[1]["I"][3][0] == 1


def invalid(launcher):
    for points in ([(0, 0), (1, 1)], [(0, 0), (1, 0), (2, 0)],
                   [(0, 0), (2, 2), (0, 2), (2, 0)],
                   [(0, 0), (4, 0), (2, 0), (3, 3), (0, 3)],
                   [(0, 0), (4, 0), (4, 4), (2, 0), (0, 4)],
                   [(0, 0), (1025, 0), (0, 1)], U * 9):
        replay(launcher, 0, [box()], colliders=[outline(points)], invalid=True)
    replay(launcher, 0, [box()], colliders=[outline(U), outline(U)], invalid=True)


if __name__ == "__main__":
    properties(sys.argv[1])
    queries(sys.argv[1])
    motion(sys.argv[1])
    edits(sys.argv[1])
    invalid(sys.argv[1])
    print("Concave outlines, mass properties, seams, casts, sweeps and edits match.")
