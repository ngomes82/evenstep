"""Independent arithmetic reference for the first Evenstep replay."""

import unittest
from pathlib import Path

MAX_U32 = (1 << 32) - 1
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
