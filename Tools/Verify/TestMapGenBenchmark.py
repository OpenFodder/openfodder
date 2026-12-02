"""Contracts for the artifact-only benchmark regression gate."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("benchmark", Path(__file__).resolve().parents[1] / "Analysis/MapGenBenchmark.py")
benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(benchmark)

class BenchmarkContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def fixture(self, name, elapsed=100, ok=True, attempts=1):
        directory = self.root / name
        directory.mkdir()
        row = dict(name="sample", profile="grammar_beach", size="xl", seed=1, ok=ok, wallMs=300)
        (directory / "runs.json").write_text(json.dumps([row]), encoding="utf-8")
        data = [dict(ok=ok, elapsedMs=elapsed, reasons=[]) for _ in range(attempts)]
        suffix = ".mapgen.json" if ok else ".failure.json"
        (directory / ("sample" + suffix)).write_text(json.dumps(dict(context=dict(retry=dict(attempts=data)))), encoding="utf-8")
        return directory

    def test_budget_fails_and_writes_report(self):
        current = self.fixture("current", 201)
        self.assertEqual(benchmark.report(current, max_p95_ms=200, fail_on_regression=True), 1)
        self.assertTrue((current / "benchmark.md").exists())

    def test_failed_gate_writes_summary(self):
        current = self.fixture("current", 201)
        summary_path = self.root / "durable" / "summary.json"
        self.assertEqual(benchmark.report(current, max_p95_ms=200,
                                          fail_on_regression=True,
                                          summary_path=summary_path), 1)
        exported = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(exported["schemaVersion"], 1)
        self.assertTrue(exported["regression"]["failed"])
        self.assertEqual(exported["cases"][0]["acceptance"], True)
        self.assertEqual(exported["cases"][0]["generationMs"], 201)

    def test_summary_is_compact_and_has_stable_case_fields(self):
        current = self.fixture("current", 100)
        summary_path = self.root / "summary.json"
        benchmark.report(current, summary_path=summary_path)
        exported = json.loads(summary_path.read_text(encoding="utf-8"))
        case = exported["cases"][0]
        self.assertEqual(set(case), {"name", "inputs", "acceptance", "attempts",
                                     "generationMs", "rejectionKinds"})
        self.assertEqual(set(case["inputs"]), {"profile", "size", "seed", "runtime"})
        self.assertNotIn("stages", case)
        self.assertNotIn("wallMs", case)
        self.assertEqual(summary_path.read_text(encoding="utf-8").count("\n"), 1)

    def test_equal_budget_passes(self):
        self.assertEqual(benchmark.report(self.fixture("current", 200), max_p95_ms=200, fail_on_regression=True), 0)

    def test_slowdown_fails(self):
        self.assertEqual(benchmark.report(self.fixture("current", 126), self.fixture("before"), fail_on_regression=True), 1)

    def test_acceptance_fails_even_if_faster(self):
        self.assertEqual(benchmark.report(self.fixture("current", 20, False), self.fixture("before"), fail_on_regression=True), 1)

    def test_attempt_regression(self):
        self.assertEqual(benchmark.report(self.fixture("current", 20, attempts=2), self.fixture("before"), fail_on_regression=True), 1)

    def test_missing_timings_are_not_zero(self):
        current = self.fixture("current", None)
        self.assertIsNone(benchmark.load_runs(current)[0]["generationMs"])
        self.assertEqual(benchmark.report(current, max_p95_ms=200, fail_on_regression=True), 1)

    def test_null_failure_context_preserves_failed_case(self):
        current = self.fixture("current", 100, ok=False)
        (current / "sample.failure.json").write_text(
            json.dumps({"context": None, "failure": "native early failure"}),
            encoding="utf-8",
        )
        row = benchmark.load_runs(current)[0]
        self.assertFalse(row["ok"])
        self.assertEqual(row["attempts"], 0)
        self.assertIsNone(row["generationMs"])
        self.assertEqual(benchmark.report(current, max_p95_ms=200, fail_on_regression=True), 1)

    def test_missing_baseline_timings_fail_comparison(self):
        self.assertEqual(benchmark.report(self.fixture("current"), self.fixture("before", None), fail_on_regression=True), 1)

    def test_empty_budget_run_fails(self):
        current = self.fixture("current")
        (current / "runs.json").write_text("[]", encoding="utf-8")
        self.assertEqual(benchmark.report(current, max_p95_ms=200, fail_on_regression=True), 1)

    def test_report_only_does_not_fail(self):
        self.assertEqual(benchmark.report(self.fixture("current", 300), max_p95_ms=200), 0)

    def test_mismatched_comparison_rejected(self):
        current, before = self.fixture("current"), self.fixture("before")
        (before / "runs.json").write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            benchmark.report(current, before)

if __name__ == "__main__":
    unittest.main()
