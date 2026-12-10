"""Automated tests for install.sh (install, --check, --uninstall, --dry-run, backups, VERSION, Python check)."""

import os
import pathlib
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"
ROOT_VERSION_FILE = REPO_ROOT / "VERSION"


def snapshot_tree(root: pathlib.Path) -> dict[str, bytes | None]:
    """Capture a deterministic snapshot of relative file/dir paths and contents under root."""
    state: dict[str, bytes | None] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        filenames.sort()
        current = pathlib.Path(dirpath)
        rel_dir = current.relative_to(root).as_posix()
        if rel_dir != ".":
            state[rel_dir + "/"] = None
        for name in filenames:
            file_path = current / name
            rel_file = file_path.relative_to(root).as_posix()
            state[rel_file] = file_path.read_bytes()
    return state


class TestInstallScript(unittest.TestCase):
    def run_installer(
        self,
        *args: str,
        home: pathlib.Path,
        script: pathlib.Path = INSTALL_SH,
        path_override: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(home)
        if path_override is not None:
            env["PATH"] = path_override
        return subprocess.run(
            ["bash", str(script), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_root_version_file_exists_and_matches_installed_destinations(self) -> None:
        self.assertTrue(ROOT_VERSION_FILE.is_file())
        expected_version = ROOT_VERSION_FILE.read_text(encoding="utf-8").strip()
        self.assertEqual(expected_version, "0.1.0")

        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            proc = self.run_installer("--all", home=home)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            installed_version_paths = [
                home / ".gemini" / "config" / "plugins" / "quota-router" / "VERSION",
                home / ".claude" / "skills" / "goat-router" / "VERSION",
                home / ".codex" / "skills" / "goat-router" / "VERSION",
                home / ".config" / "opencode" / "skills" / "goat-router" / "VERSION",
            ]
            for vpath in installed_version_paths:
                self.assertTrue(vpath.is_file(), f"Missing VERSION file: {vpath}")
                self.assertEqual(vpath.read_text(encoding="utf-8").strip(), expected_version)

    def test_full_install_check_uninstall_restores_original_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)

            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True, exist_ok=True)
            original_claude = "# Existing Claude Rules\nKeep my custom line.\n"
            claude_md.write_text(original_claude, encoding="utf-8")

            claude_hook = home / ".claude" / "hooks" / "enforce_subagent_model.py"
            claude_hook.parent.mkdir(parents=True, exist_ok=True)
            original_hook = "# user custom hook\n"
            claude_hook.write_text(original_hook, encoding="utf-8")

            codex_agents = home / ".codex" / "AGENTS.md"
            codex_agents.parent.mkdir(parents=True, exist_ok=True)
            original_codex = "# Existing Codex Rules\n"
            codex_agents.write_text(original_codex, encoding="utf-8")

            opencode_agents = home / ".config" / "opencode" / "AGENTS.md"
            opencode_agents.parent.mkdir(parents=True, exist_ok=True)
            original_opencode = "# Existing OpenCode Rules\n"
            opencode_agents.write_text(original_opencode, encoding="utf-8")

            agy_custom = home / ".gemini" / "config" / "plugins" / "quota-router" / "custom.txt"
            agy_custom.parent.mkdir(parents=True, exist_ok=True)
            agy_custom.write_text("user plugin file\n", encoding="utf-8")

            # First install creates backups and installs all adapters
            proc = self.run_installer("--all", home=home)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(pathlib.Path(str(claude_md) + ".bak").read_text(encoding="utf-8"), original_claude)
            self.assertEqual(pathlib.Path(str(codex_agents) + ".bak").read_text(encoding="utf-8"), original_codex)
            self.assertEqual(pathlib.Path(str(opencode_agents) + ".bak").read_text(encoding="utf-8"), original_opencode)
            self.assertEqual(pathlib.Path(str(claude_hook) + ".bak").read_text(encoding="utf-8"), original_hook)

            # Re-install must not clobber the original .bak backups
            proc_reinstall = self.run_installer("--all", home=home)
            self.assertEqual(proc_reinstall.returncode, 0, proc_reinstall.stderr)
            self.assertEqual(pathlib.Path(str(claude_md) + ".bak").read_text(encoding="utf-8"), original_claude)
            self.assertEqual(pathlib.Path(str(codex_agents) + ".bak").read_text(encoding="utf-8"), original_codex)
            self.assertEqual(pathlib.Path(str(opencode_agents) + ".bak").read_text(encoding="utf-8"), original_opencode)

            # --check verifies installation and version
            proc_check = self.run_installer("--check", home=home)
            self.assertEqual(proc_check.returncode, 0, proc_check.stdout + proc_check.stderr)
            self.assertIn("0.1.0", proc_check.stdout)

            # --uninstall restores backups and removes installed plugin/skill files
            proc_uninstall = self.run_installer("--uninstall", "--all", home=home)
            self.assertEqual(proc_uninstall.returncode, 0, proc_uninstall.stderr)

            self.assertEqual(claude_md.read_text(encoding="utf-8"), original_claude)
            self.assertEqual(claude_hook.read_text(encoding="utf-8"), original_hook)
            self.assertEqual(codex_agents.read_text(encoding="utf-8"), original_codex)
            self.assertEqual(opencode_agents.read_text(encoding="utf-8"), original_opencode)
            self.assertEqual(agy_custom.read_text(encoding="utf-8"), "user plugin file\n")

            self.assertFalse(pathlib.Path(str(claude_md) + ".bak").exists())
            self.assertFalse(pathlib.Path(str(codex_agents) + ".bak").exists())
            self.assertFalse(pathlib.Path(str(opencode_agents) + ".bak").exists())
            self.assertFalse(pathlib.Path(str(claude_hook) + ".bak").exists())
            self.assertFalse((home / ".claude" / "skills" / "goat-router").exists())
            self.assertFalse((home / ".codex" / "skills" / "goat-router").exists())
            self.assertFalse((home / ".config" / "opencode" / "skills" / "goat-router").exists())
            self.assertFalse((home / ".gemini" / "config" / "plugins" / "quota-router" / "VERSION").exists())

            # --check fails after uninstall
            proc_check_after = self.run_installer("--check", "--all", home=home)
            self.assertNotEqual(proc_check_after.returncode, 0)

    def test_install_and_uninstall_clean_when_no_prior_user_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            self.assertEqual(self.run_installer("--all", home=home).returncode, 0)
            self.assertEqual(self.run_installer("--all", home=home).returncode, 0)

            self.assertFalse((home / ".claude" / "CLAUDE.md.bak").exists())
            self.assertFalse((home / ".codex" / "AGENTS.md.bak").exists())
            self.assertTrue((home / ".claude" / "CLAUDE.md").is_file())

            # Add user content after install to ensure block stripping keeps user additions
            codex_agents = home / ".codex" / "AGENTS.md"
            codex_agents.write_text(
                codex_agents.read_text(encoding="utf-8") + "\n# Post-install user rule\n",
                encoding="utf-8",
            )

            proc_uninstall = self.run_installer("--uninstall", "--all", home=home)
            self.assertEqual(proc_uninstall.returncode, 0, proc_uninstall.stderr)

            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())
            self.assertFalse((home / ".config" / "opencode" / "AGENTS.md").exists())
            self.assertFalse((home / ".gemini" / "config" / "plugins" / "quota-router").exists())
            self.assertEqual(codex_agents.read_text(encoding="utf-8"), "# Post-install user rule\n")

    def test_dry_run_install_and_uninstall_do_not_modify_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True, exist_ok=True)
            claude_md.write_text("# Original\n", encoding="utf-8")

            before_install = snapshot_tree(home)
            dry_install = self.run_installer("--all", "--dry-run", home=home)
            self.assertEqual(dry_install.returncode, 0, dry_install.stderr)
            self.assertIn("[dry-run]", dry_install.stdout)
            self.assertEqual(snapshot_tree(home), before_install)

            # Perform real install, then verify --uninstall --dry-run makes zero changes
            self.assertEqual(self.run_installer("--all", home=home).returncode, 0)
            before_uninstall = snapshot_tree(home)
            dry_uninstall = self.run_installer("--uninstall", "--all", "--dry-run", home=home)
            self.assertEqual(dry_uninstall.returncode, 0, dry_uninstall.stderr)
            self.assertIn("[dry-run]", dry_uninstall.stdout)
            self.assertEqual(snapshot_tree(home), before_uninstall)
            self.assertEqual(self.run_installer("--check", home=home).returncode, 0)

    def test_re_sub_backreference_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            repo_copy = tmp_path / "repo"
            shutil.copytree(REPO_ROOT / "adapters", repo_copy / "adapters")
            shutil.copytree(REPO_ROOT / "core", repo_copy / "core")
            shutil.copy2(INSTALL_SH, repo_copy / "install.sh")
            shutil.copy2(ROOT_VERSION_FILE, repo_copy / "VERSION")

            # Inject regex backreference/escape sequences into the policy template
            template_path = repo_copy / "adapters" / "claude-code" / "CLAUDE.md"
            tricky_template = "Rule with \\1 and \\2 and \\n and \\g<0> literal backslashes.\n"
            template_path.write_text(tricky_template, encoding="utf-8")

            home = tmp_path / "home"
            claude_md = home / ".claude" / "CLAUDE.md"
            claude_md.parent.mkdir(parents=True, exist_ok=True)
            claude_md.write_text("User text \\1 \\n stays intact.\n", encoding="utf-8")

            # Run twice so the second run exercises pattern.sub(lambda _: block, ...)
            first = self.run_installer("--claude-code", home=home, script=repo_copy / "install.sh")
            self.assertEqual(first.returncode, 0, first.stderr)
            second = self.run_installer("--claude-code", home=home, script=repo_copy / "install.sh")
            self.assertEqual(second.returncode, 0, second.stderr)

            content = claude_md.read_text(encoding="utf-8")
            self.assertIn("User text \\1 \\n stays intact.", content)
            self.assertIn(tricky_template.strip(), content)

    def test_missing_root_version_created_on_install_not_on_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            repo_copy = tmp_path / "repo"
            shutil.copytree(REPO_ROOT / "adapters", repo_copy / "adapters")
            shutil.copytree(REPO_ROOT / "core", repo_copy / "core")
            shutil.copy2(INSTALL_SH, repo_copy / "install.sh")

            home = tmp_path / "home"
            dry = self.run_installer("--codex", "--dry-run", home=home, script=repo_copy / "install.sh")
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse((repo_copy / "VERSION").exists())

            real = self.run_installer("--codex", home=home, script=repo_copy / "install.sh")
            self.assertEqual(real.returncode, 0, real.stderr)
            self.assertEqual((repo_copy / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0")
            self.assertEqual(
                (home / ".codex" / "skills" / "goat-router" / "VERSION").read_text(encoding="utf-8").strip(),
                "0.1.0",
            )

    def test_python_version_validation_rejects_old_python(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = pathlib.Path(tmp)
            home = tmp_path / "home"
            home.mkdir()
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()

            fake_python = fake_bin / "python3"
            fake_python.write_text(
                "#!/usr/bin/env bash\n"
                "if [[ \"$*\" == *\"sys.stdout.write\"* ]]; then\n"
                "  printf '3.9.18'\n"
                "  exit 0\n"
                "fi\n"
                "exit 1\n",
                encoding="utf-8",
            )
            fake_python.chmod(fake_python.stat().st_mode | stat.S_IXUSR)

            path_override = f"{fake_bin}:{os.environ.get('PATH', '')}"
            proc = self.run_installer("--all", home=home, path_override=path_override)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Python 3.10+ is required", proc.stderr)
            self.assertEqual(snapshot_tree(home), {})


if __name__ == "__main__":
    unittest.main()
