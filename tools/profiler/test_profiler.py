"""Offline checks for the separate profiler. No compiler or browser needed."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collect import ROOT, arguments, phase_rows, write_html
from instrument import PHASES, instrument


class ProfilerTests(unittest.TestCase):
    def test_copy(self):
        source = ROOT / "engine"
        if not (source / "src/lib.rt").is_file():
            source = Path.cwd() / "evenstep"
        before = (source / "src/profile.rt").read_bytes()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "phase_build/evenstep"
            instrument(source, target)
            self.assertIn('"//phase_build/evenstep"', (target / "replay/BUILD.bazel").read_text())
            text = "\n".join(p.read_text(encoding="utf-8") for p in target.rglob("*.rt"))
            self.assertNotIn("// @timer", text)
            self.assertNotIn("// @phase", text)
            for i in range(len(PHASES) + 1):
                self.assertIn(f".clock.enter({i});", text)
            self.assertIn("pub clock: PhaseClock,", text)
            self.assertIn("clock: PhaseClock::new(),", text)
            self.assertIn("p.clock.report(tick, p.manifold_reuses);", text)
            fmt = text.split('println!("PT,')[1].split('"')[0]
            self.assertEqual(fmt.count("{}"), len(PHASES) + 2)
        self.assertEqual((source / "src/profile.rt").read_bytes(), before)

    def test_flags(self):
        expected = "rigid --profile --stats --events --hashes --substeps 2 rk4 0 1 0".split()
        self.assertEqual(arguments(expected), expected)
        self.assertEqual(arguments("rigid --stats --events --substeps 2 rk4 0 1 0".split()), expected)
        self.assertEqual(arguments("scene 0 1 0".split()), "scene --profile --hashes 0 1 0".split())

    def test_coverage(self):
        row = "PT,1," + "2," * len(PHASES) + "4"
        steps = [{"step_ns": 2 * len(PHASES) + 3}]
        self.assertEqual(phase_rows([row], steps), [([2] * len(PHASES) + [3], 4)])
        for bad in ([], [row, row], [row.replace("PT,1,", "PT,2,")], [row + ",0"], [row[:-1] + "-1"]):
            with self.assertRaises(ValueError):
                phase_rows(bad, steps)
        with self.assertRaises(ValueError):
            phase_rows([row], [{"step_ns": 1}])

    def test_safe_report(self):
        with TemporaryDirectory() as tmp:
            page = Path(tmp) / "phases.html"
            write_html(page, [{"scene": "</script><script>unsafe</script>"}])
            html = page.read_text(encoding="utf-8")
            self.assertNotIn("__PROFILE_DATA__", html)
            self.assertNotIn("<script>unsafe", html)


if __name__ == "__main__":
    unittest.main()
