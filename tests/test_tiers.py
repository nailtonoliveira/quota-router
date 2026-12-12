"""Tests for centralized model tiers in core/tiers.json (Issue #18 / T9)."""

import ast
import asyncio
import importlib.util
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
TIERS_JSON_PATH = REPO_ROOT / "core" / "tiers.json"
ANTIGRAVITY_HOOK_PATH = (
    REPO_ROOT / "adapters" / "antigravity" / "scripts" / "enforce_subagent_model.py"
)
CLAUDE_CODE_HOOK_PATH = (
    REPO_ROOT / "adapters" / "claude-code" / "hooks" / "enforce_subagent_model.py"
)
GOAT_PIPELINE_PATH = (
    REPO_ROOT
    / "adapters"
    / "antigravity"
    / "skills"
    / "goat-router"
    / "scripts"
    / "goat_pipeline.py"
)
INSTALL_SH_PATH = REPO_ROOT / "install.sh"

RUNTIME_SCRIPTS = (
    ANTIGRAVITY_HOOK_PATH,
    CLAUDE_CODE_HOOK_PATH,
    GOAT_PIPELINE_PATH,
)
EXPECTED_CLIS = ("antigravity", "claude-code", "codex", "opencode")
EXPECTED_TIERS = ("lightweight", "standard", "heavy")


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_custom_tiers(path: pathlib.Path) -> dict[str, dict[str, str]]:
    custom = {
        "antigravity": {
            "lightweight": "custom-agy-lite",
            "standard": "custom-agy-std",
            "heavy": "custom-agy-heavy",
        },
        "claude-code": {
            "lightweight": "custom-cc-lite",
            "standard": "custom-cc-std",
            "heavy": "custom-cc-heavy",
        },
        "codex": {
            "lightweight": "custom-codex-lite",
            "standard": "custom-codex-std",
            "heavy": "custom-codex-heavy",
        },
        "opencode": {
            "lightweight": "custom-oc-lite",
            "standard": "custom-oc-std",
            "heavy": "custom-oc-heavy",
        },
    }
    path.write_text(json.dumps(custom, indent=2), encoding="utf-8")
    return custom


class TestCoreTiersConfig(unittest.TestCase):
    def test_tiers_json_defines_all_clis_and_tiers(self) -> None:
        self.assertTrue(TIERS_JSON_PATH.is_file(), f"Missing {TIERS_JSON_PATH}")
        data = json.loads(TIERS_JSON_PATH.read_text(encoding="utf-8"))
        self.assertIsInstance(data, dict)

        for cli in EXPECTED_CLIS:
            self.assertIn(cli, data)
            cli_map = data[cli]
            self.assertIsInstance(cli_map, dict)
            self.assertEqual(set(cli_map.keys()), set(EXPECTED_TIERS))
            for tier in EXPECTED_TIERS:
                value = cli_map[tier]
                self.assertIsInstance(value, str)
                self.assertTrue(value.strip())

    def test_no_hardcoded_model_literals_in_runtime_scripts(self) -> None:
        tiers_data = json.loads(TIERS_JSON_PATH.read_text(encoding="utf-8"))
        forbidden_models = sorted(
            {
                tiers_data[cli][tier]
                for cli in ("antigravity", "claude-code")
                for tier in EXPECTED_TIERS
            }
        )
        word_patterns = [
            (model, re.compile(rf"\b{re.escape(model)}\b", re.IGNORECASE))
            for model in forbidden_models
        ]

        for script_path in RUNTIME_SCRIPTS:
            source = script_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(script_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    for model, pattern in word_patterns:
                        self.assertIsNone(
                            pattern.search(node.value),
                            f"Found hardcoded model literal {model!r} in {script_path}:{node.lineno}: {node.value!r}",
                        )


class TestTierDiscoveryAndOverrides(unittest.TestCase):
    def test_installed_layout_discovers_sibling_and_ancestor_tiers_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)

            # Antigravity installed plugin layout: tiers.json at plugin root
            agy_dir = root / "plugins" / "quota-router"
            agy_scripts = agy_dir / "scripts"
            agy_pipeline_dir = agy_dir / "skills" / "goat-router" / "scripts"
            agy_scripts.mkdir(parents=True)
            agy_pipeline_dir.mkdir(parents=True)

            custom = _write_custom_tiers(agy_dir / "tiers.json")
            agy_hook = agy_scripts / "enforce_subagent_model.py"
            agy_pipeline = agy_pipeline_dir / "goat_pipeline.py"
            shutil.copy2(ANTIGRAVITY_HOOK_PATH, agy_hook)
            shutil.copy2(GOAT_PIPELINE_PATH, agy_pipeline)

            env = os.environ.copy()
            env.pop("QUOTA_ROUTER_TIERS_FILE", None)

            proc_agy = subprocess.run(
                [sys.executable, str(agy_hook)],
                input=json.dumps(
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
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(
                json.loads(proc_agy.stdout)["overwrite"],
                {"Model": custom["antigravity"]["standard"]},
            )

            loaded_pipeline = _load_module("installed_goat_pipeline", agy_pipeline)
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(
                    loaded_pipeline.load_tiers("antigravity"),
                    custom["antigravity"],
                )

            # Claude Code installed layout: tiers.json as sibling in ~/.claude/hooks/
            cc_hooks = root / ".claude" / "hooks"
            cc_hooks.mkdir(parents=True)
            _write_custom_tiers(cc_hooks / "tiers.json")
            cc_hook = cc_hooks / "enforce_subagent_model.py"
            shutil.copy2(CLAUDE_CODE_HOOK_PATH, cc_hook)

            proc_cc = subprocess.run(
                [sys.executable, str(cc_hook)],
                input=json.dumps(
                    {
                        "tool_name": "Agent",
                        "tool_input": {
                            "subagent_type": "Explore",
                            "description": "Find routes",
                        },
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(
                json.loads(proc_cc.stdout)["hookSpecificOutput"]["updatedInput"]["model"],
                custom["claude-code"]["lightweight"],
            )

    def test_custom_env_override_in_antigravity_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tiers_file = pathlib.Path(tmp) / "custom_tiers.json"
            custom = _write_custom_tiers(tiers_file)
            env = {**os.environ, "QUOTA_ROUTER_TIERS_FILE": str(tiers_file)}

            # Routes lightweight and standard via override
            proc_lite = subprocess.run(
                [sys.executable, str(ANTIGRAVITY_HOOK_PATH)],
                input=json.dumps(
                    {
                        "toolCall": {
                            "name": "invoke_subagent",
                            "args": {
                                "TypeName": "research",
                                "Role": "Symbol Scanner",
                            },
                        }
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(
                json.loads(proc_lite.stdout)["overwrite"],
                {"Model": custom["antigravity"]["lightweight"]},
            )

            # Respects explicit custom heavy model
            proc_heavy = subprocess.run(
                [sys.executable, str(ANTIGRAVITY_HOOK_PATH)],
                input=json.dumps(
                    {
                        "toolCall": {
                            "name": "invoke_subagent",
                            "args": {
                                "TypeName": "self",
                                "Role": "Architect",
                                "Model": custom["antigravity"]["heavy"],
                            },
                        }
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(json.loads(proc_heavy.stdout), {"decision": "allow"})

            # Fails open when override file is missing
            bad_env = {**os.environ, "QUOTA_ROUTER_TIERS_FILE": str(pathlib.Path(tmp) / "missing.json")}
            proc_missing = subprocess.run(
                [sys.executable, str(ANTIGRAVITY_HOOK_PATH)],
                input=json.dumps(
                    {
                        "toolCall": {
                            "name": "invoke_subagent",
                            "args": {
                                "TypeName": "research",
                                "Role": "Symbol Scanner",
                            },
                        }
                    }
                ),
                capture_output=True,
                text=True,
                env=bad_env,
                check=True,
            )
            self.assertEqual(json.loads(proc_missing.stdout), {"decision": "allow"})

    def test_custom_env_override_in_claude_code_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tiers_file = pathlib.Path(tmp) / "custom_tiers.json"
            custom = _write_custom_tiers(tiers_file)
            env = {**os.environ, "QUOTA_ROUTER_TIERS_FILE": str(tiers_file)}

            proc_std = subprocess.run(
                [sys.executable, str(CLAUDE_CODE_HOOK_PATH)],
                input=json.dumps(
                    {
                        "tool_name": "Task",
                        "tool_input": {
                            "subagent_type": "general-purpose",
                            "description": "Implement tests",
                        },
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(
                json.loads(proc_std.stdout)["hookSpecificOutput"]["updatedInput"]["model"],
                custom["claude-code"]["standard"],
            )

            proc_heavy = subprocess.run(
                [sys.executable, str(CLAUDE_CODE_HOOK_PATH)],
                input=json.dumps(
                    {
                        "tool_name": "Agent",
                        "tool_input": {
                            "subagent_type": "Explore",
                            "description": "Deep audit",
                            "model": custom["claude-code"]["heavy"],
                        },
                    }
                ),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            self.assertEqual(proc_heavy.stdout.strip(), "")

            # Fails open when override file is missing
            bad_env = {**os.environ, "QUOTA_ROUTER_TIERS_FILE": str(pathlib.Path(tmp) / "missing.json")}
            proc_missing = subprocess.run(
                [sys.executable, str(CLAUDE_CODE_HOOK_PATH)],
                input=json.dumps(
                    {
                        "tool_name": "Agent",
                        "tool_input": {
                            "subagent_type": "Explore",
                            "description": "Find routes",
                        },
                    }
                ),
                capture_output=True,
                text=True,
                env=bad_env,
                check=True,
            )
            self.assertEqual(proc_missing.stdout.strip(), "")

    def test_custom_env_override_in_goat_pipeline_without_reload(self) -> None:
        goat_pipeline = _load_module("goat_pipeline_tiers_test", GOAT_PIPELINE_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            tiers_file = pathlib.Path(tmp) / "custom_tiers.json"
            custom = _write_custom_tiers(tiers_file)
            expected = custom["antigravity"]

            recorded_models: list[str | None] = []

            class StubWorker:
                async def __call__(self, prompt: str, schema: dict) -> dict:
                    if schema is goat_pipeline.PLAN_SCHEMA:
                        return {
                            "steps": ["step 1"],
                            "target_files": ["a.py"],
                            "verification_notes": "ok",
                        }
                    return {
                        "changed_files": ["a.py"],
                        "summary": "edited",
                        "suggested_test_cmd": "",
                    }

            def stub_agent(prompt=None, **kwargs):
                recorded_models.append(kwargs.get("model"))
                schema = kwargs.get("schema")
                if schema is None:
                    return StubWorker()

                async def _respond() -> dict:
                    if schema is goat_pipeline.SEARCH_SCHEMA:
                        return {
                            "files": ["a.py"],
                            "key_symbols": ["fn"],
                            "summary": "found",
                            "estimated_risk": "low",
                            "risk_reason": "small",
                        }
                    if schema is goat_pipeline.FIX_SCHEMA:
                        return {
                            "root_cause": "bug",
                            "changed_files": ["a.py"],
                            "fix_summary": "fixed",
                        }
                    return {"verdict": "ok", "findings": []}

                return _respond()

            with (
                patch.dict(os.environ, {"QUOTA_ROUTER_TIERS_FILE": str(tiers_file)}),
                patch.object(goat_pipeline, "collect_git_diff", return_value="diff --git a/a.py b/a.py\n+1"),
                patch.object(
                    goat_pipeline,
                    "run_shell",
                    side_effect=[(1, "fail"), (0, "ok")],
                ),
                redirect_stdout(io.StringIO()),
            ):
                report = asyncio.run(
                    goat_pipeline.run_pipeline(
                        workflow_args={
                            "task": "Fix bug",
                            "test_cmd": "pytest -q",
                        },
                        agent_fn=stub_agent,
                        phase_fn=lambda _name: None,
                        log_fn=lambda _msg: None,
                    )
                )

            self.assertEqual(
                report["trace"]["models_used"],
                {
                    "search": expected["lightweight"],
                    "plan": f"{expected['standard']} (pinned)",
                    "edit": f"{expected['standard']} (pinned)",
                    "escalate": expected["heavy"],
                },
            )
            self.assertEqual(
                recorded_models,
                [expected["lightweight"], expected["standard"], expected["heavy"]],
            )

    def test_goat_pipeline_dynamic_exec_without_dunder_file(self) -> None:
        source = GOAT_PIPELINE_PATH.read_text(encoding="utf-8")
        namespace: dict[str, object] = {}
        exec(compile(source, str(GOAT_PIPELINE_PATH), "exec"), namespace)
        load_tiers_fn = namespace["load_tiers"]
        self.assertNotIn("__file__", namespace)

        orig_cwd = os.getcwd()
        try:
            os.chdir(REPO_ROOT)
            expected = json.loads(TIERS_JSON_PATH.read_text(encoding="utf-8"))["antigravity"]
            self.assertEqual(load_tiers_fn("antigravity"), expected)
        finally:
            os.chdir(orig_cwd)


class TestInstallerTiersHandling(unittest.TestCase):
    def _run_installer(self, *args: str, home: pathlib.Path) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(home)
        return subprocess.run(
            ["bash", str(INSTALL_SH_PATH), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_install_check_backup_and_uninstall_tiers_json(self) -> None:
        expected_bytes = TIERS_JSON_PATH.read_bytes()

        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)

            # Pre-existing Claude Code hooks/tiers.json should be backed up and restored
            claude_tiers = home / ".claude" / "hooks" / "tiers.json"
            claude_tiers.parent.mkdir(parents=True, exist_ok=True)
            original_claude_tiers = '{"claude-code": {"lightweight": "custom"}}\n'
            claude_tiers.write_text(original_claude_tiers, encoding="utf-8")

            proc_install = self._run_installer("--all", home=home)
            self.assertEqual(proc_install.returncode, 0, proc_install.stderr)

            agy_tiers = home / ".gemini" / "config" / "plugins" / "quota-router" / "tiers.json"
            self.assertTrue(agy_tiers.is_file())
            self.assertEqual(agy_tiers.read_bytes(), expected_bytes)
            self.assertEqual(claude_tiers.read_bytes(), expected_bytes)
            self.assertEqual(
                pathlib.Path(str(claude_tiers) + ".bak").read_text(encoding="utf-8"),
                original_claude_tiers,
            )

            proc_check = self._run_installer("--check", home=home)
            self.assertEqual(proc_check.returncode, 0, proc_check.stdout + proc_check.stderr)

            # Removing either tiers.json causes --check to fail
            claude_tiers.unlink()
            proc_check_missing_cc = self._run_installer("--check", "--claude-code", home=home)
            self.assertNotEqual(proc_check_missing_cc.returncode, 0)

            agy_tiers.unlink()
            proc_check_missing_agy = self._run_installer("--check", "--antigravity", home=home)
            self.assertNotEqual(proc_check_missing_agy.returncode, 0)

            # Reinstall restores tiers.json without clobbering .bak
            self.assertEqual(self._run_installer("--all", home=home).returncode, 0)
            self.assertEqual(
                pathlib.Path(str(claude_tiers) + ".bak").read_text(encoding="utf-8"),
                original_claude_tiers,
            )

            # Uninstall restores original Claude Code tiers.json and removes Antigravity tiers.json
            proc_uninstall = self._run_installer("--uninstall", "--all", home=home)
            self.assertEqual(proc_uninstall.returncode, 0, proc_uninstall.stderr)
            self.assertEqual(claude_tiers.read_text(encoding="utf-8"), original_claude_tiers)
            self.assertFalse(pathlib.Path(str(claude_tiers) + ".bak").exists())
            self.assertFalse(agy_tiers.exists())

    def test_uninstall_claude_code_preserves_unowned_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            hooks_dir = home / ".claude" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)

            user_tiers = hooks_dir / "tiers.json"
            user_hook = hooks_dir / "enforce_subagent_model.py"
            original_tiers = '{"claude-code": {"lightweight": "custom"}}\n'
            original_hook = "#!/usr/bin/env python3\n# user custom hook\n"
            user_tiers.write_text(original_tiers, encoding="utf-8")
            user_hook.write_text(original_hook, encoding="utf-8")

            proc_uninstall = self._run_installer("--uninstall", "--claude-code", home=home)
            self.assertEqual(proc_uninstall.returncode, 0, proc_uninstall.stderr)
            self.assertTrue(user_tiers.is_file())
            self.assertTrue(user_hook.is_file())
            self.assertEqual(user_tiers.read_text(encoding="utf-8"), original_tiers)
            self.assertEqual(user_hook.read_text(encoding="utf-8"), original_hook)

    def test_uninstall_claude_code_second_run_preserves_restored_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            hooks_dir = home / ".claude" / "hooks"
            hooks_dir.mkdir(parents=True, exist_ok=True)

            user_tiers = hooks_dir / "tiers.json"
            user_hook = hooks_dir / "enforce_subagent_model.py"
            original_tiers = '{"claude-code": {"lightweight": "custom"}}\n'
            original_hook = "#!/usr/bin/env python3\n# user custom hook\n"
            user_tiers.write_text(original_tiers, encoding="utf-8")
            user_hook.write_text(original_hook, encoding="utf-8")

            proc_install = self._run_installer("--claude-code", home=home)
            self.assertEqual(proc_install.returncode, 0, proc_install.stderr)
            self.assertEqual(user_tiers.read_bytes(), TIERS_JSON_PATH.read_bytes())
            self.assertEqual(user_hook.read_bytes(), CLAUDE_CODE_HOOK_PATH.read_bytes())

            proc_first_uninstall = self._run_installer("--uninstall", "--claude-code", home=home)
            self.assertEqual(proc_first_uninstall.returncode, 0, proc_first_uninstall.stderr)
            self.assertEqual(user_tiers.read_text(encoding="utf-8"), original_tiers)
            self.assertEqual(user_hook.read_text(encoding="utf-8"), original_hook)
            self.assertFalse((home / ".claude" / "skills" / "goat-router").exists())

            proc_second_uninstall = self._run_installer("--uninstall", "--claude-code", home=home)
            self.assertEqual(proc_second_uninstall.returncode, 0, proc_second_uninstall.stderr)
            self.assertTrue(user_tiers.is_file())
            self.assertTrue(user_hook.is_file())
            self.assertEqual(user_tiers.read_text(encoding="utf-8"), original_tiers)
            self.assertEqual(user_hook.read_text(encoding="utf-8"), original_hook)


if __name__ == "__main__":
    unittest.main()
