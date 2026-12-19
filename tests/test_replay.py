"""Independent arithmetic references for the Evenstep replays."""

import unittest
from fractions import Fraction
from pathlib import Path

from dynamics_reference import ONE, free_flight, impact
from world_reference import world_trace

MAX_U32 = (1 << 32) - 1
MIN_I32 = -(1 << 31)
MAX_I32 = (1 << 31) - 1
FIXTURE = Path(__file__).with_name("replay.csv")


def axis_at(start: int, speed: int, tick: int) -> int:
    """Evaluate the closed form using Python's arbitrary precision integers."""
    if not (0 <= start <= MAX_U32 and 0 <= speed <= MAX_U32 and tick >= 0):
        raise ValueError("Expected unsigned 32-bit inputs and a nonnegative tick")
    position = start + speed * tick
    if position > MAX_U32:
        raise OverflowError(f"Position exceeds u32 at tick {tick}")
    return position


def reference_trace() -> bytes:
    rows = (
        f"{tick},{axis_at(65534, 3, tick)},{axis_at(4294967289, 2, tick)}\n"
        for tick in range(4)
    )
    return "".join(rows).encode("ascii")


def fixed_at(start: int, velocity: int, tick: int) -> int:
    """Use a closed form since constant velocity cannot reverse direction."""
    if not (MIN_I32 <= start <= MAX_I32 and MIN_I32 <= velocity <= MAX_I32
            and 0 <= tick <= MAX_U32):
        raise ValueError("Expected signed Q16.16 inputs and a u32 tick")
    displacement = int(Fraction(velocity, 60))
    return min(MAX_I32, max(MIN_I32, start + tick * displacement))


def fixed_trace(x: int, y: int, vx: int, vy: int, ticks: int) -> bytes:
    rows = (
        f"{tick},{fixed_at(x, vx, tick)},{fixed_at(y, vy, tick)}\n"
        for tick in range(ticks + 1)
    )
    return "".join(rows).encode("ascii")


def sweep(position, speed, half, cross, cross_half, faces):
    """Measure the distance from the leading edge to the nearest obstacle."""
    target = fixed_at(position, speed, 1)
    if speed == 0:
        return position, 0, 0
    direction = 1 if speed > 0 else -1
    edge = position + direction * half
    distances = []
    for low, high, bottom, top in faces:
        if max(cross - cross_half, bottom) >= min(cross + cross_half, top):
            continue
        face = low if direction > 0 else high
        gap = direction * (face - edge)
        if 0 <= gap <= abs(target - position):
            distances.append(gap)
    if distances:
        return position + direction * min(distances), 0, -direction
    return target, speed, 0


def gravity_trace(x, y, vx, vy, w, h, gravity, ticks, *bounds) -> bytes:
    """Replay a valid scene with exact fractions and unbounded edge coordinates."""
    solids = [bounds[i:i + 4] for i in range(0, len(bounds), 4)]
    horizontal = [(x0, x1, y0, y1) for x0, y0, x1, y1 in solids]
    vertical = [(y0, y1, x0, x1) for x0, y0, x1, y1 in solids]
    rows = [f"0,{x},{y},{vx},{vy},0,0\n"]
    for tick in range(1, ticks + 1):
        vy = fixed_at(vy, gravity, 1)
        x, vx, nx = sweep(x, vx, w, y, h, horizontal)
        y, vy, ny = sweep(y, vy, h, x, w, vertical)
        rows.append(f"{tick},{x},{y},{vx},{vy},{nx},{ny}\n")
    return "".join(rows).encode("ascii")


class DynamicsTests(unittest.TestCase):
    def test_constant_acceleration(self):
        self.assertEqual(free_flight(0, -7200), (-1, -120))
        self.assertEqual(free_flight(0, -7200, euler=True), (-2, -120))
        self.assertEqual(free_flight(-60, 1), (0, -60))

    def test_mass_and_restitution(self):
        for e in (0, ONE // 2, ONE):
            u, v = impact(480, 0, ONE, 3 * ONE, e)
            self.assertEqual(u + 3 * v, 480)
            self.assertEqual(v - u, 480 * e // ONE)
        self.assertEqual(impact(480, 0, ONE, 3 * ONE, ONE), (-240, 240))
        self.assertEqual(impact(480, 0, ONE, 3 * ONE, 0), (120, 120))


class WorldTests(unittest.TestCase):
    def test_fractional_hit_keeps_tangential_motion(self):
        rows = world_trace(0, 1, 2, -4, 0, 300, 60, 1, 1, 4, 0, -300, -60, 1, 1)
        self.assertEqual(rows.splitlines()[-2:], [
            b"1,0,-3,1,-300,60,-1,0",
            b"1,1,3,-1,300,-60,1,0",
        ])

    def test_chain_transfers_remaining_motion_twice(self):
        rows = world_trace(0, 1, 3, 0, 0, 600, 0, 1, 1,
                           4, 0, 0, 0, 1, 1, 8, 0, 0, 0, 1, 1)
        self.assertEqual(rows.splitlines()[-3:], [
            b"1,0,2,0,0,0,-1,0",
            b"1,1,6,0,0,0,-1,0",
            b"1,2,14,0,600,0,1,0",
        ])

    def test_stack_settles_against_floor(self):
        rows = world_trace(-3600, 60, 2, 0, 1, 0, 0, 1, 1,
                           0, 3, 0, 0, 1, 1, -10, -1, 10, 0)
        self.assertEqual(rows.splitlines()[-2:], [
            b"60,0,0,1,0,0,0,1",
            b"60,1,0,3,0,0,0,1",
        ])

    def test_wall_prevents_later_pair_hit(self):
        rows = world_trace(0, 1, 2, 0, 0, 600, 0, 1, 1,
                           8, 0, 0, 0, 1, 1, 4, -2, 5, 2)
        self.assertEqual(rows.splitlines()[-2:], [
            b"1,0,3,0,0,0,-1,0",
            b"1,1,8,0,0,0,0,0",
        ])


class GravityTests(unittest.TestCase):
    def test_land_and_slide(self):
        self.assertEqual(
            gravity_trace(0, 4, 60, 0, 1, 1, -3600, 3, -50, -1, 50, 0),
            b"0,0,4,60,0,0,0\n1,1,3,60,-60,0,0\n"
            b"2,2,1,60,0,0,1\n3,3,1,60,0,0,1\n",
        )

    def test_fast_motion_hits_nearest_thin_wall_in_either_order(self):
        near, far = (3, -5, 4, 5), (8, -5, 9, 5)
        for walls in (near + far, far + near):
            trace = gravity_trace(0, 0, 6000, 60, 1, 1, 0, 1, *walls)
            self.assertEqual(trace.splitlines()[-1], b"1,2,1,0,60,-1,0")

    def test_horizontal_motion_enters_platform_before_falling(self):
        trace = gravity_trace(0, 2, 120, -120, 1, 1, 0, 1, 2, -1, 10, 0)
        self.assertEqual(trace.splitlines()[-1], b"1,2,1,120,0,0,1")

    def test_leave_a_surface(self):
        trace = gravity_trace(0, 1, 0, 120, 1, 1, -3600, 1, -5, -1, 5, 0)
        self.assertEqual(trace.splitlines()[-1], b"1,0,2,0,60,0,0")


class MotionTests(unittest.TestCase):
    def test_crossing_zero(self):
        self.assertEqual(
            fixed_trace(-65536, 32768, 1966110, -983099, 3),
            b"0,-65536,32768\n1,-32768,16384\n2,0,0\n3,32768,-16384\n",
        )

    def test_round_displacement_before_adding_each_tick(self):
        for sign in (-1, 1):
            self.assertEqual(fixed_at(-sign, sign * 59, 60), -sign)
            self.assertEqual(fixed_at(0, sign * 119, 60), sign * 60)

    def test_clamp_outward_and_move_inward(self):
        self.assertEqual(fixed_at(MAX_I32 - 1, 120, 1), MAX_I32)
        self.assertEqual(fixed_at(MIN_I32 + 1, -120, 1), MIN_I32)
        self.assertEqual(fixed_at(MAX_I32, -60, 1), MAX_I32 - 1)
        self.assertEqual(fixed_at(MIN_I32, 60, 1), MIN_I32 + 1)


class ReplayTests(unittest.TestCase):
    def test_trace_matches_fixture_byte_for_byte(self):
        self.assertEqual(reference_trace(), FIXTURE.read_bytes())

    def test_stationary_axis_at_upper_limit(self):
        self.assertEqual(axis_at(MAX_U32, 0, 1_000_000), MAX_U32)

    def test_last_valid_tick_and_first_overflow(self):
        self.assertEqual(axis_at(4294967289, 2, 3), MAX_U32)
        with self.assertRaises(OverflowError):
            axis_at(4294967289, 2, 4)

    def test_invalid_inputs(self):
        for case in [(-1, 1, 1), (0, -1, 1), (0, 0, -1),
                     (MAX_U32 + 1, 0, 0), (0, MAX_U32 + 1, 0)]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                axis_at(*case)


if __name__ == "__main__":
    unittest.main(verbosity=2)
