"""Advanced rows, substep budgets and joint retirement on both broad phases."""

import sys

from check_joints import DISK, PIN, RAIL
from check_rotation import ONE, QUARTER, TURN, box, replay


WHEEL = ("joint", "wheel", 0, -1, 0, 0, 0, 0, QUARTER, 0, 3 * ONE, ONE)
GEAR = ("joint", "gear", 0, 1, 0, 0, 0, 0, 2 * ONE)


def suspension(launcher):
    # Return to a signed rest coordinate while the axle turns independently.
    run = replay(launcher, 100, [box(y=ONE)], (50, "length", 0, -ONE),
                 (50, "tune", 0, 2 * ONE, ONE), colliders=[
                     DISK, WHEEL, ("limits", 0, -ONE, ONE), ("motor", 0, 4 * ONE, 20 * ONE)])
    assert abs(run[49]["J"][0][6]) < ONE // 100
    assert abs(run[100]["J"][0][6] + ONE) < ONE // 100
    assert abs(run[100]["R"][0][1] - 4 * ONE) < 8
    assert all(abs(f["B"][0][0]) < 8 for f in run.values())
    # Travel stops constrain the slider while the servo targets axle angle.
    run = replay(launcher, 75, [box()], colliders=[DISK, WHEEL, ("limits", 0, 0, 0),
                                                  ("servo", 0, ONE, 60 * ONE, 3 * ONE, ONE)])
    assert abs(run[75]["R"][0][0] - ONE) < ONE // 100 and run[75]["J"][0][6] == 0
    # A disabled spring leaves the two travel stops and side guide active.
    run = replay(launcher, 2, [box(vx=12 * ONE, vy=180 * ONE)], (1, "tune", 0, 0, 0),
                 (2, "impulse", 0, 0, -180 * ONE),
                 colliders=[WHEEL, ("limits", 0, -ONE, ONE)])
    assert abs(run[1]["B"][0][1] - ONE) <= 4 and abs(run[2]["B"][0][1] + ONE) <= 4
    assert run[2]["B"][0][0] == 0
    # The guide rotates with B. Motor torque must reach both free rotors.
    f = replay(launcher, 1, [box(), box(y=4 * ONE, angle=QUARTER)],
               colliders=[DISK, ("shape", 1, "circle"),
                          ("joint", "wheel", 0, 1, 0, 0, -4 * ONE, 0, 0, 0, 0, 0),
                          ("drive", 0, 30 * ONE)])[1]
    assert f["J"][0][5] > ONE * 99 // 100
    assert f["R"][0][1] > 0 > f["R"][1][1]


def gears(launcher):
    pair = [box(vx=-ONE, omega=10 * ONE), box(5 * ONE, vx=ONE)]
    # Equal inertias project (10, 0) onto wA + 2*wB = 0, giving (8, -4).
    run = replay(launcher, 100, pair, (70, "ratio", 0, -ONE), colliders=[GEAR])
    first = run[1]
    assert abs(first["R"][0][1] - 8 * ONE) < 64 and abs(first["R"][1][1] + 4 * ONE) < 64
    assert first["B"][0][2] == -ONE and first["B"][1][2] == ONE
    assert first["J"][0][8:10] == (0, 0)
    assert all(abs(f["J"][0][6]) < 64 for f in run.values())
    assert abs(run[100]["R"][0][1] - run[100]["R"][1][1]) < 64
    assert run[100]["R"][1][1] > 0
    # A prescribed input spins the output across multiple angle wraps.
    run = replay(launcher, 90, [box(omega=2 * TURN), box(5 * ONE)],
                 colliders=[("type", 0, "kinematic"), GEAR])
    assert abs(run[90]["R"][1][1] + TURN) < 64
    assert abs(run[90]["J"][0][6]) < 64


def failures(launcher):
    pin_b = ("joint", "revolute", 1, -1, 0, 0, 4 * ONE, 0)
    # An impulse of one produces a load of 240 on the first quarter-tick.
    run = replay(launcher, 3, [box(), box(4 * ONE)], (1, "impulse", 0, ONE, 0),
                 (1, "break", 1, 0, 5 * ONE), substeps=4,
                 colliders=[PIN, pin_b, ("break", 0, 100 * ONE, 0), ("drive", 1, -10 * ONE)])
    a, b = run[1]["JB"]
    assert a == (0, 1, -240 * ONE, 0, 0), a
    assert b[:4] == (1, 1, 0, 0) and abs(b[4] + 10 * ONE) <= 1, b
    assert "J" not in run[1] and "JB" not in run[2] and "JB" not in run[3]
    # A load equal to the threshold survives. Explicit removal is silent.
    run = replay(launcher, 2, [box()], (1, "impulse", 0, ONE, 0), (2, "remove-joint", 0),
                 substeps=1, colliders=[PIN, ("break", 0, 60 * ONE, 0)])
    assert 0 in run[1]["J"] and all("JB" not in f for f in run.values())
    # Breaking the last exclusion makes the touching pair visible again.
    link = ("joint", "distance", 0, 1, 0, 0, 0, 0, 2 * ONE)
    run = replay(launcher, 1, [box(), box(2 * ONE)], (1, "impulse", 0, ONE, 0),
                 colliders=[link, ("break", 0, ONE, 0)], report=True)
    assert not run[0]["P"] and run[1]["P"] and run[1]["JB"][0][:2] == (0, 1)


def controls(launcher):
    # Fractional ramp increments survive uneven subdivisions and a reversal.
    for n in (1, 3, 8):
        run = replay(launcher, 5, [box(omega=ONE)], (3, "ramp", 0, -4 * ONE, 80 * ONE, 30 * ONE),
                     (4, "stop", 0), (5, "brake", 0, 80 * ONE), substeps=n,
                     colliders=[DISK, PIN, ("ramp", 0, 4 * ONE, 80 * ONE, 30 * ONE)])
        for tick, speed in enumerate((3 * ONE // 2, 2 * ONE, 3 * ONE // 2), 1):
            assert run[tick]["JM"] == [(0, speed)]
            assert abs(run[tick]["R"][0][1] - speed) < 8
        assert "JM" not in run[4] and run[4]["R"][0][1] == run[3]["R"][0][1]
        assert abs(run[5]["R"][0][1]) < 8
    # A CCD split in an unrelated island must not advance the ramp twice.
    f = replay(launcher, 1, [box(), box(8 * ONE, vx=600 * ONE, e=ONE)],
               wall=(12 * ONE, -ONE, 13 * ONE, ONE), stats=True, substeps=1,
               colliders=[DISK, PIN, ("ramp", 0, 4 * ONE, 80 * ONE, 30 * ONE)])[1]
    assert f["stats"]["impacts"] > 0 and f["JM"] == [(0, ONE // 2)]
    run = replay(launcher, 30, [box()], (16, "limited-servo", 0, -10 * ONE, 100 * ONE, 4 * ONE, ONE, ONE),
                 colliders=[RAIL, ("limited-servo", 0, 10 * ONE, 100 * ONE, 4 * ONE, ONE, ONE)])
    assert all(abs(f["B"][0][2]) <= ONE + 2 for f in run.values())
    assert run[15]["B"][0][2] > 0 > run[30]["B"][0][2]


def invalid(launcher):
    for specs in ([GEAR[:-1] + (0,)], [("joint", "gear", 0, -1, 0, 0, 0, 0, ONE)],
                  [GEAR, ("motor", 0, ONE, ONE)], [WHEEL[:-1] + (-1,)],
                  [PIN, ("break", 0, 0, -1)], [PIN, ("ramp", 0, ONE, ONE, 0)],
                  [RAIL, ("limited-servo", 0, ONE, ONE, ONE, ONE, -1)]):
        replay(launcher, 0, [box(), box(5 * ONE)], colliders=specs, invalid=True)
    replay(launcher, 1, [box(), box(5 * ONE)], (1, "ratio", 0, 0), colliders=[GEAR], invalid=True)


if __name__ == "__main__":
    for check in (suspension, gears, failures, controls, invalid):
        check(sys.argv[1])
    print("Wheel suspension, gear ratios, break loads and motor controls match.")
