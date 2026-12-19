"""Independent arithmetic references for the Evenstep replays."""

import unittest
from fractions import Fraction
from pathlib import Path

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
