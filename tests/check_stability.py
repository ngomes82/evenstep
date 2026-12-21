"""Independent analytic and seeded checks for accelerated CCD and island limits."""

from fractions import Fraction
import random
import sys

from check_rotation import DIAGONAL, FLOOR, ONE, box, replay


def tower(launcher):
    # The benchmark used to spend 691 impacts and exhaust an island's
    # budget on this initially motionless stack. Check every public tick.
    boxes = [box(y=(2 * i + 1) * ONE) for i in range(8)]
    floor = (-4 * ONE, -ONE, 4 * ONE, 0)
    gravity = -642908
    trace = replay(launcher, 240, boxes, gravity=gravity, wall=floor, stats=True,
                   report=True, impact_threshold=0)
    for tick in range(1, 241):
        f = trace[tick]
        assert not f["limited"] and not any(f["stats"].values()), (tick, f)
        assert not f.get("IM") and not f.get("E"), (tick, f)
        assert f["active"] == (8 if tick <= 30 else 0), (tick, f)
        assert len(f["P"]) == 16, (tick, f)
        for i, body in enumerate(boxes):
            assert f["B"][i][:4] == body[:4] and f["R"][i][:2] == (0, 0), (tick, f)
            assert f["B"][i][-1] == int(tick >= 30), (tick, f)
            weight = (8 - i) * ONE * (abs(gravity) // 60)
            assert [p[-1] for p in f["P"] if p[0] == i] == [weight // 2] * 2, (tick, f)

    # Reverse the graph, use a single iteration and minimum CCD budgets,
    # then wake the sleeping component by taking away its foundation.
    trace = replay(launcher, 33, boxes[::-1], (32, "remove-solid", 0), gravity=gravity,
                   wall=floor, iterations=1, stats=True, limits=(1, 1))
    assert trace[31]["active"] == 0 and trace[32]["active"] == 8, trace[32]
    for i, body in enumerate(boxes[::-1]):
        assert trace[32]["B"][i][:4] == (0, body[1] - 89, 0, -10715), trace[32]
    assert not any(f["limited"] for f in trace.values()), trace[32]

    # A frictionless stack can translate as a unit without losing height
    # or being put to sleep. Its floor contact still has tangential travel.
    sliding = [box(y=b[1], vx=60 * 128) for b in boxes]
    f = replay(launcher, 36, sliding, gravity=gravity, wall=floor, stats=True, iterations=1)[36]
    assert not f["limited"] and not f["stats"]["impacts"] and f["active"] == 8, f
    for i, body in enumerate(sliding):
        assert f["B"][i][:4] == (36 * 128, body[1], body[2], 0), f

    # A stack in free flight must still hit the floor. It lands halfway
    # through the tick, transfers the impulse and needs no repeat impact.
    falling = [box(y=b[1] + ONE, vy=-120 * ONE) for b in boxes]
    f = replay(launcher, 1, falling, wall=floor, stats=True, report=True, iterations=1)[1]
    assert not f["limited"] and f["stats"]["impacts"] == 1, f
    assert len(f["IM"]) == 1 and f["IM"][0][-2:] == (120 * ONE, 8 * 120 * ONE**2), f
    assert all(f["B"][i][:4] == b[:4] for i, b in enumerate(boxes)), f


def support_loads(launcher):
    # Two unequal branches load opposite ends of a wider base. The
    # elastic material must not turn gravity into a restitution kick.
    for sign in (1, -1):
        bodies = [box(x=ONE, y=sign * 3 * ONE, w=ONE // 2, mass=2 * ONE, e=ONE),
                  box(x=-ONE, y=sign * 3 * ONE, w=ONE // 2, e=ONE),
                  box(y=sign * ONE, w=2 * ONE, mass=3 * ONE, e=ONE)]
        wall = FLOOR if sign == 1 else (-5 * ONE, 0, 5 * ONE, ONE)
        trace = replay(launcher, 36, bodies, gravity=-sign * 60 * ONE, wall=wall,
                       stats=True, report=True, iterations=1)
        f = trace[1]
        base = [p for p in f["P"] if p[2]]
        assert len(base) == 2 and sum(p[-1] for p in base) == 6 * ONE**2, f
        assert sum(p[3] * p[-1] for p in base) == ONE**3, f
        assert trace[36]["active"] == 0, trace[36]
        assert all(not frame.get("IM") and not frame["limited"] for frame in trace.values())

    # A contact entirely to the left of the COM cannot balance this box.
    f = replay(launcher, 1, [box(x=ONE // 2, y=ONE)], gravity=-3600,
               wall=(-4 * ONE, -ONE, 0, 0), stats=True)[1]
    assert f["B"][0][3] < 0 and f["R"][0][1] < 0, f

    # A distant projectile splits a frictionless support load in two.
    # Allow one raw speed quantum of rounding per half.
    shot = box(8 * ONE, 4 * ONE, vx=120 * ONE, w=ONE // 4, h=ONE // 4)
    wall = 9 * ONE + ONE // 4
    f = replay(launcher, 1, [box(y=ONE), shot], gravity=-60 * ONE, stats=True,
               wall=(*FLOOR, wall, 2 * ONE, wall + ONE, 6 * ONE))[1]
    assert f["stats"]["impacts"] == 1 and not f["limited"], f
    assert f["B"][0][:4] == (0, ONE, 0, 0), f
    assert abs(sum(p[-1] for p in f["P"] if p[0] == 0) - ONE**2) <= 2 * ONE, f


def accelerated(launcher):
    # y(u) = 2u - 2u² over the tick. Both endpoints are zero, but a thin
    # ceiling at 3/8 is struck at u=1/4. The last 3/4 is a fall from rest.
    g = -14400 * ONE
    shot = box(vy=120 * ONE, w=64, h=8)
    top = 3 * ONE // 8 + 8
    ceiling = (-ONE, top, ONE, top + 1)
    frame = replay(launcher, 1, [shot], gravity=g, wall=ceiling, stats=True)[1]
    assert not frame["limited"] and frame["stats"]["impacts"] == 1, frame
    _, y, _, vy = frame["B"][0][:4]
    assert abs(y + 3 * ONE // 4) <= 4 and abs(vy + 180 * ONE) <= 4, frame

    # A separating contact at t=0 must not cancel a launch just because
    # velocity has changed sign by t=1.
    launch = box(y=8, vy=120 * ONE, w=64, h=8)
    floor = (-ONE, -1, ONE, 0)
    frame = replay(launcher, 1, [launch], gravity=-10800 * ONE, wall=floor, stats=True)[1]
    assert frame["B"][0][:4] == (0, 8 + ONE // 2, 0, -60 * ONE), frame
    assert not frame["limited"] and frame["stats"]["impacts"] == 0, frame

    # Even extreme common gravity cannot change relative clearance. A
    # single interval is sufficient when both centers trace the same arc.
    together = [box(vy=120 * ONE, w=8, h=8), box(y=17, vy=120 * ONE, w=8, h=8)]
    frame = replay(launcher, 1, together, gravity=g, limits=(64, 1), stats=True)[1]
    assert not frame["limited"] and frame["stats"]["intervals"] == 0, frame
    assert frame["B"][1][1] - frame["B"][0][1] == 17

    # I=17/16. With alpha=-7200 rad/s², angle(u)=u-u² reaches
    # 1/4 radian then returns. Net angular displacement alone misses the pin.
    rod = box(w=ONE, h=ONE // 4, mass=3 * ONE, omega=60 * ONE)
    torque = (1, "torque", 0, -7650 * ONE)
    x, y = 3 * ONE // 4, 3 * ONE // 8
    pin = (x, y, x + 32, y + 32)
    free = replay(launcher, 1, [rod], torque)[1]
    assert free["R"][0][:2] == (0, -60 * ONE)
    hit = replay(launcher, 1, [rod], torque, wall=pin, stats=True)[1]
    assert not hit["limited"] and hit["stats"]["impacts"] > 0, hit
    assert hit["B"][0][3] < 0 and hit["R"][0][1] < -60 * ONE, hit


def isolation(launcher):
    fast = box(vx=240 * ONE, w=4, h=32, e=ONE)
    neighbor = box(y=64, vx=240 * ONE, w=4, h=32, e=ONE)
    traveler = box(y=6 * ONE, vx=42751, vy=-33125, angle=731, omega=65123)
    corridor = (-513, -ONE, -512, ONE, 512, -ONE, 513, ONE)
    # Both touching members strike simultaneously. One island consumes
    # one event per impact time, with two swept pairs each time.
    frame = replay(launcher, 1, [fast, neighbor, traveler], wall=corridor,
                   limits=(3, 512), stats=True)[1]
    s = frame["stats"]
    assert frame["frozen"] == [0, 1] and s["events_exhausted"] == 1, frame
    assert s["impacts"] == 6 and s["intervals"] > 0, frame
    assert s["searches_exhausted"] == s["precision_stops"] == 0

    # An unrelated free trajectory must be bit-identical even with gravity,
    # torque and a succession of non-integral impact times in the same tick.
    force = 1234567
    solo = replay(launcher, 1, [traveler], (1, "torque", 0, force), gravity=-642908)[1]
    mixed = replay(launcher, 1, [fast, traveler], (1, "torque", 1, force),
                   gravity=-642908, wall=corridor, limits=(9, 512), stats=True)[1]
    assert mixed["frozen"] == [0] and mixed["stats"]["events_exhausted"] == 1, mixed
    assert mixed["B"][1][:4] == solo["B"][0][:4] and mixed["R"][1] == solo["R"][0], mixed

    # A one-interval search must stop at the certified prefix. Removing
    # the wall on the following tick restores motion and resets counters.
    frames = replay(launcher, 2, [fast, traveler], (2, "remove-solid", 0),
                    wall=corridor[4:], limits=(64, 1), stats=True)
    assert frames[1]["stats"]["searches_exhausted"] == 1 and frames[1]["frozen"] == [0], frames[1]
    assert frames[1]["B"][0][0] == 0 and frames[1]["B"][1][0] == traveler[2] // 60
    assert frames[2]["B"][0][0] == 4 * ONE and not frames[2]["limited"], frames[2]
    assert frames[2]["stats"]["searches_exhausted"] == 0
    for limits in ((0, 512), (64, 0)):
        replay(launcher, 1, [fast], limits=limits, invalid=True)


def invariants(bodies, frame):
    # Use exact physical units and unrounded inertia. Angular momentum
    # about the origin combines the orbital and intrinsic terms.
    px = py = angular = energy = Fraction(0)
    for i, body in enumerate(bodies):
        x, y, vx, vy = (Fraction(z, ONE) for z in frame["B"][i][:4])
        w, h, mass = (Fraction(z, ONE) for z in body[4:7])
        omega = Fraction(frame["R"][i][1], ONE)
        inertia = mass * (w * w + h * h) / 3
        px += mass * vx
        py += mass * vy
        angular += mass * (x * vy - y * vx) + inertia * omega
        energy += (mass * (vx * vx + vy * vy) + inertia * omega * omega) / 2
    return px, py, angular, energy


def conservation(launcher):
    for e in (0, ONE):
        bodies = [box(vx=15 * ONE, e=e),
                  box(ONE + 92682 + ONE // 8, ONE // 2, angle=DIAGONAL, e=e)]
        trace = replay(launcher, 1, bodies, stats=True)
        assert trace[1]["stats"]["impacts"] >= 1 and not trace[1]["limited"], trace
        assert trace[1]["R"][0][1] > 0
        before = invariants(bodies, trace[0])
        after = invariants(bodies, trace[1])
        # Bounds include raw-unit rounding of speed, angle and contact arms.
        for i, tolerance in enumerate((8, 8, 96)):
            assert abs(after[i] - before[i]) * ONE <= tolerance, (before, after, trace)
        if e == ONE:
            assert abs(after[3] - before[3]) * ONE <= 1024, (before, after, trace)
        else:
            assert 0 < after[3] < before[3], (before, after, trace)


def turning_contact(launcher):
    # The corner remains on a rotating face after an inelastic impact.
    # The original failure froze the pair just after x=8192, while the
    # center of mass should keep traveling for the entire tick.
    for sign in (-1, 1):
        bodies = [box(vx=15 * ONE),
                  box(ONE + 92682 + ONE // 8, sign * ONE // 2, angle=DIAGONAL)]
        frame = replay(launcher, 1, bodies, stats=True)[1]
        assert not frame["limited"] and frame["stats"]["searches_exhausted"] == 0, frame
        assert frame["stats"]["impacts"] >= 1 and sign * frame["R"][0][1] > 0, frame
        traveled = sum(frame["B"][i][0] - b[0] for i, b in enumerate(bodies))
        assert abs(traveled - ONE // 4) <= 2, frame


def seeded(launcher):
    # Equal-mass elastic pairs in independent lanes have an analytic
    # answer for every seed. replay() also compares fresh processes bytewise.
    for seed in (814, 815, 816):
        rng = random.Random(seed)
        bodies = []
        expected = []
        for lane in range(12):
            y = lane * 4 * ONE
            w, h = rng.randint(1, 512), rng.randint(32, ONE // 2)
            left, right = rng.randint(ONE, 4 * ONE), rng.randint(ONE, 4 * ONE)
            gap = rng.randint(ONE // 4, left + right - ONE // 4)
            bodies.extend([box(0, y, 60 * left, w=w, h=h, e=ONE),
                           box(gap + 2 * w, y, -60 * right, w=w, h=h, e=ONE)])
            expected.extend([(gap - right, -60 * right), (2 * w + left, 60 * left)])
        frame = replay(launcher, 1, bodies, stats=True)[1]
        assert not frame["limited"] and frame["stats"]["impacts"] == 12, (seed, frame)
        for i, (x, vx) in enumerate(expected):
            state = frame["B"][i]
            assert abs(state[0] - x) <= 1 and state[2] == vx, (seed, i, state, x, vx)
            assert state[3] == 0 and frame["R"][i][1] == 0, (seed, i, state)

    # Mixed orientations, angular speeds and mass ratios with an initial
    # gap. Use a separate stream so changing the lane count preserves it.
    rng = random.Random(817)
    bodies = []
    for i in range(8):
        for sign in (-1, 1):
            bodies.append(box(sign * 2 * ONE, 12 * i * ONE, -sign * 45 * ONE,
                              w=rng.randint(ONE // 2, ONE), h=rng.randint(ONE // 3, ONE),
                              mass=rng.randint(ONE, 3 * ONE), e=ONE,
                              angle=rng.randrange(411775), omega=rng.randint(-3 * ONE, 3 * ONE)))
    frames = replay(launcher, 5, bodies, stats=True)
    assert any(f["stats"]["impacts"] for f in frames.values())
    assert all(not f["limited"] for f in frames.values()), frames


if __name__ == "__main__":
    tower(sys.argv[1])
    support_loads(sys.argv[1])
    accelerated(sys.argv[1])
    isolation(sys.argv[1])
    turning_contact(sys.argv[1])
    conservation(sys.argv[1])
    seeded(sys.argv[1])
    print("Stack equilibrium, wake-up, accelerated CCD, isolation and conservation match.")
