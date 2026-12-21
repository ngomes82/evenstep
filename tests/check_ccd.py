"""Time-of-impact replays for thin, fast and rotating bodies."""

import sys

from check_rotation import ONE, TURN, box, replay


def tick(launcher, bodies, wall=()):
    result = replay(launcher, 1, bodies, wall=wall)[1]
    assert not result["limited"], result
    return result


def check(launcher):
    speed = 240 * ONE
    # Reach a face on the final time quantum. Both slab directions take
    # one analytical visit, and the impact must be solved before return.
    for vx, vy, wall in ((speed, 0, (5 * ONE, -ONE, 6 * ONE, ONE)),
                         (0, -speed, (-ONE, -6 * ONE, ONE, -5 * ONE))):
        frame = replay(launcher, 1, [box(vx=vx, vy=vy, e=ONE)], wall=wall, stats=True)[1]
        assert frame["stats"]["intervals"] == frame["stats"]["impacts"] == 1, frame
        assert frame["B"][0][:4] == (vx // 60, vy // 60, -vx, -vy), frame
        assert not frame["limited"], frame

    # The first box has already left the X slab when the second enters Y.
    # Their swept AABBs intersect, but no time belongs to both slabs.
    movers = [box(-ONE, 0, vx=speed, w=64, h=64), box(0, 3 * ONE, vy=-speed, w=64, h=64)]
    miss = replay(launcher, 1, movers, stats=True)[1]
    assert miss["stats"]["pairs"] and not miss["stats"]["impacts"] and not miss["limited"], miss
    assert miss["stats"]["intervals"] == 1, miss
    assert miss["B"][0][:2] == (3 * ONE, 0) and miss["B"][1][:2] == (0, -ONE), miss

    # A two-raw-unit half width versus a one-raw-unit wall. The rebound
    # must travel the unused portion of the tick, in either direction.
    d = ONE + 123
    for sign in (1, -1):
        left = d if sign > 0 else -d - 1
        wall = (left, -ONE, left + 1, ONE)
        far = (2 * left, -ONE, 2 * left + 1, ONE)
        bullet = box(vx=sign * speed, w=2, h=100, e=ONE)
        for walls in (wall + far, far + wall):
            frame = tick(launcher, [bullet], walls)
            x, y, vx, vy = frame["B"][0][:4]
            assert (y, vx, vy) == (0, -sign * speed, 0), frame
            assert abs(x - sign * (2 * (d - 2) - 4 * ONE)) <= 1, frame
            assert frame["R"][0][1] == 0

    # Two moving needles would exchange places in a discrete update.
    pair = [box(-2 * ONE, vx=speed, w=5, h=200, e=ONE),
            box(2 * ONE, vx=-speed, w=5, h=200, e=ONE)]
    head_on = tick(launcher, pair)
    for i, sign in enumerate((-1, 1)):
        x, _, vx, _ = head_on["B"][i][:4]
        assert vx == sign * speed and abs(x - sign * (2 * ONE + 10)) <= 1, head_on

    # Recompute candidates after each transfer. The last box starts at rest.
    chain = [box(x, vx=v, w=4, h=32, e=ONE) for x, v in
             [(0, 360 * ONE), (ONE + 123, 0), (2 * ONE + 444, 0)]]
    transfer = tick(launcher, chain)
    assert [transfer["B"][i][2] for i in range(3)] == [0, 0, 360 * ONE], transfer
    assert abs(transfer["B"][2][0] - (6 * ONE + 16)) <= 1, transfer

    # A whole revolution has identical endpoints. The pin lies between
    # sampled orientations and is well inside the swept disk of the rod.
    rod = box(w=2 * ONE, h=32, omega=TURN * 60, e=ONE)
    x, y = ONE, ONE // 3
    pin = (x - 20, y - 20, x + 20, y + 20)
    swing = tick(launcher, [rod], pin)
    assert swing["R"][0][1] < TURN * 60, swing
    assert swing["B"][0][2:4] != (0, 0), swing

    # A live, initially stationary body must receive the rotating hit too.
    peer = box(x, y, w=1024, h=1024, e=ONE)
    impact = tick(launcher, [rod, peer])
    assert impact["B"][1][2:4] != (0, 0), impact
    assert impact["R"][0][1] < TURN * 60, impact

    # Swept bounds can overlap without a collision. Never shorten a free
    # turn just because an obstacle is inside the enclosing square.
    miss = tick(launcher, [rod], (2 * ONE - 100, ONE, 2 * ONE + 100, ONE + 100))
    assert miss["B"][0][:4] == (0, 0, 0, 0) and miss["R"][0][:2] == (0, TURN * 60), miss

    # More than 64 elastic bounces would be needed. Unchecked time must
    # never carry the body outside the corridor.
    corridor = (-513, -ONE, -512, ONE, 512, -ONE, 513, ONE)
    limited = replay(launcher, 1, [box(vx=speed, w=4, h=32, e=ONE)], wall=corridor)[1]
    assert limited["limited"] and abs(limited["B"][0][0]) <= 508, limited
    print("Continuous sweeps, rotating impacts, chained rebounds and safety limits match.")


if __name__ == "__main__":
    check(sys.argv[1])
