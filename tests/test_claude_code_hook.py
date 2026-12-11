"""Unit tests for the Claude Code PreToolUse subagent model-routing hook."""

import json
import pathlib
import subprocess
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK_PATH = (
    REPO_ROOT
    / "adapters"
    / "claude-code"
    / "hooks"
    / "enforce_subagent_model.py"
)
TIERS = json.loads((REPO_ROOT / "core" / "tiers.json").read_text(encoding="utf-8"))[
    "claude-code"
]
LIGHTWEIGHT = TIERS["lightweight"]
STANDARD = TIERS["standard"]
HEAVY = TIERS["heavy"]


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
                    "description": "Find API routes",
                    "prompt": "Locate API route files.",
                },
            }
        )
        self.assertIsNotNone(out)
        updated = out["hookSpecificOutput"]["updatedInput"]
        self.assertEqual(updated["model"], LIGHTWEIGHT)
        self.assertEqual(updated["description"], "Find API routes")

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
        self.assertEqual(out["hookSpecificOutput"]["updatedInput"]["model"], STANDARD)

    def test_respects_explicit_opus_escalation(self) -> None:
        out = run_hook(
            {
                "tool_name": "Agent",
                "tool_input": {
                    "subagent_type": "Explore",
                    "description": "Deep concurrency audit",
                    "model": HEAVY,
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

    def test_substring_false_positives_do_not_trigger_downgrade(self) -> None:
        for description in (
            "Build product catalog",
            "Design login flow",
            "Refactor dialog component",
            "Update docker image",
            "Fetch latest schema",
        ):
            with self.subTest(description=description):
                out = run_hook(
                    {
                        "tool_name": "Agent",
                        "tool_input": {
                            "subagent_type": "general-purpose",
                            "description": description,
                        },
                    }
                )
                self.assertIsNone(out)

    def test_security_blocklist_never_downgraded(self) -> None:
        cases = [
            ("Explore", "Explore codebase", "Check security configuration"),
            ("Explore", "Scan logs", "Perform audit of access rules"),
            ("general-purpose", "Find auth middleware", "Locate auth middleware files."),
            ("Explore", "Search files", "Inspect crypto key rotation"),
            ("general-purpose", "Scan logs for errors", "Debug payment checkout failure"),
            ("Explore", "Explore codebase", "Review authentication and payments"),
        ]
        for subagent_type, description, prompt in cases:
            with self.subTest(subagent_type=subagent_type, description=description, prompt=prompt):
                out = run_hook(
                    {
                        "tool_name": "Agent",
                        "tool_input": {
                            "subagent_type": subagent_type,
                            "description": description,
                            "prompt": prompt,
                        },
                    }
                )
                self.assertIsNone(out)

    def test_legitimate_whole_word_matches_route_as_expected(self) -> None:
        out_scan_logs = run_hook(
            {
                "tool_name": "Agent",
                "tool_input": {
                    "subagent_type": "general-purpose",
                    "description": "Scan logs for warnings",
                },
            }
        )
        self.assertIsNotNone(out_scan_logs)
        self.assertEqual(
            out_scan_logs["hookSpecificOutput"]["updatedInput"]["model"],
            LIGHTWEIGHT,
        )

        out_explore = run_hook(
            {
                "tool_name": "Task",
                "tool_input": {
                    "subagent_type": "general-purpose",
                    "description": "Explore codebase layout",
                },
            }
        )
        self.assertIsNotNone(out_explore)
        self.assertEqual(
            out_explore["hookSpecificOutput"]["updatedInput"]["model"],
            LIGHTWEIGHT,
        )

        out_author = run_hook(
            {
                "tool_name": "Agent",
                "tool_input": {
                    "subagent_type": "Explore",
                    "description": "Find author metadata",
                },
            }
        )
        self.assertIsNotNone(out_author)
        self.assertEqual(
            out_author["hookSpecificOutput"]["updatedInput"]["model"],
            LIGHTWEIGHT,
        )


if __name__ == "__main__":
    unittest.main()
