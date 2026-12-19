"""Exercise both indices via the downstream CLI. replay() compares physics bytewise."""

import random
import sys

from check_rotation import ONE, TURN, box, replay


def sparse(launcher):
    count = 256
    for sign in (1, -1):
        # Monotone insertion would give an unbalanced tree linear height.
        bodies = [box(sign * i * 4 * ONE, vx=120) for i in range(count)]
        frames = replay(launcher, 3, bodies, stats=True)
        for tick in range(1, 4):
            q = frames[tick]["broad"]
            assert 0 < q["body_height"] <= 2 * count.bit_length(), q
            assert q["body_ratio"] > 1000 and q["wall_height"] == 0, q
            assert q["candidates"] == q["reinserts"] == 0, q
            assert 0 < q["visits"] < count * (count - 1) // 2, q
            assert frames[tick]["stats"]["pairs"] == 0, frames[tick]["stats"]
        scan = replay(launcher, 1, bodies, stats=True, broad_phase="exhaustive")[1]
        assert scan["stats"]["pairs"] == count * (count - 1) // 2, scan["stats"]

    replay(launcher, 0, [box()], broad_phase="missing", invalid=True)


def edits(launcher):
    # Identical touching walls deliberately generate a long unordered list
    # of hits, with overlapping IDs in the dynamic and static namespaces.
    walls = (-2 * ONE, -ONE, 2 * ONE, 0) * 31
    bodies = [box(y=ONE), box(x=5 * ONE, y=ONE), box(x=9 * ONE, y=ONE)]
    events = [(1, "remove-solid", 0), (1, "remove-solid", 15),
              (1, "remove-solid", 30), (1, "remove", 1),
              (2, "move", 2, 0, 3 * ONE), (3, "move", 2, -8 * ONE, 3 * ONE),
              (4, "remove", 0), (5, "remove", 2)]
    frames = replay(launcher, 5, bodies, *events, wall=walls, stats=True)
    for tick in (0, 1, 2, 3):
        expected = [i for i in range(31) if tick == 0 or i not in (0, 15, 30)]
        rows = frames[tick]["P"]
        assert [p[1] for p in rows if p[2]] == [i for i in expected for _ in range(2)], rows
        assert [(p[0], p[1]) for p in rows if not p[2]] == ([(2, 0)] * 2 if tick == 2 else [])
    assert frames[4]["P"] == [] and not frames[5]["B"], frames[5]
    assert frames[5]["broad"]["body_ratio"] == 0, frames[5]
    replay(launcher, 1, bodies, (1, "move", 0, 9 * ONE, ONE), wall=walls, invalid=True)
    replay(launcher, 1, bodies, (1, "move", 2, 0, 0), wall=walls, invalid=True)
    replay(launcher, 0, [box(), box(ONE, 0)], invalid=True)

    # Remove the only wall, then validate a pose inside the vacated slot.
    floor = (-2 * ONE, -ONE, 2 * ONE, 0)
    f = replay(launcher, 1, [box(y=ONE)], (1, "remove-solid", 0),
               (1, "move", 0, 0, 0), wall=floor, stats=True)[1]
    assert f["broad"]["wall_ratio"] == 0 and not f["P"], f


def sleeper(launcher):
    # The striker has a lower ID than the sleeper, so the sleeping owner
    # must still query earlier moving peers. A shared wall joins no islands.
    floor = (-10 * ONE, -ONE, 10 * ONE, 0)
    for reverse in (False, True):
        bodies = [box(-6 * ONE, ONE, e=ONE), box(0, ONE, e=ONE)]
        if reverse:
            bodies.reverse()
        striker = int(reverse)
        frames = replay(launcher, 32, bodies, (32, "impulse", striker, 360 * ONE, 0),
                        wall=floor, stats=True)
        assert all(b[-1] for b in frames[31]["B"].values()), frames[31]
        assert frames[31]["broad"]["queries"] == 0
        assert frames[32]["B"][1 - striker][2] == 360 * ONE, frames[32]
        assert frames[32]["stats"]["impacts"] >= 1 and not frames[32]["limited"], frames[32]


def randomized(launcher):
    for seed in (8301, 8302, 8303):
        rng = random.Random(seed)
        # Each pair shares a lane. Shuffle both insertion orders. Exercise
        # long sweeps, reinsertions, rotations and reused free node slots.
        bodies = []
        walls = []
        for lane in range(24):
            y = (lane - 12) * 16 * ONE
            size = rng.randint(ONE // 8, ONE)
            for side in (-1, 1):
                bodies.append(box(x=side * 3 * ONE, y=y, vx=-side * rng.randint(45, 85) * ONE,
                                  w=size, h=size, mass=rng.choice((ONE, 2 * ONE)), e=ONE))
                x = side * 7 * ONE
                walls.append((x, y - 2 * ONE, x + 1, y + 2 * ONE))
        rng.shuffle(walls)
        rng.shuffle(bodies)
        solids = tuple(v for wall in walls for v in wall)
        frames = replay(launcher, 9, bodies, (5, "remove", 7), (6, "remove-solid", 8),
                        wall=solids, stats=True, friction=(ONE, ONE // 2))
        assert any(f["stats"]["impacts"] for f in frames.values())
        assert any(f["broad"]["reinserts"] for f in frames.values())
        assert all(f["broad"]["body_height"] <= 12 for f in frames.values())
        assert all(f["broad"]["wall_height"] <= 12 for f in frames.values())

    # Long thin boxes and pins. Endpoint-only bounds miss the rotating tips.
    rotors = [box(x=i * 8 * ONE, w=2 * ONE, h=32, omega=60 * TURN, e=ONE) for i in range(8)]
    pins = []
    for b in rotors:
        x = b[0] + ONE
        pins.extend((x - 20, ONE // 3 - 20, x + 20, ONE // 3 + 20))
    f = replay(launcher, 1, rotors, wall=pins, stats=True)[1]
    assert f["stats"]["impacts"] >= len(rotors) and not f["limited"], f


def grid(count, mixed=False):
    rng = random.Random(8304)
    bodies = []
    for i in range(count):
        w = rng.randint(4, ONE) if mixed else ONE // 2
        h = rng.randint(4, ONE) if mixed else ONE // 2
        bodies.append(box(x=(i % 100 - 50) * 4 * ONE, y=(i // 100 - 50) * 4 * ONE,
                          w=w, h=h, vx=60, omega=ONE if mixed else 0))
    return bodies


def stress(launcher):
    for mixed in (False, True):
        bodies = grid(10_000, mixed)
        # Deliberately skip the quadratic reference at this scale.
        f = replay(launcher, 3, bodies, stats=True, broad_phase="tree", final=True)[3]
        q = f["broad"]
        assert len(f["B"]) == len(bodies) and not f["P"] and not f["limited"]
        assert q["body_height"] <= 2 * len(bodies).bit_length() and q["candidates"] == 0, q
        assert all(f["B"][i][0] == b[0] + 3 for i, b in enumerate(bodies))


if __name__ == "__main__":
    sparse(sys.argv[1])
    edits(sys.argv[1])
    sleeper(sys.argv[1])
    randomized(sys.argv[1])
    if "--stress" in sys.argv[2:]:
        stress(sys.argv[1])
    print("Broad-phase ordering, edits, sleeping proxies and swept candidates match.")

