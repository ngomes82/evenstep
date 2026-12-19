"""Independent analytic and seeded checks for accelerated CCD and island limits."""

from fractions import Fraction
import random
import sys

from check_rotation import DIAGONAL, ONE, box, replay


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
    accelerated(sys.argv[1])
    isolation(sys.argv[1])
    turning_contact(sys.argv[1])
    conservation(sys.argv[1])
    seeded(sys.argv[1])
    print("Accelerated CCD, island isolation, conservation and seeded replays match.")
