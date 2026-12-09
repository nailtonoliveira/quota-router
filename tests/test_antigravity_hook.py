"""Unit tests for the Antigravity PreToolUse subagent model-routing hook."""

import json
import pathlib
import subprocess
import sys
import unittest

HOOK_PATH = (
    pathlib.Path(__file__).resolve().parents[1]
    / "adapters"
    / "antigravity"
    / "scripts"
    / "enforce_subagent_model.py"
)


def run_hook(payload: dict) -> dict:
    proc = subprocess.run(
        [sys.executable, str(HOOK_PATH)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


class TestAntigravityHook(unittest.TestCase):
    def test_downgrades_research_inherit_to_flash(self) -> None:
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "research",
                        "Role": "Codebase Explorer",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out["decision"], "allow")
        self.assertEqual(out["overwrite"], {"Model": "flash"})

    def test_downgrades_scanner_research_to_flash_lite(self) -> None:
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "research",
                        "Role": "Symbol Scanner",
                    },
                }
            }
        )
        self.assertEqual(out["decision"], "allow")
        self.assertEqual(out["overwrite"], {"Model": "flash_lite"})

    def test_respects_explicit_pro_escalation(self) -> None:
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "self",
                        "Role": "Security Auditor",
                        "Model": "pro",
                    },
                }
            }
        )
        self.assertEqual(out, {"decision": "allow"})

    def test_leaves_unmatched_non_research_role_alone(self) -> None:
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "self",
                        "Role": "Architecture Designer",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out, {"decision": "allow"})


if __name__ == "__main__":
    unittest.main()
