"""Constrained rigid scenes. replay compares two runs and both broad phases."""

import sys

from check_rotation import ONE, TURN, box, replay

PIN = ("joint", "revolute", 0, -1, 0, 0, 0, 0)
RAIL = ("joint", "prismatic", 0, -1, 0, 0, 0, 0, 0)
DISK = ("shape", 0, "circle")


def locks(launcher):
    body = box(ONE, 0, vx=ONE, omega=ONE)
    run = replay(launcher, 3, [body], (1, "kick", 0, ONE, ONE, ONE, ONE * 2),
                 (2, "lock", 0, 7), (3, "lock", 0, 0), (3, "torque", 0, ONE),
                 (3, "impulse", 0, ONE, 0), colliders=[("lock", 0, 5)], substeps=4)
    assert run[0]["B"][0][2] == run[0]["R"][0][1] == 0
    assert run[1]["B"][0][0] == ONE and run[1]["B"][0][1] > 0
    assert run[1]["R"][0][:2] == (0, 0)
    assert run[2]["B"][0][:2] == run[1]["B"][0][:2]
    assert run[2]["B"][0][2:4] == (0, 0)
    assert run[3]["B"][0][0] > ONE and run[3]["R"][0][1] > 0
    # A locked body's missing inverse mass must be reflected in the impact.
    f = replay(launcher, 1, [box(-4 * ONE, vx=300 * ONE, e=ONE), box(e=ONE)],
               colliders=[("lock", 1, 7)], substeps=4)[1]
    assert f["B"][0][2] == -300 * ONE and f["B"][1][:4] == (0, 0, 0, 0), f


def drives(launcher):
    # I = 1/2, torque 60 for 1/60 s should add 2 rad/s, once.
    controls = [DISK, PIN, ("drive", 0, 60 * ONE)]
    for n in (1, 3, 4, 8):
        f = replay(launcher, 1, [box()], colliders=controls, substeps=n)[1]
        assert abs(f["R"][0][1] - 2 * ONE) <= n, f
        assert abs(f["J"][0][11] - 60 * ONE) <= 1, f
        extra = replay(launcher, 1, [box(), box(8 * ONE, vx=600 * ONE, e=ONE)],
                       wall=(12 * ONE, -ONE, 13 * ONE, ONE), colliders=controls,
                       stats=True, substeps=n)[1]
        assert extra["stats"]["impacts"] > 0, extra
        assert extra["R"][0][1] == f["R"][0][1] and extra["J"][0][11] == f["J"][0][11]
    # Angular displacement is continuous even as the public pose wraps.
    f = replay(launcher, 60, [box(omega=2 * TURN)], colliders=[DISK, PIN])[60]
    assert abs(f["J"][0][6] - 2 * TURN) <= 60, f
    run = replay(launcher, 90, [box()], (45, "motor", 0, -4 * ONE, 20 * ONE),
                 colliders=[PIN, ("limits", 0, -ONE, ONE), ("motor", 0, 4 * ONE, 20 * ONE)])
    assert abs(run[44]["J"][0][6] - ONE) < ONE // 100
    assert abs(run[90]["J"][0][6] + ONE) < ONE // 100
    assert all(abs(f["J"][0][11]) <= 20 * ONE for f in run.values())


def linear(launcher):
    run = replay(launcher, 120, [box()], (60, "servo", 0, -ONE, 80 * ONE, 2 * ONE, ONE),
                 gravity=-10 * ONE, colliders=[RAIL, ("limits", 0, -2 * ONE, 2 * ONE),
                                               ("servo", 0, ONE, 80 * ONE, 2 * ONE, ONE)])
    assert abs(run[59]["B"][0][0] - ONE) < ONE // 100
    assert abs(run[120]["B"][0][0] + ONE) < ONE // 100
    assert all(f["B"][0][1] == 0 and f["R"][0][0] == 0 for f in run.values())
    for kind in ("distance", "rope", "spring"):
        spec = ("joint", kind, 0, -1, 0, 0, 0, 0, 2 * ONE)
        if kind == "spring":
            spec += (2 * ONE, ONE)
        if kind == "rope":
            run = replay(launcher, 2, [box(ONE)], (2, "impulse", 0, 120 * ONE, 0), colliders=[spec])
            assert run[1]["B"][0][0] == ONE and abs(run[2]["B"][0][0] - 2 * ONE) <= 2
        else:
            end = replay(launcher, 90, [box(3 * ONE)], colliders=[spec])[90]
            assert abs(end["J"][0][6] - 2 * ONE) < ONE // 100, end


def topology(launcher):
    link = ("joint", "weld", 1, 0, -2 * ONE, 0, 2 * ONE, 0)
    run = replay(launcher, 36, [box(), box(4 * ONE)], (35, "impulse", 0, ONE, 0),
                 (36, "remove-joint", 0), colliders=[link])
    assert all(body[-1] for body in run[34]["B"].values())
    assert all(body[2] > 0 and not body[-1] for body in run[35]["B"].values())
    assert run[35]["B"][1][4] == 0 and run[36]["B"][1][4] == 1 and "J" not in run[36]
    run = replay(launcher, 1, [box(), box(4 * ONE)], (1, "remove", 1), colliders=[link])
    assert "J" not in run[1]
    pair = [box(), box(2 * ONE)]
    closed = replay(launcher, 0, pair, colliders=[link])[0]
    opened = replay(launcher, 0, pair, colliders=[link, ("collide", 0, 1)])[0]
    assert not closed["P"] and opened["P"]
    for bad in [[("lock", 0, 8)], [PIN, ("limits", 0, ONE, 0)], [PIN, ("motor", 0, ONE, -1)],
                [("joint", "distance", 0, 0, 0, 0, 0, 0, ONE)], [link, ("drive", 0, ONE)]]:
        replay(launcher, 0, [box(), box(4 * ONE)], colliders=bad, invalid=True)
    for count in (0, 33):
        replay(launcher, 0, [box()], substeps=count, invalid=True)


if __name__ == "__main__":
    locks(sys.argv[1])
    drives(sys.argv[1])
    linear(sys.argv[1])
    topology(sys.argv[1])
    print("Joints, drives, axis locks, substeps and island edits match.")
