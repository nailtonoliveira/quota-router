---
name: goat-router
description: >-
  Use this skill for multi-step coding, refactoring, or debugging tasks
  (Search -> Plan -> Edit -> Test -> Review) to save Gemini session quota via a
  staged run_workflow pipeline that uses flash_lite for search, a pinned flash
  worker for planning and editing, deterministic zero-LLM test execution, and
  escalates to pro only on failure or high risk.
---

# GOAT Router Pipeline (`run_workflow`)

Run a cost-optimized, cache-pinned multi-stage pipeline instead of burning main-session `pro` tokens on exploration, routine edits, and test loops.

## When to Use vs. Skip
- **Use** for multi-step feature implementation, refactoring across files, or bug fixes where a test/build/lint command can verify the change.
- **Skip** for trivial 1–2 line edits, simple questions, or pure exploration (use a `flash` / `flash_lite` `research` subagent directly).

## How to Run

Call `run_workflow` with:
- **`ScriptPath`**: `{{PLUGIN_DIR}}/skills/goat-router/scripts/goat_pipeline.py`
- **`Description`**: Short 4–8 word summary of the task.
- **`Args`**: JSON object matching the parameters below:

| Field | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `task` | `string` | *(required)* | Clear goal, constraints, and acceptance criteria. |
| `test_cmd` | `string` | `""` | Explicit single test command run with `shell=False` (`shlex.split`) and zero LLM tokens (e.g., `"pytest -q"`, `"npm test"`, `"go test ./..."`). Unquoted shell operators (`&&`, `||`, `;`, `\|`, `>`, `<`, `&`) are rejected; use an explicit script for multi-step commands. Preferred over LLM suggestions. |
| `allow_suggested_test_cmd` | `boolean` | `false` | **Opt-in (disabled by default):** execute the Edit agent's `suggested_test_cmd` when `test_cmd` is empty. Only allowlisted runners (`pytest`, `python3 -m unittest`, `npm test`, `vitest --run`, `go test`, `cargo test`) without shell metacharacters, dangerous runner flags, or `..` path traversal are permitted. |
| `scope_hint` | `string` | `""` | Optional directories, files, or symbols to focus Search. |
| `complexity` | `string` | `"auto"` | `"auto"` (starts Plan+Edit on `flash`, uses `pro` for Plan if Search flags `high` risk or >6 files), `"standard"` (always starts on `flash`), or `"high"` (`pro` Plan + `flash` Edit). |
| `max_flash_retries` | `integer` | `0` | Cheap `flash` fix retries after a test failure before escalating to `pro` (`0` escalates to `pro` on first failure). |
| `allow_edit` | `boolean` | `true` | Set `false` for a Search + Plan dry-run without editing files. |
| `run_diff_review` | `boolean` | `true` | Runs a `flash_lite` sanity review of `git diff` when tests pass and diff is non-empty. |

> **Security Warning (`allow_suggested_test_cmd` & `test_cmd`):**
> - Prefer providing an explicit `test_cmd` rather than enabling `allow_suggested_test_cmd`. LLM-suggested commands come from untrusted model output; even with runner allowlisting, flag filtering, and path-traversal checks, only set `allow_suggested_test_cmd: true` in trusted repositories where executing project test files is safe.
> - `test_cmd` executes a **single command** directly via `shell=False`. Chained shell operators (`&&`, `||`, `;`, `|`, redirects, or command substitution outside single quotes) are rejected — wrap multi-step test setups in an explicit script file (e.g., `"./scripts/run_tests.sh"`).

### Example `run_workflow` Call

```json
{
  "ScriptPath": "{{PLUGIN_DIR}}/skills/goat-router/scripts/goat_pipeline.py",
  "Description": "GOAT pipeline: add rate limiter middleware",
  "Args": {
    "task": "Add token-bucket rate limiting middleware to src/api/server.py and unit tests.",
    "test_cmd": "pytest tests/test_rate_limit.py -q",
    "allow_suggested_test_cmd": false,
    "scope_hint": "src/api/, tests/",
    "complexity": "auto",
    "max_flash_retries": 0,
    "allow_edit": true,
    "run_diff_review": true
  }
}
```

## Interpreting Results
1. Read `Logs:` for phase-by-phase progress and `Output:` for the structured JSON report (`status`, `search`, `plan`, `edit`, `test`, `escalation`, `review`, `trace`).
2. Inspect `status`:
   - `"passed"`: an automated test command ran and exited with code `0` (`trace.test_passed` is `true`, `test.reason` is `null`).
   - `"failed"`: an automated test command ran and exited with a non-zero code even after retries/escalation (`trace.test_passed` is `false`, `test.reason` is `null`).
   - `"unverified"`: edits completed, but no automated test command ran (e.g., `test_cmd` was empty, an LLM-suggested command was blocked by `allow_suggested_test_cmd: false`, or a suggestion failed validation). `trace.test_passed` is `null`, `test.exit_code` is `null`, and `test.reason` explains why no tests ran.
   - `"plan_only"`: dry-run mode (`allow_edit: false`) stopped after Phase 2 (Plan).
3. Check `trace.models_used`, `trace.escalated`, and `trace.test_passed`.
4. Summarize the outcome, changed files, test result (or `test.reason` when `"unverified"`), and any review warnings concisely for the user without re-running work that already passed.
