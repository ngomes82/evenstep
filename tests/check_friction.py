"""Coulomb contact checks against the public rigid replay, in raw Q16.16."""

import sys

from check_rotation import DIAGONAL, FLOOR, ONE, box, replay
from check_stability import invariants

GRAVITY = -60 * ONE  # A supported unit mass needs one momentum unit per tick.
STATIC = 3 * ONE // 4
DYNAMIC = ONE // 2
SURFACE = (STATIC, DYNAMIC)


def floor_run(launcher, ticks, speed, *events, friction=SURFACE, **kwargs):
    return replay(launcher, ticks, [box(y=ONE, vx=speed)], *events, gravity=GRAVITY,
                  wall=FLOOR, stats=True, friction=friction, **kwargs)


def check_cone(frame):
    assert not frame["limited"], frame
    for a, b, wall, mu_s, mu_d, jt, sliding in frame["T"]:
        loads = [p[-1] for p in frame["P"] if p[:3] == (a, b, wall)]
        assert len(loads) in (1, 2) and min(loads) >= 0, frame
        assert 0 <= mu_d <= mu_s, frame
        assert abs(jt) * ONE <= (mu_d if sliding else mu_s) * sum(loads), frame


def breakaway(launcher):
    for sign in (-1, 1):
        # A lateral input above the dynamic limit can still be held at rest.
        # Both endpoints stay loaded, shifting pressure to counter the torque.
        push = sign * (5 * ONE // 8)
        frames = floor_run(launcher, 4, 0, (1, "impulse", 0, push, 0),
                           (2, "impulse", 0, push, 0), (3, "impulse", 0, sign * STATIC, 0))
        for tick, applied in enumerate((push, push, sign * STATIC, 0), 1):
            f = frames[tick]
            check_cone(f)
            assert f["B"][0][:4] == (0, ONE, 0, 0) and f["R"][0][:2] == (0, 0), f
            assert f["T"] == [(0, 0, 1, STATIC, DYNAMIC, -applied * ONE, 0)], f
            assert sum(p[-1] for p in f["P"]) == ONE ** 2, f
            assert sum(p[3] * p[-1] for p in f["P"]) == applied * ONE ** 2, f

        # Once sliding, the intermediate speed of 5/8 cannot use the larger
        # static budget. The last impulse stops the body without reversing it.
        start = sign * (9 * ONE // 8)
        frames = floor_run(launcher, 4, 0, (1, "impulse", 0, start, 0))
        for tick, speed in enumerate((5 * ONE // 8, ONE // 8, 0, 0), 1):
            f = frames[tick]
            check_cone(f)
            assert f["B"][0][1:4] == (ONE, sign * speed, 0), f
            assert f["R"][0][:2] == (0, 0) and f["T"][0][-1] == int(speed > 0), f
            if speed:
                assert f["T"][0][-2] == -sign * DYNAMIC * ONE, f

        # v²/(2 mu_d g) = 1/15 world units. Each tick truncates displacement.
        frames = floor_run(launcher, 6, sign * 2 * ONE)
        for tick in range(1, 7):
            f = frames[tick]
            check_cone(f)
            assert f["B"][0][2] == sign * max(0, 2 * ONE - tick * DYNAMIC), f
        assert abs(frames[4]["B"][0][0] - sign * (ONE // 15)) <= 4, frames
        assert frames[6]["B"][0][:4] == frames[4]["B"][0][:4], frames


def materials(launcher):
    speed = 2 * ONE
    plain = floor_run(launcher, 2, speed, friction=None)
    assert plain == floor_run(launcher, 2, speed, friction=(0, 0))
    # Frame zero precedes the edit. The moving box still has a sliding
    # contact with the original material and no accumulated impulse.
    for action in ("friction", "solid-friction"):
        edited = floor_run(launcher, 2, speed, (1, action, 0, 0, 0))
        initial = {**plain[0], "T": [(0, 0, 1, *SURFACE, 0, 1)]}
        assert edited[0] == initial, (action, edited[0], initial)
        for tick in (1, 2):
            assert edited[tick] == plain[tick], (action, tick, edited[tick], plain[tick])

    for first, second in (("friction", "solid-friction"), ("solid-friction", "friction")):
        # sqrt(1 * 1) = 1, sqrt(1/4 * 1) = 1/2, in either order.
        run = floor_run(launcher, 2, speed, (1, first, 0, ONE, ONE // 4),
                        (1, second, 0, ONE, ONE), (2, first, 0, 0, 0), friction=None)
        check_cone(run[1])
        assert run[1]["T"] == [(0, 0, 1, ONE, DYNAMIC, -DYNAMIC * ONE, 1)], run
        assert run[2]["T"] == [] and run[2]["B"][0][2] == speed - DYNAMIC, run

    # Static-only material permits breakaway with no sliding drag.
    for initial in (ONE // 8, speed):
        f = floor_run(launcher, 1, initial, friction=(ONE, 0), final=True)[1]
        assert f["B"][0][2] == initial and f["T"][0][-2:] == (0, 1), f
    f = floor_run(launcher, 1, 5 * ONE // 8)[1]
    assert f["B"][0][2] == ONE // 8 and f["T"][0][-1] == 1, f
    f = floor_run(launcher, 1, 0, friction=(2 * ONE, ONE))[1]
    assert f["T"][0][3:5] == (2 * ONE, ONE), f
    for bad in ((-1, 0), (ONE, -1), (ONE // 2, ONE)):
        floor_run(launcher, 1, 0, friction=bad, invalid=True)
        floor_run(launcher, 1, 0, (1, "friction", 0, *bad), invalid=True)
    floor_run(launcher, 1, 0, (1, "solid-friction", 1, ONE, ONE), invalid=True)

    # Removal of support load must release both cached impulses.
    f = floor_run(launcher, 2, speed, (2, "gravity", 0))[2]
    assert f["B"][0][2] == speed - DYNAMIC and f["T"][0][-2:] == (0, 0), f
    wake = floor_run(launcher, 33, 0, (32, "solid-friction", 0, *SURFACE),
                     (33, "solid-friction", 0, ONE, ONE))
    assert wake[32]["active"] == 0 and wake[32]["B"][0][-1] == 1, wake[32]
    assert wake[33]["active"] == 1 and wake[33]["B"][0][-1] == 0, wake[33]


def impacts(launcher):
    # Equal squares meet at the tick boundary. The two lever arms add
    # 3 to the 2 units of inverse linear mass, giving Jt = -7.5/5.
    upper = box(x=-ONE // 8, y=3 * ONE, vx=15 * ONE // 2, vy=-60 * ONE)
    for bodies in ([box(), upper], [upper, box()]):
        frames = replay(launcher, 1, bodies, friction=SURFACE, stats=True)
        f = frames[1]
        check_cone(f)
        assert f["stats"]["impacts"] == 1 and len(f["T"]) == 1, f
        assert abs(f["T"][0][-2]) == 3 * ONE ** 2 // 2, f
        assert sorted(b[2] for b in f["B"].values()) == [3 * ONE // 2, 6 * ONE], f
        assert all(r[1] == -9 * ONE // 4 for r in f["R"].values()), f
        before, after = (invariants(bodies, frames[t]) for t in (0, 1))
        assert before[:3] == after[:3] and after[3] < before[3], frames

    # A diamond lands on one corner. Friction converts translation to
    # rotation until the point, rather than the center, has zero slip.
    diamond = box(y=92682 + ONE, vx=4 * ONE, vy=-60 * ONE, angle=DIAGONAL)
    f = replay(launcher, 1, [diamond], wall=FLOOR, friction=SURFACE, stats=True)[1]
    check_cone(f)
    assert len(f["P"]) == 1 and len(f["T"]) == 1, f
    x, y, vx, vy = f["B"][0][:4]
    omega = f["R"][0][1]
    assert 0 < vx < diamond[2] and omega < 0, f
    assert abs(vx * ONE + (y - f["P"][0][4]) * omega) <= 16 * ONE, f


def split_tick(launcher):
    # A remote projectile reaches its wall halfway through the tick.
    # The slider must receive exactly one tick's worth of braking.
    speed = 2 * ONE
    slider = box(y=ONE, vx=speed)
    projectile = box(x=8 * ONE, y=4 * ONE, vx=120 * ONE, w=ONE // 4, h=ONE // 4)
    wall = 9 * ONE + ONE // 4
    obstacles = (*FLOOR, wall, 2 * ONE, wall + ONE, 6 * ONE)
    f = replay(launcher, 1, [slider, projectile], (1, "friction", 1, 0, 0),
               wall=obstacles, gravity=GRAVITY, stats=True, friction=SURFACE)[1]
    check_cone(f)
    assert f["stats"]["impacts"] >= 1, f
    solo = floor_run(launcher, 1, speed)[1]
    assert abs(f["B"][0][0] - solo["B"][0][0]) <= 2, f
    assert f["B"][0][1:4] == solo["B"][0][1:4] and f["R"][0] == solo["R"][0], f
    assert f["T"] == solo["T"], f


if __name__ == "__main__":
    breakaway(sys.argv[1])
    materials(sys.argv[1])
    impacts(sys.argv[1])
    split_tick(sys.argv[1])
    print("Friction limits, sliding distance, material changes, impacts and CCD splits match.")

