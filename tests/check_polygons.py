"""Independent geometry fixtures. The replay helper checks repeatability and both indexes."""

from math import pi, sqrt
import sys

from check_rotation import FLOOR, ONE, QUARTER, box, replay


def polygon(index, points, radius=0):
    return ("shape", index, "polygon", radius, len(points), *(v for p in points for v in p))


def rectangle(x=ONE, y=ONE):
    return [(-x, -y), (x, -y), (x, y), (-x, y)]


def geometry(launcher):
    triangle = [(0, 0), (3 * ONE, 0), (0, 3 * ONE)]
    samples = [triangle[1], (ONE, ONE), (0, ONE), triangle[0], triangle[2], triangle[1]]
    args = [box(mass=2 * ONE)]
    a = replay(launcher, 0, args, colliders=[polygon(0, samples)])[0]
    b = replay(launcher, 0, args, colliders=[polygon(0, triangle[::-1])])[0]
    assert a == b
    assert a["G"][0] == (9 * ONE // 2, 2 * ONE, ONE, ONE, 0, 3)
    assert [v[:2] for v in a["V"][0]] == [(-ONE, -ONE), (2 * ONE, -ONE), (-ONE, 2 * ONE)]
    assert a["R"][0][2] == 2 * ONE  # I/m = (a^2+b^2)/18
    # Large translations of the input cloud must not lose small local features.
    shifted = [(x + 2100000000, y - 2100000000) for x, y in triangle]
    c = replay(launcher, 0, args, colliders=[polygon(0, shifted)])[0]
    assert c["V"] == a["V"] and c["R"] == a["R"]
    assert c["G"][0][2:4] == (2100000000 + ONE, ONE - 2100000000)

    # Core square, four rectangular strips and four quarter disks.
    r = 0.5
    area = 4 + 8 * r + pi * r**2
    polar = (8 / 3 + 8 * r * (1 / 3 + (1 + r / 2)**2 + r**2 / 12)
             + pi * r**2 * (2 + r**2 / 2) + 16 * r**3 / 3)
    spec = [polygon(0, rectangle(), ONE // 2), ("density", 0, 2 * ONE)]
    trace = replay(launcher, 1, args, (1, "material", 0, ONE, 0), colliders=spec)
    area_raw, mass, cx, cy, radius, count = trace[0]["G"][0]
    assert abs(area_raw - area * ONE) <= 1 and abs(mass - 2 * area * ONE) <= 1
    assert (cx, cy, radius, count) == (0, 0, ONE // 2, 4)
    assert abs(trace[0]["R"][0][2] - 2 * polar * ONE) <= 2
    assert abs(trace[1]["R"][0][2] - polar / area * ONE) <= 2

    invalid = [polygon(0, [(0, 0), (1, 1), (2, 2)]), polygon(0, rectangle(), -1),
               polygon(0, rectangle(1 << 28)), polygon(0, [(i * 100, i * i) for i in range(17)]),
               ("density", 0, ONE)]
    for shape in invalid:
        replay(launcher, 0, args, colliders=[shape], invalid=True)
    for density in (0, -1, 2147483647):
        replay(launcher, 0, args, colliders=[spec[0], ("density", 0, density)], invalid=True)


def queries(launcher):
    # The corner at (1,1) has a radius of 0.5. Its AABB contains (1.4,1.4)
    # but the solid doesn't. A unit disk centered at (4,5) is 3.5 units away.
    spec = [polygon(0, rectangle(), ONE // 2), ("shape", 1, "circle")]
    requests = [(0, "point", 91750, 91750), (0, "point", 81920, 81920),
                (0, "distance", 0, 1), (0, "distance", 1, 0),
                (0, "ray", -3 * ONE, 0, 3 * ONE, 0),
                (0, "cast", -4 * ONE, 0, ONE // 2, ONE // 2, 0, 4 * ONE, 0),
                (0, "circle", 2 * ONE, 0, ONE // 2),
                (0, "ray", 0, 0, 4 * ONE, 0)]
    f = replay(launcher, 0, [box(), box(4 * ONE, 5 * ONE)], colliders=spec, queries=requests)[0]
    hits = f["queries"]
    assert hits[0] == [] and hits[1] == hits[6] == [(0, 0)], hits
    d, ax, ay, bx, by, nx, ny = hits[2][0]
    assert d == 7 * ONE // 2
    for actual, expected in zip((ax, ay, bx, by, nx, ny), (1.3, 1.4, 3.4, 4.2, -.6, -.8)):
        assert abs(actual - expected * ONE) <= 1, hits
    assert hits[3] == [(d, bx, by, ax, ay, -nx, -ny)]
    for i in (4, 5):
        assert hits[i][0][:3] == (0, 0, 1 << 28), hits
        assert hits[i][0][5:9] == (-3 * ONE // 2, 0, -ONE, 0), hits
    assert hits[7][0][-1] == 1
    f = replay(launcher, 0, [box()], colliders=[polygon(0, rectangle())],
               queries=[(0, "circle", 91750, 91750, ONE // 2),
                        (0, "circle", 81920, 81920, ONE // 2)])[0]
    assert f["queries"] == {0: [], 1: [(0, 0)]}

    pair = [box(w=2 * ONE), box(6 * ONE, w=2 * ONE)]
    caps = [("shape", i, "capsule") for i in range(2)]
    f = replay(launcher, 0, pair, colliders=caps, queries=[requests[2]])[0]
    assert f["queries"][0] == [(2 * ONE, 2 * ONE, 0, 4 * ONE, 0, -ONE, 0)]

    # The nearest point lies in the interior of the hypotenuse.
    triangle = [(-ONE, -ONE), (2 * ONE, -ONE), (-ONE, 2 * ONE)]
    f = replay(launcher, 0, [box(), box(2 * ONE, 2 * ONE, w=ONE // 4, h=ONE // 4)],
               colliders=[polygon(0, triangle), ("shape", 1, "circle")], queries=[requests[2]])[0]
    d, x, y, *_ = f["queries"][0][0]
    assert abs(d - (3 / sqrt(2) - .25) * ONE) <= 1 and x == y == ONE // 2


def contacts(launcher):
    square = polygon(0, rectangle())
    run = replay(launcher, 40, [box(y=ONE)], gravity=-10 * ONE, wall=FLOOR, colliders=[square])
    for f in run.values():
        assert len(f["P"]) == 2 and not f["limited"]
        assert f["K"] == run[0]["K"] and f["K"][0][3] != f["K"][0][4]
        assert f["B"][0][:4] == (0, ONE, 0, 0)
    assert run[40]["B"][0][-1]
    # Rotating a non-square polygon changes its support, including after a pose edit.
    spec = [polygon(0, rectangle(2 * ONE, ONE))]
    trace = replay(launcher, 1, [box()], (1, "spin", 0, QUARTER, 0), colliders=spec,
                   queries=[(t, "point", 0, 3 * ONE // 2) for t in (0, 1)])
    assert trace[0]["queries"][0] == [] and trace[1]["queries"][1] == [(0, 0)]
    # A parallel capsule offers two support vertices on a polygon face.
    f = replay(launcher, 0, [box(), box(y=2 * ONE, w=2 * ONE)], colliders=[
        square, ("shape", 1, "capsule")])[0]
    assert len(f["P"]) == 2
    pair = [box(), box(2 * ONE)]
    f = replay(launcher, 0, pair, colliders=[square, polygon(1, rectangle())])[0]
    assert len(f["P"]) == 2
    replay(launcher, 0, [box(), box(ONE)], colliders=[square], invalid=True)


def continuous(launcher):
    spec = [polygon(0, rectangle(ONE // 4, ONE // 2), ONE // 8)]
    moving = [box(-4 * ONE, vx=480 * ONE, e=ONE)]
    wall = (0, -ONE, 1, ONE)
    frame = replay(launcher, 1, moving, wall=wall, colliders=spec, stats=True)[1]
    assert frame["stats"]["impacts"] >= 1 and not frame["limited"], frame
    assert frame["B"][0][0] < -4 * ONE and frame["B"][0][2] < 0
    sensor = spec + [("wall-filter", 0, 1, 1, 0, 1)]
    frame = replay(launcher, 1, moving, wall=wall, colliders=sensor, report=True)[1]
    assert frame["E"] == [(0, 0, 1, 1, 1), (0, 0, 1, 1, 0)]
    assert frame["B"][0][0] == 4 * ONE and not frame["P"]
    # Rotating bar sweeps through a thin sensor that both endpoint poses miss.
    blade = [polygon(0, rectangle(3 * ONE, ONE // 32)), sensor[1]]
    frame = replay(launcher, 1, [box(omega=60 * QUARTER)], colliders=blade, report=True,
                   wall=(ONE, ONE, ONE + 256, ONE + 256))[1]
    assert [e[-1] for e in frame["E"]] == [1, 0] and not frame.get("sensor_limits")


if __name__ == "__main__":
    geometry(sys.argv[1])
    queries(sys.argv[1])
    contacts(sys.argv[1])
    continuous(sys.argv[1])
    print("Convex hulls, rounded mass properties, SAT, GJK and swept polygon contacts match.")
