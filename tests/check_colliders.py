"""Rigid colliders. replay() checks determinism and both broad phases."""

import sys

from check_rotation import FLOOR, ONE, QUARTER, TURN, box, replay

DISK = ("shape", 0, "circle")
BAR = ("shape", 0, "capsule")
GATE = (-ONE // 2, -2 * ONE, ONE // 2, 2 * ONE)
TRIGGER = ("wall-filter", 0, 2, 1, 0, 1)


def filters(launcher):
    # The two masks must agree. A matching signed group overrides both.
    bodies = [box(), box(ONE)]
    a = ("filter", 0, 1, 2, 0, 0)
    b = ("filter", 1, 2, 0, 0, 0)
    trace = replay(launcher, 1, bodies, colliders=(a, b), report=True)
    assert not trace[0]["P"] and "E" not in trace[1], trace
    for group, mask, invalid in [(-4, 3, False), (4, 0, True)]:
        rules = [("filter", i, 1, mask, group, 0) for i in range(2)]
        replay(launcher, 0, bodies, colliders=rules, invalid=invalid)
    replay(launcher, 1, bodies, (1, "filter", 1, 2, 1, 0, 0),
           colliders=(a, b), invalid=True)
    # A filtered wall cannot stop a fast body or consume an impact.
    fast = [box(-4 * ONE, vx=480 * ONE)]
    trace = replay(launcher, 1, fast, wall=GATE, stats=True, report=True,
                   colliders=(DISK, ("filter", 0, 1, 0, 0, 0)))
    assert trace[1]["B"][0][0] == 4 * ONE and not trace[1]["stats"]["pairs"], trace
    assert "E" not in trace[1] and not trace[1]["limited"], trace


def sensors(launcher):
    fast = [box(-4 * ONE, vx=480 * ONE)]
    trace = replay(launcher, 1, fast, wall=GATE, stats=True, report=True, colliders=(DISK, TRIGGER))
    end = trace[1]
    assert end["E"] == [(0, 0, 1, 1, 1), (0, 0, 1, 1, 0)], trace
    assert "S" not in end and not end["P"] and not end["stats"]["impacts"], end
    assert end["B"][0][:4] == (4 * ONE, 0, 480 * ONE, 0), end
    capped = replay(launcher, 1, fast, wall=GATE, limits=(64, 1), report=True,
                    colliders=(DISK, TRIGGER))[1]
    assert capped["sensor_limits"] == 1 and not capped["limited"], capped
    assert capped["B"] == end["B"] and "E" not in capped, capped
    # A wall before a sensor discards the rest of the predicted flight.
    stop = (-2 * ONE, -ONE, -2 * ONE + 1, ONE)
    trace = replay(launcher, 1, fast, wall=(*GATE, *stop), report=True, colliders=(DISK, TRIGGER))
    assert not any(event[3] for event in trace[1].get("E", [])), trace
    # A sensor inside a peer does not merge islands. Removal closes it once.
    trace = replay(launcher, 3, [box(), box(ONE)], (2, "remove", 0), report=True,
                   colliders=(DISK, ("filter", 0, 1, 1, 0, 1)))
    assert trace[0]["E"] == [(1, 0, 0, 1, 1)] and trace[1]["S"] == [(1, 0, 0)], trace
    assert "E" not in trace[1] and not trace[1]["P"], trace
    assert [trace[1]["B"][i][4] for i in range(2)] == [0, 1], trace
    assert trace[2]["E"] == [(1, 0, 0, 1, 0)] and "E" not in trace[3], trace
    # A change of pair kind is an end followed by a begin, even at rest.
    trace = replay(launcher, 2, [box(y=ONE)], (1, "wall-filter", 0, 1, 1, 0, 1),
                   (2, "remove-solid", 0), wall=FLOOR, colliders=(DISK,), report=True)
    assert trace[0]["E"] == [(0, 0, 1, 0, 1)], trace
    assert trace[1]["E"] == [(0, 0, 1, 0, 0), (0, 0, 1, 1, 1)], trace
    assert trace[2]["E"] == [(0, 0, 1, 1, 0)], trace


def geometry(launcher):
    replay(launcher, 0, [box(w=2 * ONE)], colliders=(DISK,), invalid=True)
    replay(launcher, 0, [box(h=2 * ONE)], colliders=(BAR,), invalid=True)
    # Overlapping bounds, but the rounded corner leaves clearance.
    offset = 7 * ONE // 4
    frame = replay(launcher, 0, [box(), box(offset, offset)], colliders=(DISK,))[0]
    assert not frame["P"] and frame["R"][0][2] == ONE // 2, frame
    # Centered, equal-mass disk impact transfers velocity without spin.
    trace = replay(launcher, 1, [box(-4 * ONE, vx=360 * ONE, e=ONE), box(e=ONE)],
                   colliders=(DISK, ("shape", 1, "circle")), report=True, stats=True)
    f = trace[1]
    assert not f["limited"] and f["E"] == [(1, 0, 0, 0, 1), (1, 0, 0, 0, 0)], trace
    assert abs(f["B"][0][2]) <= 1 and abs(f["B"][1][2] - 360 * ONE) <= 1, trace
    assert f["R"][0][1] == f["R"][1][1] == 0, trace
    # Two points per flat patch, one event per pair.
    bars = [box(y=ONE, w=2 * ONE), box(y=3 * ONE, w=2 * ONE)]
    f = replay(launcher, 0, bars, wall=FLOOR, colliders=(BAR, ("shape", 1, "capsule")),
               report=True)[0]
    assert len(f["P"]) == 4 and len(f["E"]) == 2, f
    assert {p[3] for p in f["P"]} == {-ONE, ONE}, f
    pi = 3373259426
    expected = (2 * ONE + (5 * pi + 16 * (1 << 30)) * ONE // (2 * (4 * (1 << 30) + pi))) // 3
    assert f["R"][0][2] == expected, f
    # A rotated capsule lands on one cap.
    f = replay(launcher, 0, [box(y=2 * ONE, w=2 * ONE, angle=QUARTER)],
               wall=FLOOR, colliders=(BAR,))[0]
    assert len(f["P"]) == 1 and f["P"][0][3:7] == (0, 0, 0, ONE), f
    # A fast cap crosses a pin between identical endpoint orientations.
    rotor = box(w=2 * ONE, h=ONE // 8, omega=TURN * 60, e=ONE)
    pin = (ONE - 20, ONE // 3 - 20, ONE + 20, ONE // 3 + 20)
    f = replay(launcher, 1, [rotor], wall=pin, stats=True, colliders=(BAR,))[1]
    assert f["stats"]["impacts"] and f["R"][0][1] < TURN * 60, f
    # An off-center disk impact should spin the capsule but not the disk.
    disk = box(-4 * ONE, ONE // 2, vx=300 * ONE, w=ONE // 2, h=ONE // 2, e=ONE)
    bar = box(w=2 * ONE, h=ONE // 2, angle=QUARTER, e=ONE)
    f = replay(launcher, 1, [disk, bar], colliders=(DISK, ("shape", 1, "capsule")))[1]
    assert f["R"][0][1] == 0 and f["R"][1][1] < 0 and f["B"][1][2] > 0, f


def queries(launcher):
    bodies = [box(), box(6 * ONE, w=2 * ONE)]
    ray = (-4 * ONE, 0, 12 * ONE, 0)
    requests = [(0, "ray-all", *ray), (0, "physical", "ray", *ray),
                (0, "mask", 2, "ray", *ray), (0, "point", 31 * ONE // 4, 3 * ONE // 4),
                (0, "circle", 3 * ONE, 0, ONE),
                (0, "cast", -4 * ONE, 0, ONE // 2, ONE // 2, 0, 12 * ONE, 0),
                (0, "ray", 0, 0, 0, 0),
                (0, "ray", -3 * ONE, ONE, 2 * ONE, ONE)]
    rules = (DISK, ("shape", 1, "capsule"), ("filter", 0, 2, 0, 0, 1))
    q = replay(launcher, 0, bodies, colliders=rules, queries=requests)[0]["queries"]
    assert [h[2] for h in q[0]] == [3 << 26, 1 << 29], q
    assert q[1] == q[0][1:] and q[2] == q[0][:1], q
    assert q[3] == [] and q[4] == [(0, 1)], q
    assert q[5][0][2:9] == (5 << 25, -3 * ONE // 2, 0, -ONE, 0, -ONE, 0), q
    assert q[6][0][-1] == 1, q
    assert q[7][0][2] == (3 * (1 << 30) + 2) // 5, q


if __name__ == "__main__":
    filters(sys.argv[1])
    sensors(sys.argv[1])
    geometry(sys.argv[1])
    queries(sys.argv[1])
    print("Collision filters, sensors, contact transitions, disks and capsules match.")
