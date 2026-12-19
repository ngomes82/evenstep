"""Advance all moving boxes to each impact using exact fractional positions."""

from fractions import Fraction


def solve_axis(bodies, solids, axis):
    cross = 1 - axis
    positions = [Fraction(b[axis]) for b in bodies]
    speeds = [b[axis + 2] for b in bodies]
    normals = [0] * len(bodies)
    remaining = Fraction(1)

    while True:
        motion = [int(Fraction(v, 60)) for v in speeds]
        events = []

        def schedule(gap, closing, a, b):
            assert gap >= 0
            if closing == 0 and gap > 0:
                return
            delay = gap / closing if closing else remaining
            if delay <= remaining:
                events.append((delay, a, b))

        for i, body in enumerate(bodies):
            if speeds[i] == 0:
                continue
            direction = 1 if speeds[i] > 0 else -1
            limit = (1 << 31) - 1 if direction > 0 else -(1 << 31)
            gap = direction * (limit - positions[i])
            edge = positions[i] + direction * body[axis + 4]
            for wall in solids:
                if (body[cross] + body[cross + 4] <= wall[cross]
                        or body[cross] - body[cross + 4] >= wall[cross + 2]):
                    continue
                face = wall[axis] if direction > 0 else wall[axis + 2]
                distance = direction * (face - edge)
                if distance >= 0:
                    gap = min(gap, distance)
            schedule(gap, abs(motion[i]), i, i)

        for i, body in enumerate(bodies):
            for j in range(i):
                other = bodies[j]
                if abs(body[cross] - other[cross]) >= body[cross + 4] + other[cross + 4]:
                    continue
                a, b = (i, j) if positions[i] < positions[j] else (j, i)
                gap = positions[b] - positions[a] - body[axis + 4] - other[axis + 4]
                if speeds[a] > speeds[b]:
                    schedule(gap, motion[a] - motion[b], a, b)

        # min keeps insertion order on ties. Process contacts even at tick end.
        delay, a, b = min(events, key=lambda e: e[0], default=(remaining, None, None))
        positions = [p + v * delay for p, v in zip(positions, motion)]
        remaining -= delay
        if a is None:
            break
        if a == b:
            normals[a] = -1 if speeds[a] > 0 else 1
            speeds[a] = 0
        else:
            speeds[a], speeds[b] = speeds[b], speeds[a]
            normals[a], normals[b] = -1, 1

    for i, body in enumerate(bodies):
        assert positions[i].denominator == 1
        body[axis] = int(positions[i])
        body[axis + 2] = speeds[i]
    return normals


def world_trace(gravity, ticks, count, *values):
    """Return a CSV trace for a valid world command in stable body order."""
    bodies = [list(values[i:i + 6]) for i in range(0, count * 6, 6)]
    solids = [values[i:i + 4] for i in range(count * 6, len(values), 4)]
    nx = ny = [0] * count
    rows = []
    for tick in range(ticks + 1):
        if tick:
            for body in bodies:
                vy = body[3] + int(Fraction(gravity, 60))
                body[3] = max(-(1 << 31), min((1 << 31) - 1, vy))
            nx = solve_axis(bodies, solids, 0)
            ny = solve_axis(bodies, solids, 1)
        for i, (x, y, vx, vy, _, _) in enumerate(bodies):
            rows.append(f"{tick},{i},{x},{y},{vx},{vy},{nx[i]},{ny[i]}\n")
    return "".join(rows).encode("ascii")
