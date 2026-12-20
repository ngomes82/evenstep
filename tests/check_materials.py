"""Advanced rigid contacts. The shared harness also checks broad-phase parity."""

import sys

from check_rotation import FLOOR, ONE, box, replay


def impacts(launcher):
    # A box hits both endpoints at once and leaves before tick end.
    body = box(y=3 * ONE, vy=-240 * ONE)
    spec = [("wall-rule", 0, 0, "surface", ONE, 0, 0)]
    for steps in (1, 4):
        trace = replay(launcher, 2, [body], wall=FLOOR, colliders=spec,
                       report=True, stats=True, substeps=steps)
        frame = trace[1]
        assert not frame["limited"] and frame["B"][0][3] == 240 * ONE, frame
        hit, = frame["IM"]
        assert hit[:3] == (0, 0, 1) and hit[5:8] == (0, ONE, 240 * ONE), hit
        assert abs(hit[4]) <= 1 and hit[8] == 480 * ONE ** 2, hit
        assert not trace[2].get("IM") and not frame["P"], trace
    muted = replay(launcher, 1, [body], wall=FLOOR, colliders=spec, report=True,
                   impact_threshold=240 * ONE)[1]
    assert not muted.get("IM") and muted["B"][0][3] == 240 * ONE
    # Initial touch with real incoming speed counts. Gravity and warm starts do not.
    trace = replay(launcher, 4, [box(y=ONE, vy=-3 * ONE)], wall=FLOOR, report=True,
                   gravity=-60 * ONE, impact_threshold=0)
    assert trace[1]["IM"][0][-2] == 3 * ONE
    assert all(not trace[i].get("IM") for i in (0, 2, 3, 4)), trace


def rules(launcher):
    bodies = [box(-4 * ONE, vx=480 * ONE), box()]
    setup = [("type", 1, "static"), ("rule", 0, 1, "ignore")]
    trace = replay(launcher, 2, bodies, (2, "rule", 1, 0, "default"),
                   (2, "velocity", 0, -480 * ONE, 0, 0), report=True, colliders=setup)
    assert trace[1]["B"][0][0] == 4 * ONE and not trace[1].get("IM"), trace
    assert trace[1]["E"] == [(1, 0, 0, 0, 1), (1, 0, 0, 0, 0)], trace
    assert trace[2]["IM"][0][:3] == (1, 0, 0) and trace[2]["B"][0][2] == 0, trace
    # Never enable a solid constraint across a deep overlap.
    replay(launcher, 1, [box(), box()], (1, "rule", 0, 1, "default"),
           colliders=setup, invalid=True)
    sensor = replay(launcher, 1, bodies, colliders=[("filter", 1, 1, 1, 0, 1),
                    ("rule", 1, 0, "surface", ONE, ONE, ONE)], report=True)[1]
    assert sensor["E"][0][3] == 1 and not sensor.get("IM") and not sensor["P"]


def platforms(launcher):
    # Cross the whole deck in one tick, then return at the same speed.
    rider = box(y=-4 * ONE, vy=480 * ONE)
    deck = box(w=4 * ONE, h=ONE // 4)
    for base in (0, 1):
        other = 1 - base
        bodies = [deck, rider] if base == 0 else [rider, deck]
        trace = replay(launcher, 2, bodies, (2, "velocity", other, 0, -480 * ONE, 0),
                       colliders=[("type", base, "static"), ("contact-material", base, 0, 0, 1)],
                       report=True, stats=True)
        assert trace[1]["B"][other][1] == 4 * ONE and not trace[1].get("IM"), trace
        assert trace[1]["stats"]["impacts"] == 0 and not trace[1]["limited"]
        assert abs(trace[2]["B"][other][1] - 5 * ONE // 4) <= 1, trace
        assert trace[2]["B"][other][3] == 0 and len(trace[2]["IM"]) == 1, trace
    # Slow passage takes many refreshes, including after the center crosses.
    trace = replay(launcher, 10, [box(y=-3 * ONE, vy=30 * ONE)], wall=FLOOR,
                   colliders=[("wall-material", 0, 0, 0, 1)], report=True, substeps=4)
    assert trace[10]["B"][0][1] == 2 * ONE, trace
    assert all(not f["limited"] and not f.get("IM") for f in trace.values()), trace
    # The apex is above a thin shelf even though both free-flight endpoints
    # are below it. Only the descending half of the trajectory should stop.
    frame = replay(launcher, 1, [box(y=-ONE // 2, vy=240 * ONE, h=ONE // 8)],
                   gravity=-28800 * ONE, wall=(-5 * ONE, -ONE // 8, 5 * ONE, 0),
                   colliders=[("wall-material", 0, 0, 0, 1)], report=True, stats=True)[1]
    assert abs(frame["B"][0][1] - ONE // 8) <= 1 and not frame["limited"], frame
    assert len(frame["IM"]) == 1 and frame["IM"][0][6] == ONE, frame


def belts(launcher):
    speed = ONE // 4
    for base in (0, 1):
        rider = 1 - base
        bodies = [box(y=ONE), box(y=ONE)]
        bodies[base] = box(y=-ONE, w=5 * ONE)
        specs = [("type", base, "static"), ("lock", rider, 4)]
        trace = replay(launcher, 42, bodies, (41, "contact-material", base, speed, 0, 0),
                       (42, "contact-material", base, -speed, 0, 0), gravity=-60 * ONE,
                       colliders=specs, friction=(ONE, ONE), stats=True)
        assert trace[40]["B"][rider][-1] == 1
        for tick, expected in ((41, speed), (42, -speed)):
            frame = trace[tick]
            assert abs(frame["B"][rider][2] - expected) <= 1 and frame["B"][base][0] == 0, frame
            assert frame["RM"][0][3:] == (expected, 0, 0)
    # Zero mixed friction gives no traction. A pair override supplies it.
    trace = replay(launcher, 2, [box(y=ONE)], (2, "wall-rule", 0, 0, "surface", 0, ONE, ONE),
                   wall=FLOOR, gravity=-60 * ONE, colliders=[("lock", 0, 4),
                   ("wall-material", 0, speed, 0, 0)])
    assert trace[1]["B"][0][2] == 0 and trace[2]["B"][0][2] == speed, trace


def rolling(launcher):
    # Radius one, mass one, inertia 1/2. Normal momentum is one per tick.
    # A resistance length of 1/8 removes 1/4 rad/s each tick without slip friction.
    for sign in (-1, 1):
        disk = box(y=ONE, omega=sign * ONE)
        trace = replay(launcher, 6, [disk], wall=FLOOR, gravity=-60 * ONE,
                       colliders=[("shape", 0, "circle"), ("wall-material", 0, 0, ONE // 8, 0)],
                       stats=True)
        for t in range(1, 7):
            f = trace[t]
            assert abs(f["R"][0][1] - sign * max(0, ONE - t * ONE // 4)) <= 1, f
            assert abs(f["RM"][0][-1]) <= sum(p[-1] for p in f["P"]) * (ONE // 8), f
        free = replay(launcher, 1, [box(y=3 * ONE, omega=sign * ONE)], wall=FLOOR,
                      colliders=[("shape", 0, "circle"), ("wall-material", 0, 0, ONE, 0)])[1]
        assert free["R"][0][1] == sign * ONE


if __name__ == "__main__":
    for check in (impacts, rules, platforms, belts, rolling):
        check(sys.argv[1])
    for spec in (("wall-material", 0, 0, -1, 0), ("contact-material", 0, 0, 0, 2),
                 ("wall-rule", 0, 0, "surface", 0, 1, 2), ("rule", 0, 0, "ignore")):
        replay(sys.argv[1], 1, [box(y=ONE)], colliders=[spec], wall=FLOOR, invalid=True)
    print("Impact events, pair rules, one-way decks, conveyors and rolling resistance match.")
