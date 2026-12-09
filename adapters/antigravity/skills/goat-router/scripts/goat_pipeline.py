"""GOAT Quota-Router dynamic workflow: Search -> Plan -> Edit -> Test -> Escalate/Review."""

import json
import os
import subprocess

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


def run_shell(cmd: str, timeout: int = 180, max_chars: int = 4000) -> tuple[int, str]:
    """Execute a shell command deterministically (non-interactive CI=true) and return (returncode, tail_output)."""
    env = {**os.environ, "CI": "true"}
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout}s"

    combined = ((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")).strip()
    if len(combined) > max_chars:
        combined = "...[truncated]\n" + combined[-max_chars:]
    return proc.returncode, combined


task = str(args.get("task", "")).strip()
if not task:
    raise ValueError("args.task is required")

test_cmd = str(args.get("test_cmd", "")).strip()
scope_hint = str(args.get("scope_hint", "")).strip()
complexity = str(args.get("complexity", "auto")).strip().lower()
if complexity not in {"auto", "standard", "high"}:
    complexity = "auto"

max_flash_retries = max(0, int(args.get("max_flash_retries", 0)))
allow_edit = bool(args.get("allow_edit", True))
run_diff_review = bool(args.get("run_diff_review", True))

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
phase("Search")
scope_line = f"\nScope hint: {scope_hint}" if scope_hint else ""
search_res = await agent(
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
log(f"Search found {len(search_res['files'])} file(s); risk={search_res['estimated_risk']}")

# Phase 2: Plan (Pinned Flash worker, or Pro when high complexity/risk)
phase("Plan")
high_risk = (complexity == "high") or (
    complexity == "auto"
    and (search_res["estimated_risk"] == "high" or len(search_res["files"]) > 6)
)

worker = agent(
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
    plan_res = await agent(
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
    log("Plan created on Pro (high risk/scope)")
else:
    plan_res = await worker(
        (
            f"Create a concise, concrete implementation plan.\nTask: {task}\n\n"
            f"Search context:\n{search_json}"
        ),
        PLAN_SCHEMA,
    )
    trace["models_used"]["plan"] = "flash (pinned)"
    log("Plan created on pinned Flash worker")

if not allow_edit:
    del worker
    log("Dry-run mode (allow_edit=false): stopping after Plan")
    print(
        json.dumps(
            {
                "status": "plan_only",
                "search": search_res,
                "plan": plan_res,
                "trace": trace,
            },
            indent=2,
        )
    )
else:
    # Phase 3: Edit (same pinned Flash worker to keep warm cache)
    phase("Edit")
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
    log(f"Edit finished; changed_files={edit_res['changed_files']}")

    # Phase 4: Test (deterministic shell execution, zero LLM tokens)
    phase("Test")
    effective_test_cmd = test_cmd or edit_res.get("suggested_test_cmd", "").strip()
    rc = 0
    test_out = ""
    flash_attempts = 0

    if effective_test_cmd:
        rc, test_out = run_shell(effective_test_cmd)
        log(f"Test `{effective_test_cmd}` exited with code {rc}")

        while rc != 0 and flash_attempts < max_flash_retries:
            flash_attempts += 1
            log(f"Flash retry {flash_attempts}/{max_flash_retries}")
            edit_res = await worker(
                f"Test `{effective_test_cmd}` failed:\n{test_out}\n\nFix the failure with minimal changes.",
                EDIT_SCHEMA,
            )
            trace["changed_files"] = sorted(
                set(trace["changed_files"] + edit_res["changed_files"])
            )
            rc, test_out = run_shell(effective_test_cmd)
            log(f"Retry {flash_attempts} test exited with code {rc}")

        trace["test_passed"] = rc == 0
    else:
        log("No test_cmd provided or suggested; skipping automated test execution")

    del worker

    # Phase 5: Escalate & Review
    phase("Escalate & Review")
    _, diff_out = run_shell("git diff", timeout=30, max_chars=12000)
    fix_res = None
    review_res = None

    if effective_test_cmd and rc != 0:
        trace["escalated"] = True
        trace["models_used"]["escalate"] = "pro"
        log("Tests failed; escalating compact failure context to Pro")
        fix_res = await agent(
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
        log(f"Post-escalation test exited with code {rc}")
    elif run_diff_review and diff_out.strip():
        trace["models_used"]["review"] = "flash_lite"
        log("Running lightweight Flash-Lite sanity review on git diff")
        review_res = await agent(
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
