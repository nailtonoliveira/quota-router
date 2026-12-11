"""Unit tests for the reproducible Quota Router benchmark suite."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
TASKS_PATH = BENCHMARKS_DIR / "tasks.json"
PRICING_PATH = BENCHMARKS_DIR / "pricing.json"
RUNNER_PATH = BENCHMARKS_DIR / "run_benchmark.py"
REPORT_PATH = REPO_ROOT / "docs" / "benchmarks" / "BENCHMARK-v0.1.md"


def _load_run_benchmark():
    spec = importlib.util.spec_from_file_location("run_benchmark", RUNNER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_benchmark = _load_run_benchmark()


def _run_cli(*args: str) -> str:
    proc = subprocess.run(
        [sys.executable, str(RUNNER_PATH), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


class TestBenchmarkSuite(unittest.TestCase):
    def test_tasks_json_schema_and_coverage(self) -> None:
        data = run_benchmark.load_json(TASKS_PATH)
        self.assertEqual(data["telemetry_mode"], "deterministic_modeled_simulation")
        self.assertIn("source_run", data)
        self.assertIn("commit_sha", data)
        self.assertIn("source_run", data.get("live_telemetry_guide", ""))
        self.assertIn("commit_sha", data.get("live_telemetry_guide", ""))
        tasks = data["tasks"]
        self.assertGreaterEqual(len(tasks), 10)
        self.assertEqual(len(tasks), 12)

        required_fields = {
            "id",
            "title",
            "category",
            "security_sensitive",
            "files_touched",
            "escalated",
            "phases",
        }
        seen_ids: set[str] = set()
        for task in tasks:
            self.assertTrue(required_fields.issubset(task.keys()))
            self.assertNotIn(task["id"], seen_ids)
            seen_ids.add(task["id"])
            self.assertIsInstance(task["security_sensitive"], bool)
            self.assertIsInstance(task["escalated"], bool)
            self.assertIsInstance(task["files_touched"], int)
            self.assertGreaterEqual(task["files_touched"], 0)
            for phase in run_benchmark.PHASES:
                self.assertIn(phase, task["phases"])
                counts = task["phases"][phase]
                for key in ("input", "cached_input", "output"):
                    self.assertIsInstance(counts[key], int)
                    self.assertGreaterEqual(counts[key], 0)

        self.assertGreaterEqual(sum(1 for t in tasks if t["security_sensitive"]), 2)
        self.assertGreaterEqual(sum(1 for t in tasks if t["files_touched"] > 6), 2)
        self.assertGreaterEqual(sum(1 for t in tasks if t["escalated"]), 2)

    def test_pricing_json_has_date_disclaimer_and_ordered_tiers(self) -> None:
        pricing = run_benchmark.load_json(PRICING_PATH)
        self.assertEqual(pricing["source_date"], "2026-12-09")
        self.assertIn("may change", pricing["disclaimer"].lower())
        tiers = pricing["tiers"]
        self.assertEqual(set(tiers.keys()), {"lightweight", "standard", "heavy"})
        self.assertLess(
            tiers["lightweight"]["input_per_1m_usd"],
            tiers["standard"]["input_per_1m_usd"],
        )
        self.assertLess(
            tiers["standard"]["input_per_1m_usd"],
            tiers["heavy"]["input_per_1m_usd"],
        )

    def test_cli_determinism_json_and_markdown(self) -> None:
        json_first = _run_cli("--json")
        json_second = _run_cli("--json")
        self.assertEqual(json_first, json_second)
        parsed = json.loads(json_first)
        self.assertEqual(parsed["task_count"], 12)

        md_first = _run_cli("--markdown")
        md_second = _run_cli("--markdown")
        self.assertEqual(md_first, md_second)

    def test_security_sensitive_tasks_never_downgraded(self) -> None:
        tasks_data = run_benchmark.load_json(TASKS_PATH)
        pricing_data = run_benchmark.load_json(PRICING_PATH)
        report = run_benchmark.run_benchmark(tasks_data, pricing_data)

        sec_tasks = [t for t in report["tasks"] if t["security_sensitive"]]
        self.assertGreaterEqual(len(sec_tasks), 2)
        for task in sec_tasks:
            for phase in run_benchmark.LLM_PHASES:
                self.assertEqual(task["routing"][phase], "heavy")
                self.assertEqual(task["phases"][phase]["quota_router_tier"], "heavy")
            self.assertEqual(task["active_tiers"], ["heavy"])
            self.assertEqual(task["routing"]["test_triage"], "deterministic")

    def test_security_blocklist_catches_keywords_and_avoids_false_positives(self) -> None:
        for keyword_title in (
            "Rotate auth tokens",
            "Fix crypto signature",
            "Validate payment intent",
            "Security header check",
        ):
            synthetic = {
                "title": keyword_title,
                "category": "bugfix",
                "security_sensitive": False,
                "files_touched": 1,
                "escalated": False,
            }
            routing = run_benchmark.route_task_phases(synthetic)
            for phase in run_benchmark.LLM_PHASES:
                self.assertEqual(routing[phase], "heavy")

        non_security = {
            "title": "Update catalog log formatter",
            "category": "refactor",
            "security_sensitive": False,
            "files_touched": 1,
            "escalated": False,
        }
        routing = run_benchmark.route_task_phases(non_security)
        self.assertEqual(routing["search"], "lightweight")
        self.assertEqual(routing["plan"], "standard")
        self.assertEqual(routing["edit"], "standard")
        self.assertEqual(routing["review"], "lightweight")
        self.assertEqual(routing["test_triage"], "deterministic")

    def test_routing_triggers_for_multifile_and_escalation(self) -> None:
        multifile = {
            "title": "Refactor plugin registry",
            "category": "architecture",
            "security_sensitive": False,
            "files_touched": 7,
            "escalated": False,
        }
        mf_routing = run_benchmark.route_task_phases(multifile)
        self.assertEqual(mf_routing["search"], "lightweight")
        self.assertEqual(mf_routing["plan"], "heavy")
        self.assertEqual(mf_routing["edit"], "standard")
        self.assertEqual(mf_routing["review"], "lightweight")

        multifile_security = {
            "title": "Refactor auth middleware across plugins",
            "category": "architecture",
            "security_sensitive": True,
            "files_touched": 8,
            "escalated": False,
        }
        mf_sec_routing = run_benchmark.route_task_phases(multifile_security)
        for phase in run_benchmark.LLM_PHASES:
            self.assertEqual(mf_sec_routing[phase], "heavy")
        self.assertEqual(mf_sec_routing["test_triage"], "deterministic")

        escalated = {
            "title": "Fix parser edge case",
            "category": "bugfix",
            "security_sensitive": False,
            "files_touched": 2,
            "escalated": True,
        }
        esc_routing = run_benchmark.route_task_phases(escalated)
        self.assertEqual(esc_routing["search"], "lightweight")
        self.assertEqual(esc_routing["plan"], "standard")
        self.assertEqual(esc_routing["edit"], "standard")
        self.assertEqual(esc_routing["review"], "heavy")

    def test_exact_cost_and_token_math(self) -> None:
        tasks_data = run_benchmark.load_json(TASKS_PATH)
        pricing_data = run_benchmark.load_json(PRICING_PATH)
        report = run_benchmark.run_benchmark(tasks_data, pricing_data)

        # Verify T04 (routine bugfix) exact calculation against pricing.json rates.
        t04 = next(t for t in report["tasks"] if t["id"] == "T04")
        # Baseline: all input+cached as heavy input (56700) + output (4450)
        # 56700 * 1.25 / 1e6 + 4450 * 10.0 / 1e6 = 0.070875 + 0.0445 = 0.115375
        self.assertEqual(t04["baseline"]["total_tokens"], 61150)
        self.assertAlmostEqual(t04["baseline"]["cost_usd"], 0.115375, places=6)

        # Quota Router for T04:
        # search (lightweight): 14000*0.1 + 6000*0.025 + 800*0.4 = (1400+150+320)/1e6 = 0.00187
        # plan (standard): 4500*0.3 + 4000*0.075 + 700*2.5 = (1350+300+1750)/1e6 = 0.00340
        # edit (standard): 7000*0.3 + 6500*0.075 + 1600*2.5 = (2100+487.5+4000)/1e6 = 0.0065875
        # test_triage (deterministic): 0
        # review (lightweight): 3200*0.1 + 2500*0.025 + 450*0.4 = (320+62.5+180)/1e6 = 0.0005625
        # Total QR cost = 0.01242
        self.assertEqual(t04["quota_router"]["total_tokens"], 51250)
        self.assertAlmostEqual(t04["quota_router"]["cost_usd"], 0.01242, places=6)
        self.assertGreater(t04["cost_savings_pct"], 80.0)

        # Aggregate totals match sum of task totals
        summary = report["summary"]
        self.assertEqual(
            summary["baseline_total_tokens"],
            sum(t["baseline"]["total_tokens"] for t in report["tasks"]),
        )
        self.assertEqual(
            summary["quota_router_total_tokens"],
            sum(t["quota_router"]["total_tokens"] for t in report["tasks"]),
        )
        self.assertLess(
            summary["quota_router_total_cost_usd"],
            summary["baseline_total_cost_usd"],
        )

    def test_committed_report_is_in_sync_and_contains_chart(self) -> None:
        self.assertTrue(REPORT_PATH.is_file(), f"Missing report: {REPORT_PATH}")
        committed = REPORT_PATH.read_text(encoding="utf-8")
        generated = _run_cli("--markdown")
        self.assertEqual(committed, generated)
        self.assertIn("```mermaid", committed)
        self.assertIn("xychart-beta", committed)
        self.assertIn("## Methodology", committed)
        self.assertIn("Transparency & Limitations", committed)
        self.assertIn("Deterministic Modeled Simulation", committed)
        self.assertIn("NOT Live API Telemetry", committed)
        self.assertIn("source_run", committed)
        self.assertIn("commit_sha", committed)
        self.assertIn("2026-12-09", committed)

    def test_write_report_flag_writes_exact_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = pathlib.Path(tmpdir) / "nested" / "report.md"
            _run_cli("--write-report", str(out_path))
            self.assertTrue(out_path.is_file())
            self.assertEqual(
                out_path.read_text(encoding="utf-8"),
                REPORT_PATH.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
