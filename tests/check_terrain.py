"""Directed terrain, seam ownership, queries and CCD on both broad phases."""

import sys

from check_rotation import ONE, box, replay

FLAT = ("chain", "open", 3, -8 * ONE, 0, 0, 0, 8 * ONE, 0)
DISK = ("shape", 0, "circle")


def seams(launcher):
    # No friction or gravity. Crossing a join must not change horizontal speed
    # or introduce a torque, even when a box face straddles both segments.
    for shape in ("box", "circle", "capsule"):
        w = ONE if shape != "capsule" else 2 * ONE
        b = box(x=-4 * ONE, y=ONE, vx=12 * ONE, w=w)
        trace = replay(launcher, 40, [b], colliders=[FLAT, ("shape", 0, shape)], stats=True)
        for f in trace.values():
            assert f["B"][0][1:4] == (ONE, 12 * ONE, 0), f
            assert f["R"][0][:2] == (0, 0) and not f["limited"], f
            assert all(p[5:7] == (0, ONE) for p in f["P"]), f
        assert trace[0]["P"][0][1] == 0 and trace[40]["P"][0][1] == 1
    # A disk centered over the peak has one shared vertex contact.
    peak = ("chain", "open", 3, -3 * ONE, -3 * ONE, 0, 0, 3 * ONE, -3 * ONE)
    f = replay(launcher, 0, [box(y=ONE)], colliders=[peak, DISK])[0]
    assert len(f["P"]) == 1 and f["P"][0][5:7] == (0, ONE), f


def directed(launcher):
    # A slow crossing from behind spans several solver ticks.
    up = box(x=-2 * ONE, y=-2 * ONE, vy=30 * ONE)
    trace = replay(launcher, 8, [up], colliders=[FLAT, DISK], stats=True, report=True)
    for tick, f in trace.items():
        assert f["B"][0][1] == -2 * ONE + tick * ONE // 2, f
        assert not f["P"] and not f.get("E") and not f["limited"], f
    # Front-side descent crosses the whole zero-thickness edge in one tick.
    down = box(x=-2 * ONE, y=4 * ONE, vy=-480 * ONE, e=ONE)
    f = replay(launcher, 1, [down], colliders=[FLAT, DISK], stats=True, report=True)[1]
    assert f["B"][0][3] > 0 and f["stats"]["impacts"] == 1 and not f["limited"], f
    assert f["E"] == [(0, 0, 1, 0, 1), (0, 0, 1, 0, 0)], f
    f = replay(launcher, 1, [down], colliders=[FLAT, DISK, ("wall-filter", 0, 1, 1, 0, 1)],
               report=True)[1]
    assert f["B"][0][3] < 0 and f["E"] == [(0, 0, 1, 1, 1), (0, 0, 1, 1, 0)], f


def queries(launcher):
    ramp = ("chain", "open", 2, -4 * ONE, -2 * ONE, 4 * ONE, 2 * ONE)
    queries = [(0, "walls", "ray", 0, 4 * ONE, 0, -4 * ONE),
               (0, "walls", "ray", 0, -4 * ONE, 0, 4 * ONE),
               (0, "walls", "point", 2 * ONE, ONE),
               (0, "walls", "point", 2 * ONE, 0),
               (0, "walls", "cast", 0, 4 * ONE, ONE, ONE, 0, 0, -4 * ONE)]
    f = replay(launcher, 0, [], colliders=[ramp], queries=queries)[0]
    hit = f["queries"][0][0]
    assert hit[:3] == (1, 0, 1 << 29) and hit[7] < 0 and hit[8] > 0, hit
    assert f["queries"][1] == [] and f["queries"][2] == [(1, 0)] and f["queries"][3] == []
    assert abs(f["queries"][4][0][2] - 5 * (1 << 26)) <= 2, f
    loop = ("chain", "loop", 4, -ONE, -ONE, ONE, -ONE, ONE, ONE, -ONE, ONE)
    f = replay(launcher, 0, [], colliders=[loop], queries=[(0, "ray", 0, 0, -2 * ONE, 0)])[0]
    assert len(f["N"]) == 4 and f["queries"][0][0][:3] == (1, 3, 1 << 29)
    for invalid in (("chain", "open", 1, 0, 0), ("chain", "open", 2, 0, 0, 0, 0),
                    ("chain", "loop", 2, 0, 0, ONE, 0),
                    ("chain", "open", 3, 0, 0, ONE, 0, 0, 0)):
        replay(launcher, 0, [box(y=3 * ONE)], colliders=[invalid], invalid=True)


if __name__ == "__main__":
    seams(sys.argv[1])
    directed(sys.argv[1])
    queries(sys.argv[1])
    print("Directed chains, ghost normals, terrain sweeps and queries match.")
