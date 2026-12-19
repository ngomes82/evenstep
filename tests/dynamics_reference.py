"""Analytic v0.5 fixtures. All impact times here are known in advance."""

from fractions import Fraction

ONE = 65536
MAX = (1 << 31) - 1
MIN = -(1 << 31)


def clamp(value):
    return min(MAX, max(MIN, int(value)))


def free_flight(speed, acceleration, euler=False):
    final = clamp(speed + int(Fraction(acceleration, 60)))
    average = final if euler else speed + Fraction(acceleration, 120)
    return int(average / Fraction(60)), final


def impact(u, v, m, n, e):
    """Impulse on the right box, using exact rational inverse masses."""
    impulse = (1 + Fraction(e, ONE)) * (u - v) / (Fraction(1, m) + Fraction(1, n))
    return clamp(u - impulse / m), clamp(v + impulse / n)


def trace(frames):
    return "".join(
        f"{tick},{index},{x},{y},{vx},{vy},{nx},{ny}\n"
        for tick, frame in enumerate(frames)
        for index, (x, y, vx, vy, nx, ny) in enumerate(frame)
    ).encode("ascii")


def scenarios():
    for mode in [(), ("rk4",), ("euler",)]:
        y, vy = 20, 0
        frames = [[(0, y, 60, vy, 0, 0)]]
        for tick in range(1, 4):
            dy, vy = free_flight(vy, -7200, mode == ("euler",))
            y += dy
            frames.append([(tick, y, 60, vy, 0, 0)])
        yield (*mode, -7200, 3, 1, 0, 20, 60, 0, 1, 1, ONE, 0), trace(frames)

    # The left box travels four raw units to contact at exactly half a tick.
    for m, n, e1, e2 in [
        (ONE, 3 * ONE, ONE, ONE),
        (3 * ONE, ONE, 0, ONE),
        (ONE, ONE, ONE, ONE // 2),
        (ONE, ONE, ONE // 2, ONE),
    ]:
        u, v = impact(480, 0, m, n, min(e1, e2))
        left = (0, 0, 480, 60, 1, 1, m, e1)
        right = (6, 0, 0, 0, 1, 1, n, e2)
        start = [(0, 0, 480, 60, 0, 0), (6, 0, 0, 0, 0, 0)]
        end = [(4 + u // 120, 1, u, 60, -1, 0), (6 + v // 120, 0, v, 0, 1, 0)]
        yield (0, 1, 2, *left, *right), trace([start, end])
        yield (0, 1, 2, *right, *left), trace([start[::-1], end[::-1]])

    # At half a tick vy is -600, then +300 after the rebound and +180 at the end.
    floor = (-50, -1, 50, 0)
    yield (-14400, 1, 1, 0, 6, 60, -480, 1, 1, ONE, ONE // 2, *floor), trace([
        [(0, 6, 60, -480, 0, 0)], [(1, 3, 60, 180, 0, 1)],
    ])
    yield (-7200, 1, 2, 0, 1, 0, 0, 1, 1, ONE, ONE,
           0, 3, 0, 0, 1, 1, ONE, ONE, *floor), trace([
        [(0, 1, 0, 0, 0, 0), (0, 3, 0, 0, 0, 0)],
        [(0, 1, 0, 0, 0, 1), (0, 3, 0, 0, 0, 1)],
    ])

    # These products exceed i64. The outgoing velocity of the light box clips.
    u, v = impact(MAX, MIN, MAX, 1, ONE)
    yield (0, 1, 2, 0, 0, MAX, 0, 1, 1, MAX, ONE,
           2, 0, MIN, 0, 1, 1, 1, ONE), trace([
        [(0, 0, MAX, 0, 0, 0), (2, 0, MIN, 0, 0, 0)],
        [(int(Fraction(u, 60)), 0, u, 0, -1, 0), (2 + int(Fraction(v, 60)), 0, v, 0, 1, 0)],
    ])

    # A perfectly elastic box wedged between adjacent walls cannot stall its neighbor.
    yield (0, 1, 2, 0, 0, 600, 0, 1, 1, ONE, ONE, 0, 10, 60, 0, 1, 1, ONE, ONE,
           -3, -5, -1, 5, 1, -5, 3, 5), trace([
        [(0, 0, 600, 0, 0, 0), (0, 10, 60, 0, 0, 0)],
        [(0, 0, 0, 0, 1, 0), (1, 10, 60, 0, 0, 0)],
    ])
