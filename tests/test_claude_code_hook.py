"""Unit tests for the Claude Code PreToolUse subagent model-routing hook."""

import json
import pathlib
import subprocess
import sys
import unittest

HOOK_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "adapters"
    / "claude-code"
    / "hooks"
    / "enforce_subagent_model.py"
)


def run_hook(payload: dict) -> dict | None:
    proc = subprocess.run(
        [sys.executable, str(HOOK_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout) if proc.stdout.strip() else None


class TestClaudeCodeHook(unittest.TestCase):
    def test_routes_explore_subagent_to_haiku(self) -> None:
        out = run_hook(
            {
                "tool_name": "Agent",
                "tool_input": {
                    "subagent_type": "Explore",
                    "description": "Find auth middleware",
                    "prompt": "Locate auth middleware files.",
                },
            }
        )
        self.assertIsNotNone(out)
        updated = out["hookSpecificOutput"]["updatedInput"]
        self.assertEqual(updated["model"], "haiku")
        self.assertEqual(updated["description"], "Find auth middleware")

    def test_routes_test_subagent_to_sonnet(self) -> None:
        out = run_hook(
            {
                "tool_name": "Task",
                "tool_input": {
                    "subagent_type": "general-purpose",
                    "description": "Implement unit tests for billing",
                },
            }
        )
        self.assertIsNotNone(out)
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], "sonnet")

    def test_respects_explicit_opus_escalation(self) -> None:
        out = run_hook(
            {
                "tool_name": "Agent",
                "tool_input": {
                    "subagent_type": "Explore",
                    "description": "Deep concurrency audit",
                    "model": "opus",
                },
            }
        )
        self.assertIsNone(out)

    def test_ignores_other_tools(self) -> None:
        out = run_hook(
            {
                "tool_name": "Bash",
                "tool_input": {"command": "pytest -q"},
            }
        )
        self.assertIsNone(out)


if __name__ == "__main__":
    unittest.main()
