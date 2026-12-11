"""Unit tests for the Antigravity PreToolUse subagent model-routing hook."""

import json
import pathlib
import subprocess
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK_PATH = (
    REPO_ROOT
    / "adapters"
    / "antigravity"
    / "scripts"
    / "enforce_subagent_model.py"
)
TIERS = json.loads((REPO_ROOT / "core" / "tiers.json").read_text(encoding="utf-8"))[
    "antigravity"
]
LIGHTWEIGHT = TIERS["lightweight"]
STANDARD = TIERS["standard"]
HEAVY = TIERS["heavy"]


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
        self.assertEqual(out["overwrite"], {"Model": STANDARD})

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
        self.assertEqual(out["overwrite"], {"Model": LIGHTWEIGHT})

    def test_respects_explicit_pro_escalation(self) -> None:
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "self",
                        "Role": "Security Auditor",
                        "Model": HEAVY,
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

    def test_substring_false_positives_do_not_trigger_downgrade(self) -> None:
        for role in (
            "Catalog Manager",
            "Login Flow Designer",
            "Dialog Coordinator",
            "Docker Architect",
            "Latest Release Planner",
        ):
            with self.subTest(role=role):
                out = run_hook(
                    {
                        "toolCall": {
                            "name": "invoke_subagent",
                            "args": {
                                "TypeName": "self",
                                "Role": role,
                                "Model": "inherit",
                            },
                        }
                    }
                )
                self.assertEqual(out, {"decision": "allow"})

        # "catalog" / "login" / "docker" / "latest" inside research role should route to flash, not flash_lite.
        out = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "research",
                        "Role": "Catalog Login Docker Latest",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out["decision"], "allow")
        self.assertEqual(out["overwrite"], {"Model": STANDARD})

    def test_security_blocklist_never_downgraded(self) -> None:
        cases = [
            ("research", "Codebase Explorer", "Review security posture and scan logs"),
            ("research", "Log Scanner", "Audit user permissions"),
            ("research", "Symbol Lookup", "Explore auth middleware"),
            ("self", "Crypto Explorer", "Scan key storage"),
            ("research", "Log Analyzer", "Verify payment webhook handling"),
            ("research", "Codebase Explorer", "Inspect authentication and payments flows"),
        ]
        for type_name, role, prompt in cases:
            with self.subTest(type_name=type_name, role=role, prompt=prompt):
                out = run_hook(
                    {
                        "toolCall": {
                            "name": "invoke_subagent",
                            "args": {
                                "TypeName": type_name,
                                "Role": role,
                                "Prompt": prompt,
                                "Model": "inherit",
                            },
                        }
                    }
                )
                self.assertEqual(out, {"decision": "allow"})

    def test_legitimate_whole_word_matches_route_as_expected(self) -> None:
        out_lite = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "self",
                        "Role": "Scan logs",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out_lite["overwrite"], {"Model": LIGHTWEIGHT})

        out_flash = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "self",
                        "Role": "Explore codebase",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out_flash["overwrite"], {"Model": STANDARD})

        out_author = run_hook(
            {
                "toolCall": {
                    "name": "invoke_subagent",
                    "args": {
                        "TypeName": "research",
                        "Role": "Author Docs",
                        "Model": "inherit",
                    },
                }
            }
        )
        self.assertEqual(out_author["overwrite"], {"Model": STANDARD})


if __name__ == "__main__":
    unittest.main()
