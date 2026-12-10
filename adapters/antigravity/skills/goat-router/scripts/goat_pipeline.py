"""GOAT Quota-Router dynamic workflow: Search -> Plan -> Edit -> Test -> Escalate/Review."""

import asyncio
import json
import os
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
    ("python", "-m", "unittest"),
    ("npm", "test"),
    ("vitest",),
    ("go", "test"),
    ("cargo", "test"),
)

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


def _truncate_output(stdout: str | None, stderr: str | None, max_chars: int) -> str:
    combined = ((stdout or "") + ("\n" + stderr if stderr else "")).strip()
    if len(combined) > max_chars:
        combined = "...[truncated]\n" + combined[-max_chars:]
    return combined


def run_argv(
    argv: Sequence[str],
    timeout: int = 180,
    max_chars: int = 4000,
) -> tuple[int, str]:
    """Execute an argv command without a shell (CI=true) and return (returncode, tail_output)."""
    args_list = [str(part) for part in argv]
    if not args_list or not args_list[0]:
        return 2, "Empty command"

    env = {**os.environ, "CI": "true"}
    try:
        proc = subprocess.run(
            args_list,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout}s"
    except FileNotFoundError:
        return 127, f"Command not found: {args_list[0]}"
    except (ValueError, OSError) as exc:
        return 2, f"Failed to execute command: {exc}"

    return proc.returncode, _truncate_output(proc.stdout, proc.stderr, max_chars)


def run_shell(
    cmd: str | Sequence[str],
    timeout: int = 180,
    max_chars: int = 4000,
) -> tuple[int, str]:
    """Execute a command string or argv sequence with shell=False and return (returncode, tail_output)."""
    if isinstance(cmd, str):
        try:
            argv = shlex.split(cmd)
        except ValueError as exc:
            return 2, f"Invalid command syntax: {exc}"
    else:
        argv = list(cmd)
    return run_argv(argv, timeout=timeout, max_chars=max_chars)


def validate_suggested_test_cmd(cmd: str) -> list[str]:
    """Validate an LLM-suggested test command against shell metacharacters and the runner allowlist."""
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
    if not any(tokens[: len(prefix)] == prefix for prefix in ALLOWED_SUGGESTED_RUNNERS):
        raise ValueError(f"Suggested test runner is not in allowlist: {argv[0]!r}")

    return argv


def resolve_test_cmd(
    test_cmd: str,
    suggested_test_cmd: str = "",
    allow_suggested_test_cmd: bool = False,
) -> tuple[str, str | None]:
    """Choose the test command to run, preferring explicit test_cmd and gating LLM suggestions."""
    explicit = test_cmd.strip() if isinstance(test_cmd, str) else ""
    if explicit:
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
    allow_suggested_test_cmd = cfg.get("allow_suggested_test_cmd", False) is True
    scope_hint = str(cfg.get("scope_hint", "")).strip()
    complexity = str(cfg.get("complexity", "auto")).strip().lower()
    if complexity not in {"auto", "standard", "high"}:
        complexity = "auto"

    max_flash_retries = max(0, int(cfg.get("max_flash_retries", 0)))
    allow_edit = bool(cfg.get("allow_edit", True))
    run_diff_review = bool(cfg.get("run_diff_review", True))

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

    # Phase 1: Search (Flash-Lite, read-only)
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
        model="flash_lite",
        role="Codebase Search (Flash-Lite)",
        schema=SEARCH_SCHEMA,
    )
    trace["models_used"]["search"] = "flash_lite"
    log_callable(f"Search found {len(search_res['files'])} file(s); risk={search_res['estimated_risk']}")

    # Phase 2: Plan (Pinned Flash worker, or Pro when high complexity/risk)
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
        role="Pinned Worker (Flash)",
        model="flash",
    )

    search_json = json.dumps(search_res, indent=2)
    if high_risk:
        plan_res = await agent_callable(
            (
                f"Create a concise, concrete implementation plan.{workdir_guard}\n"
                f"Task: {task}\n\n"
                f"Search context:\n{search_json}"
            ),
            model="pro",
            role="Architect Planner (Pro)",
            schema=PLAN_SCHEMA,
        )
        trace["models_used"]["plan"] = "pro"
        log_callable("Plan created on Pro (high risk/scope)")
    else:
        plan_res = await worker(
            (
                f"Create a concise, concrete implementation plan.\nTask: {task}\n\n"
                f"Search context:\n{search_json}"
            ),
            PLAN_SCHEMA,
        )
        trace["models_used"]["plan"] = "flash (pinned)"
        log_callable("Plan created on pinned Flash worker")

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

    # Phase 3: Edit (same pinned Flash worker to keep warm cache)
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
    trace["models_used"]["edit"] = "flash (pinned)"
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
    flash_attempts = 0

    if effective_test_cmd:
        rc, test_out = run_shell(effective_test_cmd)
        log_callable(f"Test `{effective_test_cmd}` exited with code {rc}")

        while rc != 0 and flash_attempts < max_flash_retries:
            flash_attempts += 1
            log_callable(f"Flash retry {flash_attempts}/{max_flash_retries}")
            edit_res = await worker(
                f"Test `{effective_test_cmd}` failed:\n{test_out}\n\nFix the failure with minimal changes.",
                EDIT_SCHEMA,
            )
            trace["changed_files"] = sorted(
                set(trace["changed_files"] + edit_res["changed_files"])
            )
            rc, test_out = run_shell(effective_test_cmd)
            log_callable(f"Retry {flash_attempts} test exited with code {rc}")

        trace["test_passed"] = rc == 0
    else:
        log_callable("No test_cmd provided or allowed; skipping automated test execution")

    del worker

    # Phase 5: Escalate & Review
    phase_callable("Escalate & Review")
    _, diff_out = run_argv(["git", "diff"], timeout=30, max_chars=12000)
    fix_res = None
    review_res = None

    if effective_test_cmd and rc != 0:
        trace["escalated"] = True
        trace["models_used"]["escalate"] = "pro"
        log_callable("Tests failed; escalating compact failure context to Pro")
        fix_res = await agent_callable(
            (
                f"Tests failed after Flash edits. Diagnose the root cause and fix it. "
                f"{no_bg_guard}{workdir_guard}\n\n"
                f"Task: {task}\n\n"
                f"Plan:\n{plan_json}\n\n"
                f"Edit summary: {edit_res['summary']}\n\n"
                f"Test command: {effective_test_cmd} (exit {rc})\n"
                f"Test output:\n{test_out}\n\n"
                f"Git diff:\n{diff_out or '(empty)'}"
            ),
            model="pro",
            role="Escalated Debugger (Pro)",
            schema=FIX_SCHEMA,
        )
        trace["changed_files"] = sorted(
            set(trace["changed_files"] + fix_res["changed_files"])
        )
        rc, test_out = run_shell(effective_test_cmd)
        trace["test_passed"] = rc == 0
        log_callable(f"Post-escalation test exited with code {rc}")
    elif run_diff_review and diff_out.strip():
        trace["models_used"]["review"] = "flash_lite"
        log_callable("Running lightweight Flash-Lite sanity review on git diff")
        review_res = await agent_callable(
            (
                f"Review this git diff against the task for obvious bugs, regressions, "
                f"or missing edge cases. Be concise.\n"
                f"Static diff review ONLY: do NOT run any shell commands, tests, builds, or linters "
                f"(tests already passed in Phase 4). {no_bg_guard}{workdir_guard}\n\n"
                f"Task: {task}\n\nDiff:\n{diff_out}"
            ),
            type_name="research",
            model="flash_lite",
            role="Diff Sanity Review (Flash-Lite)",
            schema=REVIEW_SCHEMA,
        )

    final_status = "passed" if (not effective_test_cmd or rc == 0) else "failed"
    final_report = {
        "status": final_status,
        "search": search_res,
        "plan": plan_res,
        "edit": edit_res,
        "test": {
            "command": effective_test_cmd,
            "exit_code": rc if effective_test_cmd else None,
            "output_tail": test_out,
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
