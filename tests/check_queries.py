"""Closed segment and overlap queries. replay() also checks both broad phases."""

from fractions import Fraction
import random
import sys

from check_rotation import DIAGONAL, ONE, QUARTER, box, replay

FULL = 1 << 30


def observe(launcher, bodies, *queries, wall=()):
    requests = [(0, *q) for q in queries]
    return replay(launcher, 0, bodies, wall=wall, queries=requests)[0]["queries"]


def segments(launcher):
    wall = (6 * ONE, -ONE, 7 * ONE, ONE)
    route = (0, 0, 8 * ONE, 0)
    sweep = (0, 0, ONE // 2, ONE // 2, 0, 8 * ONE, 0)
    q = observe(launcher, [box(3 * ONE)],
                ("ray", *route), ("ray-all", *route), ("walls", "ray", *route),
                ("skip-body", 0, "skip-wall", 0, "ray", *route),
                ("cast", *sweep), ("cast-all", *sweep),
                ("ray", 8 * ONE, 0, 0, 0),
                ("ray", 0, ONE + 1, 8 * ONE, ONE + 1),
                ("ray", 0, ONE, 2 * ONE, ONE),
                ("ray", 3 * ONE, 0, 3 * ONE, 0),
                ("ray", 2 * ONE, 0, 0, 0),
                ("cast", 3 * ONE, 0, ONE, ONE, 0, 3 * ONE, 0),
                ("cast", 0, 0, ONE // 4, ONE // 2, QUARTER, 8 * ONE, 0),
                wall=wall)
    body = (0, 0, FULL // 4, 2 * ONE, 0, 2 * ONE, 0, -ONE, 0, 0)
    solid = (1, 0, 3 * FULL // 4, 6 * ONE, 0, 6 * ONE, 0, -ONE, 0, 0)
    assert q[0] == [body] and q[1] == [body, solid] and q[2] == [solid] and q[3] == [], q
    first = (0, 0, 3 * FULL // 16, 3 * ONE // 2, 0, 2 * ONE, 0, -ONE, 0, 0)
    second = (1, 0, 11 * FULL // 16, 11 * ONE // 2, 0, 6 * ONE, 0, -ONE, 0, 0)
    assert q[4] == [first] and q[5] == [first, second] and q[12] == [first], q
    assert q[6] == [(1, 0, FULL // 8, 7 * ONE, 0, 7 * ONE, 0, ONE, 0, 0)], q
    assert q[7] == [] and q[8] == [(0, 0, FULL, 2 * ONE, ONE, 2 * ONE, ONE, -ONE, 0, 0)], q
    assert q[9] == q[11] == [(0, 0, 0, 3 * ONE, 0, 3 * ONE, 0, 0, 0, 1)], q
    assert q[10] == [(0, 0, 0, 2 * ONE, 0, 2 * ONE, 0, -ONE, 0, 0)], q


def regions(launcher):
    q = observe(launcher, [box()],
                ("circle", 4 * ONE, 5 * ONE, 5 * ONE),
                ("circle", 4 * ONE, 5 * ONE, 5 * ONE - 1),
                ("aabb", ONE, ONE, ONE, ONE),
                ("circle", -ONE, 0, 0), ("point", ONE + 1, 0),
                ("box", 2 * ONE, 0, ONE, ONE, 0),
                ("box", 2 * ONE + 1, 0, ONE, ONE, 0),
                ("cast", -3 * ONE, 0, ONE, ONE, DIAGONAL, 3 * ONE, 0))
    for i in (0, 2, 3, 5):
        assert q[i] == [(0, 0)], q
    for i in (1, 4, 6):
        assert q[i] == [], q
    h, = q[7]
    assert abs(h[3] + ONE + 92682) <= 1 and h[5:] == (-ONE, 0, -ONE, 0, 0), h

    # The corner of a diamond's enclosing AABB is outside the actual shape.
    k = 7 * ONE // 8
    q = observe(launcher, [box(angle=DIAGONAL)], ("point", k, k), ("point", 0, ONE),
                ("aabb", k, k, ONE, ONE), ("circle", k, k, ONE // 8),
                ("box", k, k, ONE // 8, ONE // 8, DIAGONAL),
                ("ray", -2 * ONE, ONE // 2, 2 * ONE, ONE // 2))
    assert q[1] == [(0, 0)] and all(not q[i] for i in (0, 2, 3, 4)), q
    h, = q[5]
    assert abs(h[3] - (ONE // 2 - 92682)) <= 1 and h[7:9] == (-46341, 46341), h


def ordering(launcher):
    # Equal hits use wall then ID order even when a body shares the edge.
    route = (0, 0, 4 * ONE, 0)
    wall = (2 * ONE, -ONE, 3 * ONE, 0)
    q = observe(launcher, [box(3 * ONE, ONE)], ("ray-all", *route), ("ray", *route),
                ("point", 2 * ONE, 0), ("bodies", "ray", *route), wall=wall * 3)
    expected = [(1, 0), (1, 1), (1, 2), (0, 0)]
    assert [h[:2] for h in q[0]] == q[2] == expected, q
    assert q[1] == q[0][:1] and q[3] == q[0][-1:], q

    # Distinct times can round to the same Q30 fraction. The nearer wall
    # has a higher ID and must still win, even at the signed input limits.
    route = (-(1 << 31), 0, (1 << 31) - 1, 0)
    q = observe(launcher, [box(y=4 * ONE)], ("ray-all", *route), ("ray", *route),
                wall=(1, -1, 2, 1, 0, -1, 1, 1))
    assert [h[1:4] for h in q[0]] == [(1, FULL // 2, 0), (0, FULL // 2, 1)], q
    assert q[1] == q[0][:1], q


def lifecycle(launcher):
    events = [(32, "move", 0, 6 * ONE, 0), (33, "remove", 0), (33, "remove-solid", 0)]
    route = ("ray-all", -2 * ONE, 0, 12 * ONE, 0)
    requests = [(0, *route), (31, "awake", *route), (31, *route), (32, "point", 0, 0),
                (32, "point", 6 * ONE, 0), (33, *route)]
    opts = dict(wall=(10 * ONE, -ONE, 11 * ONE, ONE), stats=True)
    plain = replay(launcher, 34, [box()], *events, **opts)
    frames = replay(launcher, 34, [box()], *events, queries=requests, **opts)
    assert frames[31]["B"][0][-1] == 1
    assert frames[31]["queries"][2] == frames[0]["queries"][0]
    assert frames[31]["queries"][1] == frames[31]["queries"][2][1:]
    assert frames[32]["queries"] == {3: [], 4: [(0, 0)]}
    assert frames[33]["queries"] == {5: []}
    for tick, frame in frames.items():
        assert {k: v for k, v in frame.items() if k != "queries"} == plain[tick], frame
    for bad in (("circle", 0, 0, -1), ("aabb", 1, 0, 0, 0), ("box", 0, 0, 0, ONE, 0),
                ("cast", 0, 0, ONE, -1, 0, 1, 1), ("unknown", 0, 0)):
        replay(launcher, 0, [box()], queries=[(0, *bad)], invalid=True)


def entry(body, start, end, half):
    lo, hi = Fraction(0), Fraction(1)
    for i in (0, 1):
        r = body[4 + i] + half[i]
        a, b = body[i] - r - start[i], body[i] + r - start[i]
        d = end[i] - start[i]
        if not d:
            if not a <= 0 <= b:
                return None
            continue
        left, right = sorted((Fraction(a, d), Fraction(b, d)))
        lo, hi = max(lo, left), min(hi, right)
    return lo if lo <= hi else None


def seeded(launcher):
    rng = random.Random(840)
    bodies = [box(i * 4 * ONE, j * 4 * ONE, w=rng.randint(1, ONE), h=rng.randint(1, ONE))
              for i in range(-3, 4) for j in range(-3, 4)]
    requests, expected = [], []
    for i in range(100):
        start = tuple(rng.randint(-15 * ONE, 15 * ONE) for _ in range(2))
        end = tuple(rng.randint(-15 * ONE, 15 * ONE) for _ in range(2))
        half = (rng.randint(1, ONE), rng.randint(1, ONE)) if i % 2 else (0, 0)
        requests.append(("cast-all", *start, *half, 0, *end) if i % 2 else ("ray-all", *start, *end))
        hits = [(entry(b, start, end, half), j) for j, b in enumerate(bodies)]
        expected.append(sorted((t, j) for t, j in hits if t is not None))
    rows = observe(launcher, bodies, *requests)
    for i, hits in enumerate(expected):
        want = [(j, int(t * FULL + Fraction(1, 2))) for t, j in hits]
        assert [(h[1], h[2]) for h in rows[i]] == want, (requests[i], rows[i], want)


if __name__ == "__main__":
    segments(sys.argv[1])
    regions(sys.argv[1])
    ordering(sys.argv[1])
    lifecycle(sys.argv[1])
    seeded(sys.argv[1])
    print("Rays, box casts, spatial queries, filters and exact hit ordering match.")
