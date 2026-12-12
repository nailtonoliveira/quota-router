"""GOAT Quota-Router dynamic workflow: Search -> Plan -> Edit -> Test -> Escalate/Review."""

import asyncio
import json
import os
import pathlib
import re
import shlex
import subprocess
from collections.abc import Sequence

SEARCH_SCHEMA = {
    "type": "object",
    "properties": {
        "files": {"type": "array", "items": {"type": "string"}},
        "key_symbols": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
        "estimated_risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "risk_reason": {"type": "string"},
    },
    "required": ["files", "key_symbols", "summary", "estimated_risk", "risk_reason"],
}

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {"type": "array", "items": {"type": "string"}},
        "target_files": {"type": "array", "items": {"type": "string"}},
        "verification_notes": {"type": "string"},
    },
    "required": ["steps", "target_files", "verification_notes"],
}

EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "changed_files": {"type": "array", "items": {"type": "string"}},
        "summary": {"type": "string"},
        "suggested_test_cmd": {"type": "string"},
    },
    "required": ["changed_files", "summary", "suggested_test_cmd"],
}

FIX_SCHEMA = {
    "type": "object",
    "properties": {
        "root_cause": {"type": "string"},
        "changed_files": {"type": "array", "items": {"type": "string"}},
        "fix_summary": {"type": "string"},
    },
    "required": ["root_cause", "changed_files", "fix_summary"],
}

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["ok", "issues_found"]},
        "findings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "findings"],
}


ALLOWED_SUGGESTED_RUNNERS: tuple[tuple[str, ...], ...] = (
    ("pytest",),
    ("python3", "-m", "unittest"),
    ("npm", "test"),
    ("vitest", "--run"),
    ("go", "test"),
    ("cargo", "test"),
)

# Per-runner flag rules for LLM-suggested test commands:
# - dangerous: flags that execute arbitrary binaries, shells, plugins, or config overrides
# - allowed: safe read-only/filtering/formatting flags permitted after the runner prefix
# - short_boolean: single-letter flags that may be bundled (e.g. -vv, -qx)
# - normalize_double_dash: Go's flag package treats --flag identically to -flag
RUNNER_FLAG_RULES: dict[tuple[str, ...], dict[str, object]] = {
    ("pytest",): {
        "dangerous": {
            "-c", "--config", "-o", "--override-ini", "-p", "--rootdir",
            "--confcutdir", "--import-mode", "--basetemp", "--pyargs", "--",
        },
        "allowed": {
            "-q", "--quiet", "-v", "--verbose", "-k", "-x", "--exitfirst",
            "-s", "--capture", "--tb", "--maxfail", "-m", "-r", "--lf",
            "--last-failed", "--ff", "--failed-first", "--no-header",
            "--no-summary", "--color", "--durations",
        },
        "short_boolean": {"q", "v", "x", "s"},
        "normalize_double_dash": False,
    },
    ("python3", "-m", "unittest"): {
        "dangerous": {"--"},
        "allowed": {
            "-v", "-f", "-b", "-c", "-k", "-s", "-t", "-p",
            "--verbose", "--failfast", "--catch", "--locals", "--buffer",
        },
        "short_boolean": {"v", "f", "b", "c"},
        "normalize_double_dash": False,
    },
    ("npm", "test"): {
        "dangerous": {
            "--script-shell", "--userconfig", "--globalconfig",
            "--prefix", "--cache", "--",
        },
        "allowed": {"-s", "--silent", "-q", "--quiet"},
        "short_boolean": {"s", "q"},
        "normalize_double_dash": False,
    },
    ("vitest", "--run"): {
        "dangerous": {
            "--config", "-c", "--root", "-r", "--setupFiles",
            "--globalSetup", "--environment", "--pool", "--poolOptions",
            "--browser", "--",
        },
        "allowed": {
            "-t", "--testNamePattern", "--silent", "--bail",
            "--passWithNoTests", "--no-color",
        },
        "short_boolean": set(),
        "normalize_double_dash": False,
    },
    ("go", "test"): {
        "dangerous": {"-exec", "-toolexec", "-overlay", "--"},
        "allowed": {
            "-v", "-run", "-skip", "-count", "-race", "-short",
            "-timeout", "-failfast", "-parallel", "-cpu", "-bench",
            "-benchtime", "-benchmem", "-cover", "-json", "-p", "-tags",
        },
        "short_boolean": set(),
        "normalize_double_dash": True,
    },
    ("cargo", "test"): {
        "dangerous": {"--config", "--manifest-path", "--target-dir", "-Z", "--"},
        "allowed": {
            "-q", "--quiet", "-v", "--verbose", "--lib", "--bins",
            "--tests", "--doc", "--workspace", "--all-targets",
            "--no-fail-fast", "--no-run", "--test", "-p", "--package",
            "--nocapture", "--exact", "--ignored", "--include-ignored",
            "--test-threads", "--skip",
        },
        "short_boolean": {"q", "v"},
        "normalize_double_dash": False,
    },
}

DISALLOWED_SHELL_TOKENS: tuple[str, ...] = (
    "&&",
    "||",
    "$(",
    "${",
    ";",
    "&",
    "|",
    "`",
    ">",
    "<",
    "\n",
    "\r",
    "\x00",
)


GIT_ENV_OVERRIDES: tuple[str, ...] = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


def _truncate_output(stdout: str | None, stderr: str | None, max_chars: int | None) -> str:
    if max_chars is None:
        return (stdout or "") + ("\n" + stderr if stderr else "")
    combined = ((stdout or "") + ("\n" + stderr if stderr else "")).strip()
    combined = redact_secrets(combined)
    if len(combined) > max_chars:
        combined = "...[truncated]\n" + combined[-max_chars:]
    return combined


_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE),
        "Bearer [REDACTED]",
    ),
    (
        re.compile(r"(?<![A-Za-z0-9_])xox[baprs]-[A-Za-z0-9\-]{10,}"),
        "[REDACTED]",
    ),
    (
        re.compile(r"(?<![A-Za-z0-9_])sk[_-][A-Za-z0-9_\-]{12,}"),
        "[REDACTED]",
    ),
    (
        re.compile(
            r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})"
        ),
        "[REDACTED]",
    ),
    (
        re.compile(r"(?<![A-Za-z0-9_])AIza[0-9A-Za-z_\-]{20,}"),
        "[REDACTED]",
    ),
    (
        re.compile(r"(?<![A-Za-z0-9_])AKIA[0-9A-Z]{16}"),
        "[REDACTED]",
    ),
)


def redact_secrets(text: str) -> str:
    """Redact common API keys, bearer tokens, and PEM private keys from text."""
    if not text:
        return text
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def run_argv(
    argv: Sequence[str],
    timeout: int = 180,
    max_chars: int | None = 4000,
    cwd: str | None = None,
) -> tuple[int, str]:
    """Execute an argv command without a shell (CI=true) and return (returncode, tail_output)."""
    args_list = [str(part) for part in argv]
    if not args_list or not args_list[0]:
        return 2, "Empty command"

    env = {**os.environ, "CI": "true"}
    if cwd is not None:
        for var in GIT_ENV_OVERRIDES:
            env.pop(var, None)
    try:
        proc = subprocess.run(
            args_list,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout}s"
    except FileNotFoundError:
        return 127, f"Command not found: {args_list[0]}"
    except (ValueError, OSError) as exc:
        return 2, f"Failed to execute command: {exc}"

    return proc.returncode, _truncate_output(proc.stdout, proc.stderr, max_chars)


def _has_path_traversal(value: str) -> bool:
    """Return True if value contains a '..' path segment (allows Go './...')."""
    normalized = value.replace("\\", "/")
    return any(segment == ".." for segment in normalized.split("/"))


def _find_unsupported_shell_syntax(cmd: str) -> str | None:
    """Detect unquoted shell operators or command substitution outside single quotes."""
    if "\x00" in cmd:
        return "\\x00"

    in_single = False
    in_double = False
    i = 0
    length = len(cmd)

    while i < length:
        ch = cmd[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue

        if in_double:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_double = False
            elif ch == "`":
                return "`"
            elif cmd.startswith("$(", i):
                return "$("
            i += 1
            continue

        if ch == "\\":
            i += 2
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch in ("\n", "\r"):
            return repr(ch)
        elif ch == "`":
            return "`"
        elif cmd.startswith("$(", i):
            return "$("
        elif cmd.startswith("&&", i):
            return "&&"
        elif cmd.startswith("||", i):
            return "||"
        elif cmd.startswith(">>", i):
            return ">>"
        elif cmd.startswith("<<", i):
            return "<<"
        elif ch in (";", "|", ">", "<", "&"):
            return ch
        i += 1

    return None


def validate_explicit_test_cmd(cmd: str) -> list[str]:
    """Validate an explicit command string for single-command shell=False execution."""
    if not isinstance(cmd, str) or not cmd.strip():
        raise ValueError("Empty command")

    bad_op = _find_unsupported_shell_syntax(cmd)
    if bad_op is not None:
        raise ValueError(
            f"Unsupported shell operator {bad_op!r} in test_cmd: shell=False runs a single "
            "command only; use an explicit script for multi-step commands"
        )

    try:
        argv = shlex.split(cmd)
    except ValueError as exc:
        raise ValueError(f"Invalid command syntax: {exc}") from exc

    if not argv or not argv[0]:
        raise ValueError("Empty command")
    return argv


def _format_untracked_file_diff(
    rel_path: str, base_dir: pathlib.Path, max_chars: int = 12000
) -> str | None:
    """Format a UTF-8 untracked file or symlink as a unified diff snippet safely."""
    file_path = base_dir / rel_path
    try:
        if file_path.is_symlink():
            target = os.readlink(file_path)
            return "\n".join(
                [
                    f"diff --git a/{rel_path} b/{rel_path}",
                    "new file mode 120000",
                    "--- /dev/null",
                    f"+++ b/{rel_path}",
                    "@@ -0,0 +1 @@",
                    f"+{target}",
                ]
            )
        if not file_path.is_file():
            return None
        max_bytes = min(max(max_chars * 4, 4096), 1024 * 1024)
        with file_path.open("rb") as fh:
            raw = fh.read(max_bytes + 1)
    except OSError:
        return None

    truncated = len(raw) > max_bytes
    if truncated:
        raw = raw[:max_bytes]
    if b"\x00" in raw:
        return None

    text: str | None = None
    trim_limit = 3 if truncated else 0
    for trim in range(trim_limit + 1):
        candidate = raw if trim == 0 else raw[:-trim]
        try:
            text = candidate.decode("utf-8")
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return None

    lines = [
        f"diff --git a/{rel_path} b/{rel_path}",
        "new file mode 100644",
        "--- /dev/null",
        f"+++ b/{rel_path}",
    ]
    text_lines = text.splitlines()
    if text_lines:
        lines.append(f"@@ -0,0 +1,{len(text_lines)} @@")
        lines.extend(f"+{line}" for line in text_lines)
    return "\n".join(lines)


def collect_git_diff(max_chars: int = 12000, cwd: str | None = None) -> str:
    """Collect tracked git diff plus unified diff snippets for untracked non-ignored files."""
    if max_chars <= 0:
        return ""

    sections: list[str] = []
    used_chars = 0
    diff_rc, tracked_diff = run_argv(["git", "diff"], timeout=30, max_chars=max_chars, cwd=cwd)
    if diff_rc == 0 and tracked_diff.strip():
        sections.append(tracked_diff)
        used_chars += len(tracked_diff)

    if used_chars < max_chars:
        ls_rc, untracked_out = run_argv(
            ["git", "ls-files", "-z", "--others", "--exclude-standard"],
            timeout=30,
            max_chars=None,
            cwd=cwd,
        )
        if ls_rc == 0 and untracked_out:
            base_dir = pathlib.Path(cwd) if cwd is not None else pathlib.Path.cwd()
            for rel_path in untracked_out.split("\x00"):
                if not rel_path:
                    continue
                if used_chars >= max_chars:
                    break
                remaining_chars = max_chars - used_chars
                snippet = _format_untracked_file_diff(
                    rel_path, base_dir, max_chars=remaining_chars
                )
                if snippet:
                    if sections:
                        used_chars += 2
                    sections.append(snippet)
                    used_chars += len(snippet)

    if not sections:
        return ""
    return _truncate_output("\n\n".join(sections), None, max_chars)


def _is_launch_failure(rc: int, output: str) -> bool:
    """Return True if run_shell/run_argv failed before launching a child process."""
    if rc == 127:
        return output.startswith("Command not found: ")
    if rc == 2:
        return output == "Empty command" or output.startswith(
            (
                "Failed to execute command: ",
                "Invalid command syntax: ",
                "Unsupported shell operator ",
            )
        )
    return False


def run_shell(
    cmd: str | Sequence[str],
    timeout: int = 180,
    max_chars: int = 4000,
) -> tuple[int, str]:
    """Execute a command string or argv sequence with shell=False and return (returncode, tail_output)."""
    if isinstance(cmd, str):
        try:
            argv = validate_explicit_test_cmd(cmd)
        except ValueError as exc:
            return 2, str(exc)
    else:
        argv = list(cmd)
    return run_argv(argv, timeout=timeout, max_chars=max_chars)


def _validate_runner_arg(runner: tuple[str, ...], arg: str) -> None:
    """Validate a single argument following an allowlisted suggested runner prefix."""
    if _has_path_traversal(arg):
        raise ValueError(f"Path traversal '..' is not allowed in suggested test command: {arg!r}")

    if not arg.startswith("-"):
        return

    rules = RUNNER_FLAG_RULES[runner]
    dangerous: set[str] = rules["dangerous"]  # type: ignore[assignment]
    allowed: set[str] = rules["allowed"]  # type: ignore[assignment]
    short_boolean: set[str] = rules["short_boolean"]  # type: ignore[assignment]
    normalize_double_dash: bool = bool(rules["normalize_double_dash"])

    head, sep, val = arg.partition("=")
    if sep and _has_path_traversal(val):
        raise ValueError(f"Path traversal '..' is not allowed in suggested test command: {arg!r}")

    if arg == "--":
        raise ValueError(f"Flag '--' is not allowed for suggested runner {' '.join(runner)!r}")

    normalized_head = head
    if normalize_double_dash and head.startswith("--"):
        normalized_head = "-" + head[2:]

    if normalized_head in dangerous or head in dangerous:
        raise ValueError(
            f"Disallowed flag {head!r} for suggested runner {' '.join(runner)!r}"
        )

    if normalized_head in allowed:
        return

    # Catch attached short-flag forms like -cevil.ini, -Zunstable, or bundled -qc.
    if head.startswith("-") and not head.startswith("--") and len(head) > 2:
        short_prefix = head[:2]
        if short_prefix in dangerous:
            raise ValueError(
                f"Disallowed flag {short_prefix!r} in {arg!r} for suggested runner {' '.join(runner)!r}"
            )
        if not sep and short_boolean and all(ch in short_boolean for ch in head[1:]):
            return

    raise ValueError(
        f"Unsupported or unknown flag {head!r} for suggested runner {' '.join(runner)!r}"
    )


def validate_suggested_test_cmd(cmd: str) -> list[str]:
    """Validate an LLM-suggested test command against shell metacharacters, allowlist, and flags."""
    if not isinstance(cmd, str) or not cmd.strip():
        raise ValueError("Suggested test command must be a non-empty string")

    for token in DISALLOWED_SHELL_TOKENS:
        if token in cmd:
            raise ValueError(f"Disallowed shell metacharacter in suggested test command: {token!r}")

    try:
        argv = shlex.split(cmd)
    except ValueError as exc:
        raise ValueError(f"Invalid suggested test command syntax: {exc}") from exc

    if not argv:
        raise ValueError("Suggested test command is empty after parsing")

    tokens = tuple(argv)
    matched_prefix = next(
        (prefix for prefix in ALLOWED_SUGGESTED_RUNNERS if tokens[: len(prefix)] == prefix),
        None,
    )
    if matched_prefix is None:
        raise ValueError(f"Suggested test runner is not in allowlist: {argv[0]!r}")

    for arg in argv[len(matched_prefix) :]:
        _validate_runner_arg(matched_prefix, arg)

    return argv


def resolve_test_cmd(
    test_cmd: str,
    suggested_test_cmd: str = "",
    allow_suggested_test_cmd: bool = False,
) -> tuple[str, str | None]:
    """Choose the test command to run, preferring explicit test_cmd and gating LLM suggestions."""
    explicit = test_cmd.strip() if isinstance(test_cmd, str) else ""
    if explicit:
        validate_explicit_test_cmd(explicit)
        return explicit, None

    suggested = suggested_test_cmd.strip() if isinstance(suggested_test_cmd, str) else ""
    if not suggested:
        return "", None

    if allow_suggested_test_cmd is not True:
        return (
            "",
            "Ignoring LLM-suggested test command because allow_suggested_test_cmd is False",
        )

    try:
        validate_suggested_test_cmd(suggested)
    except ValueError as exc:
        return "", f"Rejected LLM-suggested test command ({exc})"

    return suggested, None


REQUIRED_TIERS = ("lightweight", "standard", "heavy")


def _find_tiers_file(start_dir: pathlib.Path) -> pathlib.Path:
    env_path = os.environ.get("QUOTA_ROUTER_TIERS_FILE", "").strip()
    if env_path:
        path = pathlib.Path(env_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"QUOTA_ROUTER_TIERS_FILE not found: {path}")
        return path

    for directory in (start_dir, *start_dir.parents):
        for candidate in (directory / "tiers.json", directory / "core" / "tiers.json"):
            if candidate.is_file():
                return candidate

    raise FileNotFoundError(f"Could not locate tiers.json from {start_dir}")


def load_tiers(cli: str = "antigravity") -> dict[str, str]:
    """Load and validate CLI model tier mappings from tiers.json."""
    script_file = globals().get("__file__")
    start_dir = (
        pathlib.Path(script_file).resolve().parent
        if script_file
        else pathlib.Path.cwd().resolve()
    )
    tiers_path = _find_tiers_file(start_dir)
    data = json.loads(tiers_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {tiers_path}")

    cli_tiers = data.get(cli)
    if not isinstance(cli_tiers, dict):
        raise ValueError(f"Missing tier mapping for CLI {cli!r} in {tiers_path}")

    resolved: dict[str, str] = {}
    for tier in REQUIRED_TIERS:
        value = cli_tiers.get(tier)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing or invalid {tier!r} tier for {cli!r} in {tiers_path}")
        resolved[tier] = value.strip()
    return resolved


async def run_pipeline(
    workflow_args: dict | None = None,
    agent_fn=None,
    phase_fn=None,
    log_fn=None,
) -> dict:
    """Run the GOAT Search -> Plan -> Edit -> Test -> Escalate/Review pipeline."""
    cfg = globals().get("args", {}) if workflow_args is None else workflow_args
    agent_callable = globals().get("agent") if agent_fn is None else agent_fn
    phase_callable = globals().get("phase") if phase_fn is None else phase_fn
    log_callable = globals().get("log") if log_fn is None else log_fn
    if agent_callable is None or phase_callable is None or log_callable is None:
        raise RuntimeError("Workflow primitives (agent, phase, log) are not available")

    task = str(cfg.get("task", "")).strip()
    if not task:
        raise ValueError("args.task is required")

    test_cmd = str(cfg.get("test_cmd", "")).strip()
    if test_cmd:
        validate_explicit_test_cmd(test_cmd)
    allow_suggested_test_cmd = cfg.get("allow_suggested_test_cmd", False) is True
    scope_hint = str(cfg.get("scope_hint", "")).strip()
    complexity = str(cfg.get("complexity", "auto")).strip().lower()
    if complexity not in {"auto", "standard", "high"}:
        complexity = "auto"

    max_flash_retries = max(0, int(cfg.get("max_flash_retries", 0)))
    allow_edit = bool(cfg.get("allow_edit", True))
    run_diff_review = bool(cfg.get("run_diff_review", True))

    tiers = load_tiers("antigravity")
    lightweight_model = tiers["lightweight"]
    standard_model = tiers["standard"]
    heavy_model = tiers["heavy"]

    trace = {
        "models_used": {},
        "escalated": False,
        "test_passed": None,
        "changed_files": [],
    }

    work_dir = os.getcwd()
    workdir_guard = (
        f"\nWorking directory: {work_dir}\n"
        "IMPORTANT: All file reads, edits, and git commands MUST target this exact "
        "working directory (do not touch sibling repos or other worktrees)."
    )
    no_bg_guard = (
        "Never run watch-mode or long-running commands (e.g. `vitest` without `--run`, "
        "`npm test` in watch mode, dev servers) and never leave any background tasks running "
        "before calling finish."
    )

    # Phase 1: Search (lightweight tier, read-only)
    phase_callable("Search")
    scope_line = f"\nScope hint: {scope_hint}" if scope_hint else ""
    search_res = await agent_callable(
        (
            f"Explore the workspace for this task and return only relevant files, symbols, "
            f"a concise summary, and risk estimate.\n"
            f"Read-only exploration ONLY: do NOT run test suites, builds, linters, or dev servers. "
            f"{no_bg_guard}{workdir_guard}\nTask: {task}{scope_line}"
        ),
        type_name="research",
        model=lightweight_model,
        role=f"Codebase Search ({lightweight_model})",
        schema=SEARCH_SCHEMA,
    )
    trace["models_used"]["search"] = lightweight_model
    log_callable(f"Search found {len(search_res['files'])} file(s); risk={search_res['estimated_risk']}")

    # Phase 2: Plan (Pinned standard worker, or heavy when high complexity/risk)
    phase_callable("Plan")
    high_risk = (complexity == "high") or (
        complexity == "auto"
        and (search_res["estimated_risk"] == "high" or len(search_res["files"]) > 6)
    )

    worker = agent_callable(
        (
            "You are a focused software engineer. Produce minimal, clean, well-tested edits "
            "without duplicating logic or making unrelated changes. "
            f"The pipeline runs automated tests in Phase 4 — do not leave test runners open. "
            f"{no_bg_guard}{workdir_guard}"
        ),
        role=f"Pinned Worker ({standard_model})",
        model=standard_model,
    )

    search_json = json.dumps(search_res, indent=2)
    if high_risk:
        plan_res = await agent_callable(
            (
                f"Create a concise, concrete implementation plan.{workdir_guard}\n"
                f"Task: {task}\n\n"
                f"Search context:\n{search_json}"
            ),
            model=heavy_model,
            role=f"Architect Planner ({heavy_model})",
            schema=PLAN_SCHEMA,
        )
        trace["models_used"]["plan"] = heavy_model
        log_callable(f"Plan created on {heavy_model} (high risk/scope)")
    else:
        plan_res = await worker(
            (
                f"Create a concise, concrete implementation plan.\nTask: {task}\n\n"
                f"Search context:\n{search_json}"
            ),
            PLAN_SCHEMA,
        )
        trace["models_used"]["plan"] = f"{standard_model} (pinned)"
        log_callable(f"Plan created on pinned {standard_model} worker")

    if not allow_edit:
        del worker
        log_callable("Dry-run mode (allow_edit=false): stopping after Plan")
        dry_run_report = {
            "status": "plan_only",
            "search": search_res,
            "plan": plan_res,
            "trace": trace,
        }
        print(json.dumps(dry_run_report, indent=2))
        return dry_run_report

    # Phase 3: Edit (same pinned standard worker to keep warm cache)
    phase_callable("Edit")
    plan_json = json.dumps(plan_res, indent=2)
    if high_risk:
        edit_prompt = (
            f"Implement this plan carefully.\nTask: {task}\n\n"
            f"Search context:\n{search_json}\n\nPlan:\n{plan_json}"
        )
    else:
        edit_prompt = (
            f"Implement the plan you just produced for: {task}\n\n"
            f"Make minimal, clean changes and report changed_files."
        )

    edit_res = await worker(edit_prompt, EDIT_SCHEMA)
    trace["models_used"]["edit"] = f"{standard_model} (pinned)"
    trace["changed_files"] = edit_res["changed_files"]
    log_callable(f"Edit finished; changed_files={edit_res['changed_files']}")

    # Phase 4: Test (deterministic shell-free execution, zero LLM tokens)
    phase_callable("Test")
    effective_test_cmd, test_cmd_notice = resolve_test_cmd(
        test_cmd,
        edit_res.get("suggested_test_cmd", ""),
        allow_suggested_test_cmd=allow_suggested_test_cmd,
    )
    if test_cmd_notice:
        log_callable(test_cmd_notice)

    rc = 0
    test_out = ""
    test_launched = False
    standard_attempts = 0

    def _execute_test_attempt() -> tuple[int, str, bool]:
        attempt_rc, raw_out = run_shell(effective_test_cmd)
        attempt_out = redact_secrets(raw_out)
        return attempt_rc, attempt_out, not _is_launch_failure(attempt_rc, raw_out)

    if effective_test_cmd:
        rc, test_out, launched = _execute_test_attempt()
        test_launched = test_launched or launched
        log_callable(f"Test `{effective_test_cmd}` exited with code {rc}")

        while rc != 0 and standard_attempts < max_flash_retries:
            standard_attempts += 1
            log_callable(f"{standard_model} retry {standard_attempts}/{max_flash_retries}")
            edit_res = await worker(
                f"Test `{effective_test_cmd}` failed:\n{test_out}\n\nFix the failure with minimal changes.",
                EDIT_SCHEMA,
            )
            trace["changed_files"] = sorted(
                set(trace["changed_files"] + edit_res["changed_files"])
            )
            rc, test_out, launched = _execute_test_attempt()
            test_launched = test_launched or launched
            log_callable(f"Retry {standard_attempts} test exited with code {rc}")

        trace["test_passed"] = (rc == 0) if test_launched else None
    else:
        log_callable("No test_cmd provided or allowed; skipping automated test execution")

    del worker

    # Phase 5: Escalate & Review
    phase_callable("Escalate & Review")
    diff_out = redact_secrets(collect_git_diff(max_chars=12000))
    fix_res = None
    review_res = None

    if effective_test_cmd and rc != 0:
        trace["escalated"] = True
        trace["models_used"]["escalate"] = heavy_model
        log_callable(f"Tests failed; escalating compact failure context to {heavy_model}")
        fix_res = await agent_callable(
            (
                f"Tests failed after {standard_model} edits. Diagnose the root cause and fix it. "
                f"{no_bg_guard}{workdir_guard}\n\n"
                f"Task: {task}\n\n"
                f"Plan:\n{plan_json}\n\n"
                f"Edit summary: {edit_res['summary']}\n\n"
                f"Test command: {effective_test_cmd} (exit {rc})\n"
                f"Test output:\n{test_out}\n\n"
                f"Git diff:\n{diff_out or '(empty)'}"
            ),
            model=heavy_model,
            role=f"Escalated Debugger ({heavy_model})",
            schema=FIX_SCHEMA,
        )
        trace["changed_files"] = sorted(
            set(trace["changed_files"] + fix_res["changed_files"])
        )
        rc, test_out, launched = _execute_test_attempt()
        test_launched = test_launched or launched
        trace["test_passed"] = (rc == 0) if test_launched else None
        log_callable(f"Post-escalation test exited with code {rc}")
    elif run_diff_review and diff_out.strip():
        trace["models_used"]["review"] = lightweight_model
        log_callable(f"Running lightweight {lightweight_model} sanity review on git diff")
        test_status_note = (
            "tests already passed in Phase 4"
            if effective_test_cmd
            else "no automated tests were run in Phase 4"
        )
        review_res = await agent_callable(
            (
                f"Review this git diff against the task for obvious bugs, regressions, "
                f"or missing edge cases. Be concise.\n"
                f"Static diff review ONLY: do NOT run any shell commands, tests, builds, or linters "
                f"({test_status_note}). {no_bg_guard}{workdir_guard}\n\n"
                f"Task: {task}\n\nDiff:\n{diff_out}"
            ),
            type_name="research",
            model=lightweight_model,
            role=f"Diff Sanity Review ({lightweight_model})",
            schema=REVIEW_SCHEMA,
        )

    if not effective_test_cmd or not test_launched:
        final_status = "unverified"
    elif rc == 0:
        final_status = "passed"
    else:
        final_status = "failed"

    if not effective_test_cmd:
        test_reason = test_cmd_notice or "No test_cmd provided"
    elif not test_launched:
        test_reason = test_out or "Test command failed to launch"
    else:
        test_reason = None

    final_report = {
        "status": final_status,
        "search": search_res,
        "plan": plan_res,
        "edit": edit_res,
        "test": {
            "command": effective_test_cmd,
            "exit_code": rc if effective_test_cmd else None,
            "output_tail": test_out,
            "reason": test_reason,
        },
        "escalation": fix_res,
        "review": review_res,
        "trace": trace,
    }
    print(json.dumps(final_report, indent=2))
    return final_report


if "args" in globals() and "agent" in globals() and "phase" in globals() and "log" in globals():
    try:
        _running_loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(run_pipeline())
    else:
        _running_loop.create_task(run_pipeline())
