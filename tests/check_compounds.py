"""Compound replay invariants. The helper compares two runs and both broad phases."""

import sys

from check_polygons import polygon, rectangle
from check_rotation import FLOOR, ONE, QUARTER, box, replay


def part(owner=0, x=4 * ONE, y=0, angle=0, w=ONE, h=ONE, mass=ONE):
    return ("part", owner, x, y, angle, w, h, mass)


def mass_properties(launcher):
    specs = [part()]
    trace = replay(launcher, 1, [box()], (1, "impulse", 0, 2 * ONE, 0), colliders=specs)
    f = trace[0]
    assert f["I"] == {0: (0, -2 * ONE, 0, 0, ONE, ONE, ONE),
                      1: (0, 2 * ONE, 0, 0, ONE, ONE, ONE)}
    assert f["R"][0][2] == 28 * ONE // 3  # 2 * (2/3 + 2^2)
    assert trace[1]["B"][0][2] == ONE and "I" not in trace[1]
    f = replay(launcher, 1, [box()], (1, "material", 0, ONE, 0),
               colliders=specs, final=True)[1]
    assert f["R"][0][2] == 14 * ONE // 3 and f["I"][1][-1] == ONE
    # Polygon density replaces the part mass before the weighted center is computed.
    specs = [part(), polygon(1, rectangle()), ("density", 1, 3 * ONE // 4)]
    f = replay(launcher, 0, [box()], colliders=specs)[0]
    assert f["I"][0][1] == -3 * ONE and f["I"][1][1] == ONE
    assert f["G"][1][1] == f["I"][1][-1] == 3 * ONE
    # The siblings overlap exactly, even a positive group cannot join them.
    specs = [part(x=0), ("filter", 0, 1, 0, 7, 0), ("filter", 1, 1, 0, 7, 0)]
    f = replay(launcher, 1, [box()], colliders=specs, report=True, queries=[(1, "point", 0, 0)])[1]
    assert not f["P"] and "E" not in f and f["queries"][0] == [(0, 0), (0, 1)]


def contacts(launcher):
    specs = [part(), ("surface", 1, 0, ONE // 4, ONE // 4)]
    trace = replay(launcher, 2, [box(y=ONE)], (1, "surface", 1, 0, ONE, ONE),
                   (2, "filter", 1, 1, 0, 0, 0), colliders=specs, wall=FLOOR,
                   stats=True, friction=(ONE, ONE), report=True)
    assert {p[:3] for p in trace[0]["P"]} == {(0, 0, 1), (1, 0, 1)}
    assert [row[3] for row in trace[0]["T"]] == [ONE, ONE // 2]
    assert [row[3] for row in trace[1]["T"]] == [ONE, ONE]
    assert trace[2]["E"] == [(1, 0, 1, 0, 0)]
    assert {p[:3] for p in trace[2]["P"]} == {(0, 0, 1)}
    # Two independent manifolds between the same two owners. Removing the
    # first body retires both proxies without renumbering its peer's slots.
    bodies = [box(), box(y=2 * ONE)]
    trace = replay(launcher, 1, bodies, (1, "remove", 0), report=True,
                   colliders=[part(), part(1)], queries=[(1, "circle", 0, 0, 6 * ONE)])
    assert {p[:3] for p in trace[0]["P"]} == {(1, 0, 0), (3, 2, 0)}
    assert trace[1]["queries"][0] == [(0, 1), (0, 3)]
    assert trace[1]["E"] == [(1, 0, 0, 0, 0), (3, 2, 0, 0, 0)]
    # A joint excludes every collider pair, even overlapping extra shapes.
    specs = [part(mass=0), ("joint", "weld", 0, 1, 4 * ONE, 0, 0, 0)]
    f = replay(launcher, 0, [box(), box(4 * ONE)], colliders=specs)[0]
    assert not f["P"] and len(f["J"]) == 1


def transforms(launcher):
    # The body rotates the offset onto +Y. The capsule's own quarter turn
    # then puts its spine along X. The body's inertia stays that of the box.
    specs = [part(angle=QUARTER, h=ONE // 4, mass=0), ("shape", 2, "capsule")]
    bodies = [box(angle=QUARTER), box(4 * ONE, 4 * ONE)]
    queries = [(0, "point", ONE // 2, 4 * ONE), (0, "point", 0, 4 * ONE + ONE // 2),
               (0, "skip-body", 0, "point", 0, 4 * ONE), (0, "distance", 0, 1),
               (0, "ray-all", 0, -2 * ONE, 0, 6 * ONE)]
    f = replay(launcher, 0, bodies, colliders=specs, queries=queries)[0]
    hits = f["queries"]
    assert f["R"][0][2] == 2 * ONE // 3 and hits[0] == [(0, 2)]
    assert not hits[1] and not hits[2] and abs(hits[3][0][0] - 2 * ONE) <= 1
    assert [row[:2] for row in hits[4]] == [(0, 0), (0, 2)]
    # A sensor can overlap a peer, but enabling physical response inside it is invalid.
    bodies = [box(), box(4 * ONE)]
    specs = [part(mass=0), ("shape", 2, "circle"), ("filter", 2, 1, 1, 0, 1)]
    f = replay(launcher, 0, bodies, colliders=specs, report=True,
               queries=[(0, "physical", "point", 4 * ONE, 0)])[0]
    assert f["S"] == [(2, 1, 0)] and not f["P"] and f["queries"][0] == [(0, 1)]
    replay(launcher, 1, bodies, (1, "filter", 2, 1, 1, 0, 0), colliders=specs, invalid=True)


def sweep(launcher):
    # Endpoints are on opposite sides of the post. Only the orbit of the
    # offset disk reaches it. The primary never intersects the post.
    post = (-ONE // 8, 3 * ONE - ONE // 4, ONE // 8, 3 * ONE + ONE // 4)
    bodies = [box(omega=120 * QUARTER)]
    specs = [part(x=3 * ONE, w=ONE // 4, h=ONE // 4, mass=0), ("shape", 1, "circle")]
    sensor = specs + [("filter", 1, 1, 1, 0, 1)]
    f = replay(launcher, 1, bodies, wall=post, colliders=sensor, report=True, stats=True)[1]
    assert f["E"] == [(1, 0, 1, 1, 1), (1, 0, 1, 1, 0)] and not f["P"]
    assert f["R"][0][1] == 120 * QUARTER and f["stats"]["impacts"] == 0
    f = replay(launcher, 1, bodies, wall=post, colliders=specs, report=True, stats=True)[1]
    assert f["stats"]["impacts"] >= 1 and (1, 0, 1, 0, 1) in f["E"]
    assert f["R"][0][1] < 120 * QUARTER and f["B"][0][2] > 0
    # Only the bumper is elastic. Rebound changes the parent velocity.
    specs = [part(x=2 * ONE, mass=0), ("surface", 1, ONE, 0, 0)]
    wall = (4 * ONE, -2 * ONE, 4 * ONE + 1, 2 * ONE)
    f = replay(launcher, 1, [box(vx=180 * ONE)], wall=wall, colliders=specs, stats=True)[1]
    assert f["B"][0][2] < 0 and not f["limited"]


def invalid(launcher):
    for spec in (part(1), part(mass=-1), part(mass=2147483647), part(w=0),
                 ("surface", 0, ONE + 1, 0, 0), ("surface", 0, 0, 0, 1)):
        replay(launcher, 0, [box()], colliders=[spec], invalid=True)
    replay(launcher, 0, [box(y=2 * ONE)], wall=FLOOR, colliders=[part(y=-2 * ONE, mass=0)], invalid=True)
    replay(launcher, 1, [box(y=2 * ONE)], (1, "spin", 0, -QUARTER, 0),
           wall=FLOOR, colliders=[part(x=2 * ONE, mass=0)], invalid=True)


if __name__ == "__main__":
    for check in (mass_properties, contacts, transforms, sweep, invalid):
        check(sys.argv[1])
    print("Compound mass, contacts, filtering, queries and swept attachments match.")
