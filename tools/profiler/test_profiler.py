"""Offline checks for the separate profiler. No compiler or browser needed."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collect import (ROOT, L1_EVENTS, L2_PAIRS, arguments, cache_rates, compare_caches,
                     l2_pair, parse_events, phase_rows, write_html)
from instrument import COUNTERS, PHASES, instrument


class ProfilerTests(unittest.TestCase):
    def test_copy(self):
        source = ROOT / "engine"
        if not (source / "src/lib.rt").is_file():
            source = Path.cwd() / "engine"
        before = (source / "src/profile.rt").read_bytes()
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "phase_build/engine"
            instrument(source, target)
            self.assertIn('"//phase_build/engine:evenstep"', (target / "replay/BUILD.bazel").read_text())
            text = "\n".join(p.read_text(encoding="utf-8") for p in target.rglob("*.rt"))
            self.assertNotIn("// @timer", text)
            self.assertNotIn("// @phase", text)
            for i in range(len(PHASES) + 1):
                self.assertIn(f".clock.enter({i});", text)
            self.assertIn("pub clock: PhaseClock,", text)
            self.assertIn("clock: PhaseClock::new(),", text)
            self.assertIn("p.clock.report(tick, " + ", ".join("p." + k for k in COUNTERS) + ");", text)
            self.assertIn(f"totals: [u128; {len(PHASES)}]", text)
            fmt = text.split('println!("PT,')[1].split('"')[0]
            self.assertEqual(fmt.count("{}"), 1 + len(PHASES) + len(COUNTERS))
        self.assertEqual((source / "src/profile.rt").read_bytes(), before)

    def test_flags(self):
        expected = "rigid --profile --stats --events --hashes --substeps 2 rk4 0 1 0".split()
        self.assertEqual(arguments(expected), expected)
        self.assertEqual(arguments("rigid --stats --events --substeps 2 rk4 0 1 0".split()), expected)
        self.assertEqual(arguments("scene 0 1 0".split()), "scene --profile --hashes 0 1 0".split())

    def test_coverage(self):
        row = "PT,1," + "2," * len(PHASES) + "4,5,6,7,8,9"
        steps = [{"step_ns": 2 * len(PHASES) + 3}]
        counts = dict(zip(COUNTERS, (4, 5, 6, 7, 8, 9), strict=True))
        self.assertEqual(phase_rows([row], steps), [([2] * len(PHASES) + [3], counts)])
        for bad in ([], [row, row], [row.replace("PT,1,", "PT,2,")], [row + ",0"], [row[:-1] + "-1"]):
            with self.assertRaises(ValueError):
                phase_rows(bad, steps)
        with self.assertRaises(ValueError):
            phase_rows([row], [{"step_ns": 1}])

    def test_event_rows(self):
        events = parse_events(["# started", "14567;;cpu_core/cycles/;321;98.1;;",
                               "<not supported>;;cpu_atom/cycles/;0;0.00;;"])
        self.assertEqual([e["count"] for e in events], [14567, None])
        self.assertEqual(events[0]["running_percent"], "98.1")
        self.assertEqual(events[1]["status"], "<not supported>")

    def test_cache_events(self):
        pair = L2_PAIRS[0]
        self.assertIsNone(l2_pair("cache-misses cache-references " + pair[0]))
        self.assertEqual(l2_pair(" ".join(pair).upper()), pair)
        events = parse_events([f"200;;cpu_core/{pair[0]}/;30;100;",
                               f"17;;cpu_atom/{pair[1]}/;30;100;"])
        self.assertEqual(cache_rates(events, "L2", pair), [])
        self.assertEqual(cache_rates(events, "L2", [e["event"] for e in events]), [])
        events += parse_events([f"10;;cpu_core/{pair[1]}/;30;100;"])
        rate, = cache_rates(events, "L2", pair)
        self.assertEqual(rate["miss_rate"], .05)
        for loads, misses in (("0", "0"), ("100", "<not counted>"), ("8", "9")):
            rows = parse_events([f"{loads};;L1-dcache-loads;1;100;",
                                 f"{misses};;L1-dcache-load-misses;1;100;"])
            self.assertEqual(cache_rates(rows, "L1D", L1_EVENTS), [])

    def test_cache_comparison(self):
        def sample(misses, final):
            rows = parse_events(["100;;L1-dcache-loads;1;100;", f"{misses};;L1-dcache-load-misses;1;100;"])
            return {"scene": "cluster", "backend": "tree", "ticks": 12, "final_hash": final,
                    "hardware": {"scope": "whole_process", "events": rows, "l2_events": None,
                                 "cache_rates": cache_rates(rows, "L1D", L1_EVENTS)}}

        now = sample(8, "1")
        compare_caches(now, [sample(11, "1")])
        self.assertAlmostEqual(now["hardware"]["cache_rates"][0]["change_pp"], -3)
        now = sample(8, "2")
        compare_caches(now, [sample(11, "1")])
        self.assertNotIn("change_pp", now["hardware"]["cache_rates"][0])

    def test_safe_report(self):
        with TemporaryDirectory() as tmp:
            page = Path(tmp) / "phases.html"
            write_html(page, [{"scene": "</script><script>unsafe</script>"}])
            html = page.read_text(encoding="utf-8")
            self.assertNotIn("__PROFILE_DATA__", html)
            self.assertNotIn("<script>unsafe", html)


if __name__ == "__main__":
    unittest.main()
