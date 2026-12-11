"""Comprehensive unit tests for goat_pipeline.py (Issue #7 / T5)."""

import asyncio
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from typing import Any
from unittest.mock import MagicMock, patch

PIPELINE_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "adapters"
    / "antigravity"
    / "skills"
    / "goat-router"
    / "scripts"
    / "goat_pipeline.py"
)


def load_goat_pipeline():
    spec = importlib.util.spec_from_file_location("goat_pipeline", PIPELINE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


goat_pipeline = load_goat_pipeline()


class StubWorker:
    """Async stub representing the pinned Flash worker."""

    def __init__(self, harness: "StubAgentHarness") -> None:
        self.harness = harness

    async def __call__(self, prompt: str, schema: dict) -> dict:
        self.harness.worker_turns.append((prompt, schema))
        if schema is goat_pipeline.PLAN_SCHEMA:
            return self.harness.plan_res
        if schema is goat_pipeline.EDIT_SCHEMA:
            idx = min(self.harness.edit_index, len(self.harness.edit_responses) - 1)
            self.harness.edit_index += 1
            return self.harness.edit_responses[idx]
        raise AssertionError(f"Unexpected worker schema: {schema}")


class StubAgentHarness:
    """Configurable async stub harness for agent_fn, phase_fn, and log_fn."""

    def __init__(
        self,
        *,
        search_res: dict | None = None,
        plan_res: dict | None = None,
        edit_responses: list[dict] | None = None,
        fix_res: dict | None = None,
        review_res: dict | None = None,
    ) -> None:
        self.search_res = search_res or {
            "files": ["app.py", "tests/test_app.py"],
            "key_symbols": ["run_app"],
            "summary": "Found app entrypoint and tests",
            "estimated_risk": "low",
            "risk_reason": "Isolated two-file change",
        }
        self.plan_res = plan_res or {
            "steps": ["Update run_app", "Add unit test"],
            "target_files": ["app.py", "tests/test_app.py"],
            "verification_notes": "Run unittest",
        }
        self.edit_responses = edit_responses or [
            {
                "changed_files": ["app.py"],
                "summary": "Implemented update in app.py",
                "suggested_test_cmd": "",
            }
        ]
        self.fix_res = fix_res or {
            "root_cause": "Missing edge case guard",
            "changed_files": ["app.py", "edge.py"],
            "fix_summary": "Added edge case guard",
        }
        self.review_res = review_res or {
            "verdict": "ok",
            "findings": [],
        }

        self.edit_index = 0
        self.phases: list[str] = []
        self.logs: list[str] = []
        self.agent_calls: list[dict[str, Any]] = []
        self.worker_turns: list[tuple[str, dict]] = []

    def agent(self, prompt: str | None = None, **kwargs: Any) -> Any:
        self.agent_calls.append({"prompt": prompt, "kwargs": kwargs})
        schema = kwargs.get("schema")
        if schema is None:
            return StubWorker(self)

        async def _respond() -> dict:
            if schema is goat_pipeline.SEARCH_SCHEMA:
                return self.search_res
            if schema is goat_pipeline.PLAN_SCHEMA:
                return self.plan_res
            if schema is goat_pipeline.FIX_SCHEMA:
                return self.fix_res
            if schema is goat_pipeline.REVIEW_SCHEMA:
                return self.review_res
            raise AssertionError(f"Unexpected agent schema: {schema}")

        return _respond()

    async def run(self, workflow_args: dict[str, Any]) -> tuple[dict, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            report = await goat_pipeline.run_pipeline(
                workflow_args=workflow_args,
                agent_fn=self.agent,
                phase_fn=self.phases.append,
                log_fn=self.logs.append,
            )
        return report, buf.getvalue()


class TestGoatPipelineHelpers(unittest.TestCase):
    def test_truncate_output_combines_and_truncates(self) -> None:
        self.assertEqual(goat_pipeline._truncate_output("out", "err", 50), "out\nerr")
        truncated = goat_pipeline._truncate_output("a" * 20, "b" * 10, 12)
        self.assertEqual(truncated, "...[truncated]\na\n" + "b" * 10)
        self.assertEqual(len(truncated), len("...[truncated]\n") + 12)

    @patch.object(goat_pipeline.subprocess, "run")
    def test_run_argv_empty_and_oserror_and_env(self, mock_run: MagicMock) -> None:
        self.assertEqual(goat_pipeline.run_argv([]), (2, "Empty command"))
        self.assertEqual(goat_pipeline.run_argv([""]), (2, "Empty command"))
        mock_run.assert_not_called()

        mock_run.return_value = subprocess.CompletedProcess(
            args=["echo", "hi"], returncode=0, stdout="hi\n", stderr=""
        )
        rc, out = goat_pipeline.run_argv(["echo", "hi"], timeout=15)
        self.assertEqual((rc, out), (0, "hi"))
        _, kwargs = mock_run.call_args
        self.assertEqual(kwargs["env"]["CI"], "true")
        self.assertEqual(kwargs["timeout"], 15)
        self.assertFalse(kwargs["shell"])

        mock_run.side_effect = OSError("permission denied")
        rc, out = goat_pipeline.run_argv(["echo", "hi"])
        self.assertEqual(rc, 2)
        self.assertIn("Failed to execute command", out)

    @patch.object(goat_pipeline.subprocess, "run")
    def test_run_shell_accepts_sequence_and_string(self, mock_run: MagicMock) -> None:
        mock_run.return_value = subprocess.CompletedProcess(
            args=["pytest", "-q"], returncode=0, stdout="ok", stderr=""
        )
        rc, out = goat_pipeline.run_shell(["pytest", "-q"])
        self.assertEqual((rc, out), (0, "ok"))
        self.assertEqual(mock_run.call_args.args[0], ["pytest", "-q"])

    def test_run_pipeline_missing_primitives_raises_runtime_error(self) -> None:
        with self.assertRaises(RuntimeError):
            asyncio.run(goat_pipeline.run_pipeline(workflow_args={"task": "x"}))

    def test_run_pipeline_missing_task_raises_value_error(self) -> None:
        harness = StubAgentHarness()
        for bad_args in [{}, {"task": ""}, {"task": "   "}]:
            with self.subTest(workflow_args=bad_args):
                with self.assertRaisesRegex(ValueError, "args.task is required"):
                    asyncio.run(harness.run(bad_args))


class TestRunPipelineFlows(unittest.TestCase):
    @patch.object(
        goat_pipeline,
        "collect_git_diff",
        return_value="diff --git a/app.py b/app.py\n+x = 1",
    )
    @patch.object(goat_pipeline, "run_shell", return_value=(0, "Ran 3 tests\nOK"))
    def test_happy_path_search_plan_edit_test_review(
        self, mock_shell: MagicMock, mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, stdout_text = asyncio.run(
            harness.run(
                {
                    "task": "Add helper function",
                    "test_cmd": "python3 -m unittest discover -s tests",
                    "scope_hint": "app.py",
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["trace"]["escalated"])
        self.assertTrue(report["trace"]["test_passed"])
        self.assertEqual(report["trace"]["changed_files"], ["app.py"])
        self.assertEqual(
            report["trace"]["models_used"],
            {
                "search": "flash_lite",
                "plan": "flash (pinned)",
                "edit": "flash (pinned)",
                "review": "flash_lite",
            },
        )
        self.assertEqual(
            report["test"],
            {
                "command": "python3 -m unittest discover -s tests",
                "exit_code": 0,
                "output_tail": "Ran 3 tests\nOK",
                "reason": None,
            },
        )
        self.assertIsNone(report["escalation"])
        self.assertEqual(report["review"], {"verdict": "ok", "findings": []})
        self.assertEqual(
            harness.phases,
            ["Search", "Plan", "Edit", "Test", "Escalate & Review"],
        )
        self.assertIn("Scope hint: app.py", harness.agent_calls[0]["prompt"])
        self.assertEqual(json.loads(stdout_text), report)
        mock_shell.assert_called_once_with("python3 -m unittest discover -s tests")
        mock_collect_diff.assert_called_once_with(max_chars=12000)

    def test_high_complexity_or_risk_escalates_plan_to_pro_while_edit_stays_flash(self) -> None:
        cases = [
            ("explicit_high_complexity", "high", "low", ["a.py"]),
            ("auto_high_estimated_risk", "auto", "high", ["a.py"]),
            ("auto_more_than_6_files", "auto", "low", [f"f{i}.py" for i in range(7)]),
        ]
        for label, complexity, estimated_risk, files in cases:
            with self.subTest(case=label):
                harness = StubAgentHarness(
                    search_res={
                        "files": files,
                        "key_symbols": ["fn"],
                        "summary": "Large scope",
                        "estimated_risk": estimated_risk,
                        "risk_reason": "Complex",
                    }
                )
                with (
                    patch.object(goat_pipeline, "run_shell", return_value=(0, "ok")),
                    patch.object(goat_pipeline, "collect_git_diff", return_value=""),
                ):
                    report, _ = asyncio.run(
                        harness.run(
                            {
                                "task": "Refactor module",
                                "complexity": complexity,
                                "test_cmd": "pytest -q",
                            }
                        )
                    )

                self.assertEqual(report["status"], "passed")
                self.assertEqual(report["trace"]["models_used"]["plan"], "pro")
                self.assertEqual(report["trace"]["models_used"]["edit"], "flash (pinned)")
                pro_plan_calls = [
                    c
                    for c in harness.agent_calls
                    if c["kwargs"].get("model") == "pro"
                    and c["kwargs"].get("schema") is goat_pipeline.PLAN_SCHEMA
                ]
                self.assertEqual(len(pro_plan_calls), 1)
                self.assertEqual(len(harness.worker_turns), 1)
                self.assertIs(harness.worker_turns[0][1], goat_pipeline.EDIT_SCHEMA)
                self.assertIn("Implement this plan carefully.", harness.worker_turns[0][0])

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(goat_pipeline, "run_shell", return_value=(0, "ok"))
    def test_standard_complexity_keeps_plan_on_pinned_flash(
        self, _mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            search_res={
                "files": [f"f{i}.py" for i in range(8)],
                "key_symbols": ["fn"],
                "summary": "Many files but standard requested",
                "estimated_risk": "high",
                "risk_reason": "Many files",
            }
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Mechanical rename",
                    "complexity": "invalid-ignored",  # falls back to auto unless standard
                }
            )
        )
        self.assertEqual(report["trace"]["models_used"]["plan"], "pro")

        harness_std = StubAgentHarness(search_res=harness.search_res)
        report_std, _ = asyncio.run(
            harness_std.run(
                {
                    "task": "Mechanical rename",
                    "complexity": "standard",
                    "test_cmd": "pytest -q",
                }
            )
        )
        self.assertEqual(report_std["trace"]["models_used"]["plan"], "flash (pinned)")

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(
        goat_pipeline,
        "run_shell",
        side_effect=[(1, "AssertionError"), (0, "All tests passed")],
    )
    def test_flash_retry_succeeds_without_pro_escalation(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {"changed_files": ["a.py"], "summary": "first edit", "suggested_test_cmd": ""},
                {"changed_files": ["b.py", "a.py"], "summary": "retry fix", "suggested_test_cmd": ""},
            ]
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Fix bug",
                    "test_cmd": "pytest -q",
                    "max_flash_retries": 2,
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertFalse(report["trace"]["escalated"])
        self.assertTrue(report["trace"]["test_passed"])
        self.assertNotIn("escalate", report["trace"]["models_used"])
        self.assertEqual(report["trace"]["changed_files"], ["a.py", "b.py"])
        self.assertEqual(mock_shell.call_count, 2)
        self.assertEqual(len(harness.worker_turns), 3)  # Plan + Edit + 1 Flash retry

    @patch.object(goat_pipeline, "collect_git_diff", return_value="diff --git a/a.py b/a.py\n-1\n+2")
    @patch.object(
        goat_pipeline,
        "run_shell",
        side_effect=[
            (1, "initial failure"),
            (1, "still failing after flash retry"),
            (0, "post-escalation pass"),
        ],
    )
    def test_flash_retries_exhausted_escalates_to_pro_and_passes(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {"changed_files": ["a.py"], "summary": "edit 1", "suggested_test_cmd": ""},
                {"changed_files": ["a.py"], "summary": "flash retry", "suggested_test_cmd": ""},
            ],
            fix_res={
                "root_cause": "Off-by-one",
                "changed_files": ["c.py"],
                "fix_summary": "Fixed index",
            },
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Fix subtle bug",
                    "test_cmd": "pytest -q",
                    "max_flash_retries": 1,
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertTrue(report["trace"]["escalated"])
        self.assertTrue(report["trace"]["test_passed"])
        self.assertEqual(report["trace"]["models_used"]["escalate"], "pro")
        self.assertNotIn("review", report["trace"]["models_used"])
        self.assertIsNone(report["review"])
        self.assertEqual(report["escalation"]["root_cause"], "Off-by-one")
        self.assertEqual(report["trace"]["changed_files"], ["a.py", "c.py"])
        self.assertEqual(mock_shell.call_count, 3)

    @patch.object(goat_pipeline, "collect_git_diff", return_value="diff --git a/a.py b/a.py")
    @patch.object(
        goat_pipeline,
        "run_shell",
        side_effect=[
            (1, "initial failure"),
            (1, "retry failure"),
            (2, "post-escalation still failing"),
        ],
    )
    def test_flash_retries_exhausted_and_pro_escalation_still_fails(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {"changed_files": ["a.py"], "summary": "edit 1", "suggested_test_cmd": ""},
                {"changed_files": ["a.py"], "summary": "flash retry", "suggested_test_cmd": ""},
            ]
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Fix persistent failure",
                    "test_cmd": "pytest -q",
                    "max_flash_retries": 1,
                }
            )
        )

        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["trace"]["escalated"])
        self.assertFalse(report["trace"]["test_passed"])
        self.assertEqual(report["trace"]["models_used"]["escalate"], "pro")
        self.assertEqual(report["test"]["exit_code"], 2)
        self.assertEqual(report["test"]["output_tail"], "post-escalation still failing")
        self.assertEqual(mock_shell.call_count, 3)

    @patch.object(goat_pipeline, "collect_git_diff")
    @patch.object(goat_pipeline, "run_shell")
    def test_allow_edit_false_dry_run_stops_after_plan(
        self, mock_shell: MagicMock, mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, stdout_text = asyncio.run(
            harness.run(
                {
                    "task": "Plan only task",
                    "test_cmd": "pytest -q",
                    "allow_edit": False,
                }
            )
        )

        self.assertEqual(report["status"], "plan_only")
        self.assertEqual(harness.phases, ["Search", "Plan"])
        self.assertEqual(
            report["trace"]["models_used"],
            {"search": "flash_lite", "plan": "flash (pinned)"},
        )
        self.assertIn("search", report)
        self.assertIn("plan", report)
        self.assertNotIn("edit", report)
        self.assertNotIn("test", report)
        self.assertEqual(json.loads(stdout_text), report)
        mock_shell.assert_not_called()
        mock_collect_diff.assert_not_called()

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(
        goat_pipeline,
        "run_shell",
        side_effect=[
            (124, "Command timed out after 180s"),
            (124, "Command timed out after 180s"),
        ],
    )
    def test_command_timeout_rc_124_triggers_escalation_and_records_exit_code(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Fix hanging test",
                    "test_cmd": "pytest -q",
                    "max_flash_retries": 0,
                }
            )
        )

        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["trace"]["escalated"])
        self.assertFalse(report["trace"]["test_passed"])
        self.assertEqual(report["trace"]["models_used"]["escalate"], "pro")
        self.assertEqual(report["test"]["exit_code"], 124)
        self.assertIn("timed out", report["test"]["output_tail"])
        escalate_calls = [
            c
            for c in harness.agent_calls
            if c["kwargs"].get("schema") is goat_pipeline.FIX_SCHEMA
        ]
        self.assertEqual(len(escalate_calls), 1)
        self.assertIn("(exit 124)", escalate_calls[0]["prompt"])
        self.assertEqual(mock_shell.call_count, 2)

    @patch.object(goat_pipeline, "collect_git_diff", return_value="diff --git a/x b/x\n+1")
    @patch.object(goat_pipeline, "run_shell", return_value=(0, "ok"))
    def test_run_diff_review_false_skips_review(
        self, _mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Skip review flag",
                    "test_cmd": "pytest -q",
                    "run_diff_review": False,
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertIsNone(report["review"])
        self.assertNotIn("review", report["trace"]["models_used"])

    @patch.object(goat_pipeline, "collect_git_diff", return_value="   \n")
    @patch.object(goat_pipeline, "run_shell", return_value=(0, "ok"))
    def test_empty_diff_skips_review(
        self, _mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "No diff produced",
                    "test_cmd": "pytest -q",
                    "run_diff_review": True,
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertIsNone(report["review"])
        self.assertNotIn("review", report["trace"]["models_used"])

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(goat_pipeline, "run_shell", return_value=(0, "2 passed"))
    def test_allow_suggested_test_cmd_valid_runner_executes_test(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {
                    "changed_files": ["app.py"],
                    "summary": "edited",
                    "suggested_test_cmd": "pytest -q tests/test_app.py",
                }
            ]
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Use valid suggested test cmd",
                    "allow_suggested_test_cmd": True,
                }
            )
        )

        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["test"]["command"], "pytest -q tests/test_app.py")
        self.assertEqual(report["test"]["exit_code"], 0)
        self.assertIsNone(report["test"]["reason"])
        self.assertTrue(report["trace"]["test_passed"])
        mock_shell.assert_called_once_with("pytest -q tests/test_app.py")

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(goat_pipeline, "run_shell")
    def test_allow_suggested_test_cmd_invalid_runner_logs_warning_and_skips(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        for bad_cmd in ["bash -c 'pytest'", "pytest && whoami"]:
            with self.subTest(suggested_test_cmd=bad_cmd):
                harness = StubAgentHarness(
                    edit_responses=[
                        {
                            "changed_files": ["app.py"],
                            "summary": "edited",
                            "suggested_test_cmd": bad_cmd,
                        }
                    ]
                )
                report, _ = asyncio.run(
                    harness.run(
                        {
                            "task": "Reject invalid suggested test cmd",
                            "allow_suggested_test_cmd": True,
                        }
                    )
                )

                self.assertEqual(report["status"], "unverified")
                self.assertEqual(report["test"]["command"], "")
                self.assertIsNone(report["test"]["exit_code"])
                self.assertIn("Rejected LLM-suggested test command", report["test"]["reason"])
                self.assertIsNone(report["trace"]["test_passed"])
                self.assertTrue(
                    any("Rejected LLM-suggested test command" in msg for msg in harness.logs),
                    f"Expected rejection warning in {harness.logs}",
                )
                mock_shell.assert_not_called()

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(goat_pipeline, "run_shell")
    def test_empty_test_cmd_without_suggestion_reports_unverified(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {
                    "changed_files": ["app.py"],
                    "summary": "edited",
                    "suggested_test_cmd": "",
                }
            ]
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Edit without any test command",
                }
            )
        )

        self.assertEqual(report["status"], "unverified")
        self.assertIsNone(report["trace"]["test_passed"])
        self.assertEqual(report["test"]["command"], "")
        self.assertIsNone(report["test"]["exit_code"])
        self.assertTrue(report["test"]["reason"])
        self.assertEqual(report["test"]["reason"], "No test_cmd provided")
        mock_shell.assert_not_called()

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(goat_pipeline, "run_shell")
    def test_blocked_suggested_test_cmd_reports_unverified_with_opt_in_reason(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness(
            edit_responses=[
                {
                    "changed_files": ["app.py"],
                    "summary": "edited",
                    "suggested_test_cmd": "pytest -q tests/test_app.py",
                }
            ]
        )
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Edit with blocked suggestion",
                    "allow_suggested_test_cmd": False,
                }
            )
        )

        self.assertEqual(report["status"], "unverified")
        self.assertIsNone(report["trace"]["test_passed"])
        self.assertEqual(report["test"]["command"], "")
        self.assertIsNone(report["test"]["exit_code"])
        self.assertIn("allow_suggested_test_cmd is False", report["test"]["reason"])
        mock_shell.assert_not_called()

    @patch.object(goat_pipeline, "collect_git_diff", return_value="")
    @patch.object(
        goat_pipeline,
        "run_shell",
        return_value=(127, "Command not found: missing-runner"),
    )
    def test_missing_test_executable_rc_127_reports_unverified(
        self, mock_shell: MagicMock, _mock_collect_diff: MagicMock
    ) -> None:
        harness = StubAgentHarness()
        report, _ = asyncio.run(
            harness.run(
                {
                    "task": "Run missing test executable",
                    "test_cmd": "missing-runner -q",
                    "max_flash_retries": 1,
                }
            )
        )

        self.assertEqual(report["status"], "unverified")
        self.assertIsNone(report["trace"]["test_passed"])
        self.assertEqual(report["test"]["command"], "missing-runner -q")
        self.assertEqual(report["test"]["exit_code"], 127)
        self.assertIsNotNone(report["test"]["reason"])
        self.assertIn("Command not found: missing-runner", report["test"]["reason"])
        self.assertEqual(mock_shell.call_count, 3)


class TestCollectGitDiff(unittest.TestCase):
    @staticmethod
    def _sanitized_git_env() -> dict[str, str]:
        env = os.environ.copy()
        for var in goat_pipeline.GIT_ENV_OVERRIDES:
            env.pop(var, None)
        return env

    def _init_temp_repo(self, repo_dir: pathlib.Path) -> None:
        git_env = self._sanitized_git_env()
        for cmd in (
            ["git", "init"],
            ["git", "config", "user.name", "Test User"],
            ["git", "config", "user.email", "test@example.com"],
        ):
            subprocess.run(
                cmd, cwd=repo_dir, env=git_env, check=True, capture_output=True, text=True
            )

        (repo_dir / ".gitignore").write_text("*.log\n", encoding="utf-8")
        (repo_dir / "tracked.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", ".gitignore", "tracked.py"],
            cwd=repo_dir,
            env=git_env,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["git", "commit", "-m", "initial commit"],
            cwd=repo_dir,
            env=git_env,
            check=True,
            capture_output=True,
            text=True,
        )

    def test_collect_git_diff_includes_tracked_and_untracked_without_mutating_index(
        self,
    ) -> None:
        git_env = self._sanitized_git_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "tracked.py").write_text("x = 2\n", encoding="utf-8")
            (repo_dir / "new_module.py").write_text(
                "def greet() -> str:\n    return 'hi'\n", encoding="utf-8"
            )
            (repo_dir / "ignored.log").write_text("ignore me\n", encoding="utf-8")

            diff = goat_pipeline.collect_git_diff(cwd=str(repo_dir))

            self.assertIn("diff --git a/tracked.py b/tracked.py", diff)
            self.assertIn("+x = 2", diff)
            self.assertIn("--- /dev/null", diff)
            self.assertIn("+++ b/new_module.py", diff)
            self.assertIn("+def greet() -> str:", diff)
            self.assertNotIn("ignored.log", diff)

            cached = subprocess.run(
                ["git", "diff", "--cached"],
                cwd=repo_dir,
                env=git_env,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(cached.stdout, "")

            status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=repo_dir,
                env=git_env,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("?? new_module.py", status.stdout.splitlines())

    def test_collect_git_diff_skips_binary_untracked_files_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "blob.bin").write_bytes(b"\x00\xff\xfe\x80binary")
            (repo_dir / "notes.txt").write_text("hello\n", encoding="utf-8")

            diff = goat_pipeline.collect_git_diff(cwd=str(repo_dir))

            self.assertIn("+++ b/notes.txt", diff)
            self.assertIn("+hello", diff)
            self.assertNotIn("blob.bin", diff)

    def test_collect_git_diff_respects_max_chars_budget(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "big.txt").write_text("x" * 500 + "\n", encoding="utf-8")

            self.assertEqual(goat_pipeline.collect_git_diff(max_chars=0, cwd=str(repo_dir)), "")
            truncated = goat_pipeline.collect_git_diff(max_chars=120, cwd=str(repo_dir))
            self.assertTrue(truncated.startswith("...[truncated]\n"))
            self.assertEqual(len(truncated), len("...[truncated]\n") + 120)

    def test_collect_git_diff_untracked_symlink_does_not_leak_target_content(self) -> None:
        with (
            tempfile.TemporaryDirectory() as repo_tmpdir,
            tempfile.TemporaryDirectory() as outside_tmpdir,
        ):
            repo_dir = pathlib.Path(repo_tmpdir)
            self._init_temp_repo(repo_dir)

            secret_file = pathlib.Path(outside_tmpdir) / "private.txt"
            secret_file.write_text("TOP_SECRET_OUTSIDE_REPO\n", encoding="utf-8")
            (repo_dir / "leak_link").symlink_to(secret_file)

            diff = goat_pipeline.collect_git_diff(cwd=str(repo_dir))

            self.assertNotIn("TOP_SECRET_OUTSIDE_REPO", diff)
            self.assertIn("new file mode 120000", diff)
            self.assertIn("+++ b/leak_link", diff)
            self.assertIn(f"+{secret_file}", diff)

    def test_collect_git_diff_includes_spaces_and_non_ascii_untracked_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "café notes.txt").write_text("bonjour\n", encoding="utf-8")

            diff = goat_pipeline.collect_git_diff(cwd=str(repo_dir))

            self.assertIn("+++ b/café notes.txt", diff)
            self.assertIn("+bonjour", diff)

    def test_collect_git_diff_large_untracked_file_bounded_read_and_budget_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "a_large.txt").write_text(("a" * 99 + "\n") * 25000, encoding="utf-8")
            (repo_dir / "z_later.txt").write_text("LATER_FILE_SHOULD_NOT_BE_READ\n", encoding="utf-8")

            truncated = goat_pipeline.collect_git_diff(max_chars=300, cwd=str(repo_dir))

            self.assertTrue(truncated.startswith("...[truncated]\n"))
            self.assertEqual(len(truncated), len("...[truncated]\n") + 300)
            self.assertNotIn("LATER_FILE_SHOULD_NOT_BE_READ", truncated)
            self.assertNotIn("z_later.txt", truncated)

    def test_collect_git_diff_ls_files_not_truncated_by_many_binary_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)

            (repo_dir / "a_small.txt").write_text("hi\n", encoding="utf-8")
            for idx in range(25):
                (repo_dir / f"z_binary_artifact_{idx:02d}.bin").write_bytes(b"\x00\xff")

            diff = goat_pipeline.collect_git_diff(max_chars=150, cwd=str(repo_dir))

            self.assertIn("+++ b/a_small.txt", diff)
            self.assertIn("+hi", diff)

    def test_collect_git_diff_explicit_cwd_ignores_inherited_git_dir(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmp_a,
            tempfile.TemporaryDirectory() as tmp_b,
        ):
            repo_a = pathlib.Path(tmp_a)
            repo_b = pathlib.Path(tmp_b)
            self._init_temp_repo(repo_a)
            self._init_temp_repo(repo_b)

            (repo_a / "a_only.txt").write_text("from repo a\n", encoding="utf-8")
            (repo_b / "tracked.py").write_text("x = 2\n", encoding="utf-8")
            (repo_b / "b_only.txt").write_text("from repo b\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {
                    "GIT_DIR": str(repo_a / ".git"),
                    "GIT_WORK_TREE": str(repo_a),
                },
            ):
                diff = goat_pipeline.collect_git_diff(cwd=str(repo_b))

            self.assertIn("+x = 2", diff)
            self.assertIn("+++ b/b_only.txt", diff)
            self.assertIn("+from repo b", diff)
            self.assertNotIn("a_only.txt", diff)

    def test_phase5_review_and_pro_escalation_receive_untracked_file_diff(self) -> None:
        git_env = self._sanitized_git_env()
        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = pathlib.Path(tmpdir)
            self._init_temp_repo(repo_dir)
            (repo_dir / "untracked_fix.py").write_text("VALUE = 42\n", encoding="utf-8")

            orig_cwd = os.getcwd()
            with patch.dict(os.environ, git_env, clear=True):
                os.chdir(repo_dir)
                try:
                    review_harness = StubAgentHarness()
                    with patch.object(goat_pipeline, "run_shell", return_value=(0, "ok")):
                        review_report, _ = asyncio.run(
                            review_harness.run({"task": "Add constant", "test_cmd": "pytest -q"})
                        )
                    self.assertEqual(review_report["status"], "passed")
                    review_calls = [
                        c
                        for c in review_harness.agent_calls
                        if c["kwargs"].get("schema") is goat_pipeline.REVIEW_SCHEMA
                    ]
                    self.assertEqual(len(review_calls), 1)
                    self.assertIn("--- /dev/null", review_calls[0]["prompt"])
                    self.assertIn("+++ b/untracked_fix.py", review_calls[0]["prompt"])
                    self.assertIn("+VALUE = 42", review_calls[0]["prompt"])

                    esc_harness = StubAgentHarness()
                    with patch.object(
                        goat_pipeline,
                        "run_shell",
                        side_effect=[(1, "AssertionError"), (0, "passed")],
                    ):
                        esc_report, _ = asyncio.run(
                            esc_harness.run({"task": "Fix failure", "test_cmd": "pytest -q"})
                        )
                    self.assertTrue(esc_report["trace"]["escalated"])
                    fix_calls = [
                        c
                        for c in esc_harness.agent_calls
                        if c["kwargs"].get("schema") is goat_pipeline.FIX_SCHEMA
                    ]
                    self.assertEqual(len(fix_calls), 1)
                    self.assertIn("--- /dev/null", fix_calls[0]["prompt"])
                    self.assertIn("+++ b/untracked_fix.py", fix_calls[0]["prompt"])
                    self.assertIn("+VALUE = 42", fix_calls[0]["prompt"])
                finally:
                    os.chdir(orig_cwd)

            status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=repo_dir,
                env=git_env,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("?? untracked_fix.py", status.stdout.splitlines())


if __name__ == "__main__":
    unittest.main()
