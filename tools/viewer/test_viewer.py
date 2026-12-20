"""Viewer-only checks. No Docker or Rattle required."""

import io
import json
import shlex
import tempfile
import unittest
from pathlib import Path

from replay import frames, scene
from serve import DEFAULT, DEMOS, Session


BOX = "0 65536 0 0 32768 32768 65536 0"
BODY = "B,0,0,0,65536,0,0,0,0,0\n"
ROTATION = "R,0,0,0,0,9223372036854775809\n"


class ReplayTests(unittest.TestCase):
    def test_step_profile(self):
        meta = scene(f"rigid --profile 0 1 1 {BOX} 0 0".split())
        stream = ("W,0,0\n" + BODY + ROTATION + "W,1,1\n"
                  + BODY.replace("B,0,", "B,1,") + ROTATION.replace("R,0,", "R,1,")
                  + "PF,1,12345,1,1,1,2,2,0,0,0\nPW,1,1,0,0,0,0,0,0,0,0,0,0,0,0\n")
        with self.assertRaisesRegex(ValueError, "incomplete profile"):
            list(frames(io.StringIO(stream), meta))
        _, last = frames(io.StringIO(stream + "PM,1,256,0,0,2048,0,0,128\n"), meta)
        self.assertEqual(last["PF"][0], 12345)
        self.assertEqual(sum(last["PM"]), 2432)

    def test_advanced_joints(self):
        for name, kind in (("wheel-suspension", "wheel"), ("gear-train", "gear"),
                           ("breakaway", "rope"), ("motor-controls", "prismatic")):
            with self.subTest(name=name):
                meta = scene(shlex.split(DEMOS[name].read_text(), comments=True))
                self.assertIn(kind, [j["kind"] for j in meta["joints"]])
        meta = scene((f"rigid 0 1 1 {BOX} 0 0 joint wheel 0 -1 0 0 0 0 0 0 0 0 "
                      "break 0 10 0 ramp 0 20 30 40").split())
        stream = ("W,0,0\n" + BODY + ROTATION + "J,0,0," + ",".join(["0"] * 12)
                  + "\nW,1,1\n" + BODY.replace("B,0,", "B,1,") + ROTATION.replace("R,0,", "R,1,")
                  + "JB,1,0,2,20,0,0\n")
        first, last = frames(io.StringIO(stream), meta)
        self.assertEqual(len(first["J"]), 1)
        self.assertEqual(last["J"], [])
        self.assertEqual(last["JB"], [[0, 2, 20, 0, 0]])
        with self.assertRaisesRegex(ValueError, "invalid joint break"):
            list(frames(io.StringIO(stream.replace("JB,1,0,2", "JB,1,0,5")), meta))

    def test_state_hash(self):
        meta = scene(f"rigid --hashes 0 0 1 {BOX} 0 0".split())
        stream = "W,0,0\nHS,0,0,18446744073709551615\n" + BODY + ROTATION
        frame, = frames(io.StringIO(stream), meta)
        self.assertEqual(frame["stateHash"], "ffffffffffffffff")
        with self.assertRaisesRegex(ValueError, "missing state hash"):
            list(frames(io.StringIO("W,0,0\n" + BODY + ROTATION), meta))

    def test_contact_materials(self):
        for name in ("conveyor-transfer", "impact-gallery", "jump-through", "rolling-race"):
            with self.subTest(name=name):
                meta = scene(shlex.split(DEMOS[name].read_text(), comments=True))
                self.assertTrue(meta["report"])
                self.assertEqual(len(meta["materials"]), len(meta["parts"]))
                self.assertEqual(len(meta["wallMaterials"]), len(meta["walls"]))
        args = (f"rigid --stats --events --impact-threshold 2 0 1 1 {BOX} 0 0 "
                "-100000 -10000 100000 0 wall-material 0 60 10 1 "
                "wall-rule 0 0 surface 0 20 15 at 1 wall-rule 0 0 default")
        meta = scene(args.split())
        self.assertEqual(meta["wallMaterials"], [[60, 10, 1]])
        self.assertEqual(meta["rules"], [["wall-rule", 0, 0, "surface", 0, 20, 15]])
        self.assertEqual(meta["events"], [[1, "wall-rule", 0, 0, "default"]])
        step = BODY.replace("B,0,", "B,1,") + ROTATION.replace("R,0,", "R,1,")
        stream = ("W,0,0\n" + BODY + ROTATION + "W,1,1\n" + step +
                  "IM,1,0,0,1,0,0,0,65536,3,9223372036854775809\n"
                  "RM,1,0,0,1,60,10,-9223372036854775809\n")
        _, last = frames(io.StringIO(stream), meta)
        self.assertEqual(last["IM"][0][-1], "9223372036854775809")
        self.assertEqual(last["RM"][0][-1], "-9223372036854775809")
        with self.assertRaisesRegex(ValueError, "invalid impact"):
            list(frames(io.StringIO(stream.replace("65536,3,", "65536,2,")), meta))

    def test_body_motion(self):
        for name, kind in (("moving-platforms", 2), ("gravity-lab", 0),
                           ("force-lab", 0), ("kinematic-paddle", 2), ("body-switch", 1)):
            with self.subTest(name=name):
                meta = scene(shlex.split(DEMOS[name].read_text(), comments=True))
                self.assertEqual(meta["motion"][0][0], kind)
        meta = scene(f"rigid 0 0 1 {BOX} 0 0 type 0 kinematic damping 0 32 16".split())
        stream = "W,0,0\n" + BODY + ROTATION + "BM,0,0,2,65536,32,16\n"
        frame, = frames(io.StringIO(stream), meta)
        self.assertEqual(frame["BM"], [[0, *meta["motion"][0]]])
        with self.assertRaisesRegex(ValueError, "body motion"):
            list(frames(io.StringIO(stream.replace(",2,65536,", ",3,65536,")), meta))
        with self.assertRaisesRegex(ValueError, "damping"):
            scene(f"rigid 0 0 1 {BOX} 0 0 damping 0 0 -1".split())
        meta = scene(f"rigid 0 2 0 at 1 spawn kinematic box {BOX} 0 0 at 2 type 0 dynamic".split())
        self.assertEqual(meta["motion"][0][0], 2)
        self.assertEqual(meta["events"][-1], [2, "type", 0, 0])

    def test_outline_demos(self):
        for name, owners in (("concave-catcher", [0]), ("spinning-stars", [0, 1, 2]),
                             ("puzzle-lock", [0, 1]), ("concave-gears", [0, 1]),
                             ("outline-seams", [0])):
            with self.subTest(name=name):
                args = shlex.split(DEMOS[name].read_text(), comments=True)
                meta = scene(args)
                self.assertEqual(meta["outlines"], owners)
                self.assertEqual(meta["outlineArgs"], tuple(args))

    def test_outline_slots_and_snapshots(self):
        # Two generated triangles, then a spawned body's primary. The viewer
        # learns the extra slot from the replay before applying spawn IDs.
        args = (f"rigid 0 1 1 {BOX} 0 0 outline 0 4 0 0 6 0 2 2 0 6 "
                "filter 0 2 7 0 1 at 1 spawn box 262144 0 0 0 1024 1024 65536 0 0 0").split()
        meta = scene(args)

        def pieces(t):
            return (f"I,{t},0,0,1,-1,0,4,2,32768\nX,{t},0,0,4\n"
                    f"G,{t},0,0,32768,3,1,0,3\nV,{t},0,0,-3,-1,0,-65536\n"
                    f"V,{t},0,1,3,-1,29309,58617\nV,{t},0,2,-1,1,-46341,46341\n"
                    f"I,{t},1,0,-1,1,0,2,4,32768\nX,{t},1,0,1\n"
                    f"G,{t},1,0,32768,1,3,0,3\nV,{t},1,0,-1,-3,46341,-46341\n"
                    f"V,{t},1,1,1,-1,58617,29309\nV,{t},1,2,-1,3,-65536,0\n")

        stream = ("W,0,0\n" + BODY + ROTATION + pieces(0) +
                  "W,1,2\nZ,1\nB,1,0,0,65536,0,0,0,0,0\nR,1,0,0,0,1\nM,1,0,65536\n"
                  "B,1,1,262144,0,0,0,1,0,0\nR,1,1,0,0,1\nM,1,1,65536\n" + pieces(1) +
                  "I,1,2,1,0,0,0,1024,1024,65536\n")
        first, second = frames(io.StringIO(stream), meta)
        self.assertEqual(first["resolved"]["primary"], [0, 2])
        self.assertEqual(first["resolved"]["filters"][1], [2, 7, 0, 1])
        self.assertEqual(second["X"], [[0, 0, 4], [1, 0, 1]])
        with self.assertRaisesRegex(ValueError, "seam mask"):
            list(frames(io.StringIO(stream.replace("X,0,0,0,4", "X,0,0,0,8")), meta))

    def test_terrain_and_runtime_scenes(self):
        def demo(name):
            return scene(shlex.split(DEMOS[name].read_text(), comments=True))

        self.assertEqual(len(demo("terrain-run")["edges"]), 8)
        loop = demo("terrain-loop")
        self.assertEqual(loop["edges"][7][:2], [4, 4])
        self.assertEqual(loop["wallEnd"][4:], [240] * 4)
        workshop = demo("runtime-workshop")
        self.assertEqual(workshop["bodyBirth"], [0, 90, 300])
        self.assertEqual(workshop["primary"], [0, 2, 4])
        self.assertEqual(workshop["partEnd"][1:4:2], [185, 190])
        self.assertEqual(workshop["wallBirth"], [0, 0, 80, 365])

    def test_spawn_and_retire_from_empty_world(self):
        meta = scene((f"rigid 0 3 0 chain open 2 -65536 0 65536 0 "
                      f"at 1 spawn box {BOX} 0 0 at 2 remove-collider 0 at 3 remove 0").split())
        rows = ["W,0,0", "N,0,0,0,1,-65536,0,65536,0"]
        for t in (1, 2):
            rows.extend([f"W,{t},1", f"Z,{t}", f"N,{t},0,0,1,-65536,0,65536,0",
                         f"B,{t},0,0,65536,0,0,0,0,0", f"R,{t},0,0,0,10922", f"M,{t},0,65536"])
            if t == 1:
                rows.append("I,1,0,0,0,0,0,32768,32768,65536")
        rows.append("W,3,0")
        stream = "\n".join(rows)
        trace = list(frames(io.StringIO(stream), meta))
        self.assertEqual([len(f["B"]) for f in trace], [0, 1, 1, 0])
        self.assertEqual([len(f["I"]) for f in trace], [0, 1, 0, 0])
        with self.assertRaisesRegex(ValueError, "snapshot"):
            list(frames(io.StringIO(stream.replace("Z,2\n", "")), meta))
        with self.assertRaisesRegex(ValueError, "chain edges"):
            list(frames(io.StringIO(stream.replace("N,1,0,0,1", "N,1,0,0,2")), meta))

    def test_polygon_scenes(self):
        for name in ("polygon-avalanche", "hexagon-stack", "spinning-blade", "polygon-pinball",
                     "inclined-ramps", "compound-hammer", "compound-vehicle", "mechanical-claw"):
            with self.subTest(name=name):
                meta = scene(shlex.split(DEMOS[name].read_text(), comments=True))
                self.assertIn("polygon", meta["shapes"])
                self.assertGreater(meta["ticks"], 0)
        self.assertEqual(len(meta["joints"]), 3)

    def test_compound_scenes(self):
        expected = {"compound-hammer": (7, 8, 1), "compound-vehicle": (4, 5, 2),
                    "mechanical-claw": (4, 6, 3), "compound-sensor": (1, 5, 0)}
        for name, counts in expected.items():
            with self.subTest(name=name):
                meta = scene(shlex.split(DEMOS[name].read_text(), comments=True))
                self.assertEqual(tuple(len(meta[k]) for k in ("bodies", "parts", "joints")), counts)
                self.assertFalse(any(j["kind"] == "weld" for j in meta["joints"]))

    def test_compound_geometry_and_child_hit(self):
        meta = scene((f"rigid 0 0 1 {BOX} 0 0 part 0 65536 0 0 8192 8192 0 "
                      "shape 1 circle filter 1 2 7 0 1 surface 1 0 300 100 "
                      "query 0 point 65536 65536").split())
        self.assertEqual(meta["surfaces"][1], [0, 300, 100])
        stream = ("W,0,0\n" + BODY + ROTATION +
                  "I,0,0,0,0,0,0,32768,32768,65536\n"
                  "I,0,1,0,65536,0,0,8192,8192,0\nU,0,0,1\nO,0,0,0,1\n")
        frame, = frames(io.StringIO(stream), meta)
        self.assertEqual(frame["O"], [[0, 0, 1]])
        with self.assertRaisesRegex(ValueError, "owner"):
            list(frames(io.StringIO(stream.replace("I,0,1,0,", "I,0,1,1,")), meta))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "parts.csv"
            path.write_text(stream)
            session = Session(meta, None, str(path))
            try:
                batch = json.loads(session.batch(0))
                self.assertEqual(batch["geometry"]["I"], frame["I"])
            finally:
                session.close()

    def test_polygon_geometry_and_distance(self):
        meta = scene((f"rigid 0 0 2 {BOX} 0 0 262144 0 0 0 32768 32768 65536 0 0 0 "
                      "shape 0 polygon 0 3 -32768 -32768 65536 -32768 -32768 65536 "
                      "density 0 65536 query 0 distance 0 1").split())
        stream = ("W,0,0\n" + BODY + ROTATION +
                  "G,0,0,73728,73728,0,0,0,3\n"
                  "V,0,0,0,-32768,-32768,0,-65536\nV,0,0,1,65536,-32768,46341,46341\n"
                  "V,0,0,2,-32768,65536,-65536,0\n"
                  "B,0,1,262144,0,0,0,1,0,0\nR,0,1,0,0,10922\n"
                  "U,0,0,1\nA,0,0,163840,65536,32768,229376,32768,-65536,0\n")
        frame, = frames(io.StringIO(stream), meta)
        self.assertEqual(frame["A"][0][1], 163840)
        self.assertEqual(len(frame["V"]), 3)
        with self.assertRaisesRegex(ValueError, "incomplete polygon"):
            list(frames(io.StringIO(stream.replace("V,0,0,2,-32768,65536,-65536,0\n", "")), meta))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "geometry.csv"
            path.write_text(stream)
            session = Session(meta, None, str(path))
            try:
                batch = json.loads(session.batch(0))
                self.assertEqual(batch["geometry"]["V"], frame["V"])
                self.assertEqual(batch["frames"][0]["A"], frame["A"])
            finally:
                session.close()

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
