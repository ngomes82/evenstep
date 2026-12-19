"""Exercise persistent state through the compiled scene command."""

import subprocess
import sys
import time

ONE = 65536
FLOOR = (-1000, -1, 1000, 0)


def box(x, y, vx=0, mass=ONE):
    return x, y, vx, 0, 1, 1, mass, ONE


def replay(launcher, ticks, bodies, *events, gravity=-7200, floor=True, final=False):
    mode = "scene-final" if final else "scene"
    args = [gravity, ticks, len(bodies)]
    for b in bodies:
        args.extend(b)
    if floor:
        args.extend(FLOOR)
    for event in events:
        args.extend(("at", *event))
    command = ["bash", launcher, mode, *map(str, args)]
    raw = subprocess.check_output(command)
    if subprocess.check_output(command) != raw:
        raise AssertionError("Persistent replay diverged between processes")
    frames = {}
    for line in raw.decode("ascii").splitlines():
        kind, tick, *values = line.split(",")
        tick = int(tick)
        numbers = tuple(map(int, values))
        if kind == "W":
            frames[tick] = (numbers[0], {}, [])
        elif kind == "B":
            frames[tick][1][numbers[0]] = numbers[1:]
        elif kind == "C":
            frames[tick][2].append(numbers)
        else:
            raise AssertionError(line)
    assert list(frames) == ([ticks] if final else list(range(ticks + 1)))
    return frames


def check(launcher):
    # Every supporting face must carry the full mass above it, even on
    # tick one. Compare every cached impulse as well as every pose.
    tower = [box(0, 2 * i + 1) for i in range(99)] + [box(0, 199, mass=100 * ONE)]
    early = replay(launcher, 31, tower)
    assert early[29][1][99][-2:] == (29, 0)
    assert early[30][0] == 100
    active, bodies, contacts = early[31]
    assert active == 0 and len(bodies) == len(contacts) == 100
    for i in range(100):
        assert bodies[i] == (0, 2 * i + 1, 0, 0, 0, 30, 1)
        assert contacts[i] == (i, max(0, i - 1), int(i == 0), 1, 1, (199 - i) * ONE * 120)
    assert early[1][2] == contacts
    assert replay(launcher, 100031, tower, final=True)[100031] == early[31]

    # Static floors do not connect towers. Only the struck island wakes.
    pair = [box(0, 1), box(0, 3)]
    towers = pair + [box(10, 1), box(10, 3)]
    frames = replay(launcher, 33, towers, (31, "impulse", 1, 60, 0))
    assert frames[31][0] == 2
    assert frames[31][1][0][-2:] == (0, 0)
    assert frames[31][1][1][:4] == (1, 3, 60, 0)
    assert frames[31][1][2][-3:] == frames[31][1][3][-3:] == (2, 30, 1)
    # At x=2 the upper box loses support and falls one raw unit. Its left
    # face still touches the base, so the island persists without a load.
    _, bodies, contacts = frames[32]
    assert bodies[1] == (2, 2, 60, -120, 0, 0, 0), frames[32]
    assert [c for c in contacts if c[:3] == (1, 0, 0)] == [(1, 0, 0, 0, 1, 0)], contacts

    # At x=3 the side faces separate. Sharing the floor cannot reconnect them.
    _, bodies, contacts = frames[33]
    assert bodies[1] == (3, 1, 60, 0, 1, 0, 0), frames[33]
    assert not any(c[:3] == (1, 0, 0) for c in contacts), contacts
    assert bodies[2][-3:] == bodies[3][-3:] == (2, 30, 1)

    # A moving body reaches the sleeping tower at the end of tick 32.
    frames = replay(launcher, 33, pair + [box(-34, 1, 60)])
    assert frames[31][0] == 1 and frames[31][1][1][-1] == 1
    assert frames[32][1][0][2] == 30
    assert all(row[-1] == 0 for row in frames[32][1].values())
    assert frames[33][0] == 3

    # Stable IDs survive removals, and support loss acts on the same tick.
    _, bodies, _ = replay(launcher, 31, pair, (31, "remove", 0))[31]
    assert bodies == {1: (0, 2, 0, -120, 1, 0, 0)}
    _, bodies, _ = replay(launcher, 31, pair, (31, "remove-solid", 0))[31]
    assert [bodies[i][1] for i in (0, 1)] == [0, 2]
    _, bodies, _ = replay(launcher, 31, pair, (31, "gravity", 7200))[31]
    assert [bodies[i][3] for i in (0, 1)] == [120, 120]
    for event in [(31, "wake", 1), (31, "material", 1, 2 * ONE, 0), (31, "move", 1, 5, 3)]:
        assert replay(launcher, 31, pair, event)[31][0] == 2

    # A slow inelastic contact shares speed. A later pass must release
    # the old impulse. A fast approach still gets full restitution.
    frames = replay(launcher, 2, [box(0, 0, 120), box(2, 0)], gravity=0, floor=False)
    assert [frames[1][1][i][2] for i in (0, 1)] == [60, 60]
    assert frames[1][2][0][-1] == ONE * 60 and frames[2][2][0][-1] == 0
    frames = replay(launcher, 1, [box(0, 0, 61440), box(2, 0)], gravity=0, floor=False)
    assert [frames[1][1][i][2] for i in (0, 1)] == [0, 61440]
    print("Persistent contacts, stacking, sleeping and wake propagation match.")


def stress(launcher):
    # Optional because the initial candidate scan still considers all pairs.
    bodies = [box(i * 3, 0) for i in range(10000)]
    for ticks in (31, 100031):
        start = time.perf_counter()
        frame = replay(launcher, ticks, bodies, gravity=0, floor=False, final=True)[ticks]
        assert frame[0] == 0 and len(frame[1]) == len(bodies)
        print(f"{ticks} ticks, 10,000 boxes, two runs in {time.perf_counter() - start:.3f}s")


if __name__ == "__main__":
    check(sys.argv[1])
    if "--stress" in sys.argv[2:]:
        stress(sys.argv[1])
