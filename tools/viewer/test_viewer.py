"""Viewer-only checks. No Docker or Rattle required."""

import io
import json
import shlex
import tempfile
import unittest
from pathlib import Path

from replay import frames, scene
from serve import DEFAULT, Session


BOX = "0 65536 0 0 32768 32768 65536 0"
BODY = "B,0,0,0,65536,0,0,0,0,0\n"
ROTATION = "R,0,0,0,0,9223372036854775809\n"


class ReplayTests(unittest.TestCase):
    def test_default_scene(self):
        meta = scene(shlex.split(DEFAULT.read_text(), comments=True))
        self.assertEqual((len(meta["bodies"]), len(meta["walls"])), (14, 3))
        self.assertEqual(meta["events"][0][:3], [240, "kick", 0])
        self.assertEqual(meta["ticks"], 600)

    def test_sensor_gate(self):
        path = DEFAULT.with_name("sensor-gate.txt")
        meta = scene(shlex.split(path.read_text(), comments=True))
        self.assertEqual(meta["shapes"], ["circle", "capsule"])
        self.assertEqual(meta["wallFilters"][0], [2, 1, 0, 1])
        self.assertEqual(meta["filters"][1], [4, 1, 0, 0])
        self.assertTrue(meta["report"])
        meta = scene((f"rigid --events 0 0 1 {BOX} 0 0 -1 -1 1 1 shape 0 circle "
                      "wall-filter 0 2 1 0 1 query 0 physical mask 1 point 0 0").split())
        data = "W,0,0\n" + BODY + ROTATION + "E,0,0,0,1,1,1\nS,0,0,0,1\nU,0,0,0\n"
        frame, = frames(io.StringIO(data), meta)
        self.assertEqual(frame["E"], [[0, 0, 1, 1, 1]])
        self.assertEqual(frame["S"], [[0, 0, 1]])
        self.assertEqual(meta["queries"], [[0, "point", 0, 0]])

    def test_yields_before_eof_and_allows_removal(self):
        meta = scene(f"scene euler 0 1 1 {BOX} at 1 remove 0".split())
        stream = io.StringIO("startup message\nW,0,0\n" + BODY + "C,0,0,0,1,1,1,0\nW,1,0\nL,1\n")
        it = frames(stream, meta)
        self.assertEqual(next(it)["C"][0][3], 1)
        self.assertLess(stream.tell(), len(stream.getvalue()))
        last = next(it)
        self.assertTrue(last["limited"])
        self.assertEqual(last["B"], [])
        self.assertEqual(list(it), [])

    def test_stats_contacts_and_queries(self):
        meta = scene((f"rigid --stats --broad-phase tree --limits 8 512 --friction 1 0 rk4 "
                      f"0 0 1 {BOX} 0 0 -65536 -65536 65536 0 "
                      "query 0 bodies awake skip-body 1 point 0 65536 "
                      "query 0 walls ray 0 65536 0 -65536").split())
        csv = ("W,0,0\nD,0,1,2,3,4,5,6,7\nQ,0,1,2,3,4,5,6,7,8,9\nF,0,0\n" + BODY + ROTATION +
               "P,0,0,0,1,0,0,0,65536,9223372036854775809\nT,0,0,0,1,1,0,-1,1\n"
               "U,0,0,1\nO,0,0,0,0\nU,0,1,1\nH,0,1,1,0,32768,0,0,0,0,0,65536,0\n")
        frame, = frames(io.StringIO(csv), meta)
        self.assertEqual(frame["P"][0][-1], "9223372036854775809")
        self.assertEqual(frame["R"][0][-1], frame["P"][0][-1])
        self.assertEqual(frame["H"][0][:4], [1, 1, 0, 32768])
        self.assertEqual(frame["Q"][2], 3)
        self.assertEqual(frame["D"][2], 3)
        self.assertEqual(frame["T"][0][-2], "-1")
        self.assertEqual(meta["queries"][0], [0, "point", 0, 65536])

    def test_incomplete_or_mismatched_frames(self):
        meta = scene(f"rigid 0 0 1 {BOX} 0 0".split())
        for data in ["", "W,0,0\n", "W,1,0\n", "W,0,0\n" + BODY,
                     "W,0,0\n" + BODY * 2, "W,0,0\nB,0,0\n"]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                list(frames(io.StringIO(data), meta))
        meta = scene(f"scene 0 0 1 {BOX} query 0 point 0 65536".split())
        with self.assertRaisesRegex(ValueError, "incomplete query"):
            list(frames(io.StringIO("W,0,0\n" + BODY + "U,0,0,1\n"), meta))

    def test_bounded_playback_and_late_reader(self):
        meta = scene(f"scene 0 625 1 {BOX}".split())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.csv"
            path.write_text("".join(f"W,{t},1\nB,{t},0,{t},0,0,0,0,0,0\n" for t in range(626)))
            session = Session(meta, None, str(path))
            try:
                ticks = []
                while True:
                    batch = json.loads(session.batch(len(ticks)))
                    self.assertIsNone(batch["error"])
                    self.assertTrue(batch["frames"] or batch["done"])
                    ticks.extend(f["tick"] for f in batch["frames"])
                    if batch["done"]:
                        break
                self.assertEqual(ticks, list(range(626)))
                self.assertEqual(json.loads(session.batch(0))["frames"][0]["tick"], 26)
            finally:
                session.close()


if __name__ == "__main__":
    unittest.main()
