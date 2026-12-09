---
name: goat-router
description: >-
  Cost-optimized multi-stage coding workflow for Claude Code (Search -> Plan ->
  Edit -> Test -> Escalate/Review). Uses Haiku for read-only search and diff
  review, Sonnet for planning and editing, deterministic Bash for tests, and
  escalates to Opus only on failure or high risk.
---

# GOAT Router — Claude Code Staged Workflow

Run a cost-optimized 5-phase coding pipeline instead of burning Opus/main-session quota on codebase exploration, routine edits, and test loops.

## When to Use vs. Skip
- **Use** for multi-step features, cross-file refactors, or bug fixes with a verifiable test/build/lint command.
- **Skip** for trivial 1–2 line edits, simple questions, or pure exploration.

## Phases

### Phase 1 — Search (`haiku`, read-only)
Spawn an `Agent` subagent with `model: "haiku"` (read-only exploration, no tests/builds):
- Ask it to return a compact JSON summary: `files`, `key_symbols`, `summary`, `estimated_risk` (`low | medium | high`), and `risk_reason`.

### Phase 2 — Plan (`sonnet`, or `opus` if high risk)
- If `estimated_risk == "high"` or `len(files) > 6`, spawn an `Agent` with `model: "opus"` to produce a concise plan (`steps`, `target_files`, `verification_notes`).
- Otherwise, plan with `model: "sonnet"`.

### Phase 3 — Edit (`sonnet`)
- Apply minimal, clean edits following the plan using `sonnet` (reusing the same `sonnet` subagent when possible to preserve cache).
- Collect `changed_files`, a short `summary`, and `suggested_test_cmd`.

### Phase 4 — Test (Deterministic Bash, Zero Extra LLM Reasoning)
- Run the test/build/lint command directly with `CI=true` (non-interactive, no watch mode) and inspect only the exit code + last ~80 lines on failure.

### Phase 5 — Escalate or Review
- **If tests failed:** Escalate to an `Agent` with `model: "opus"`, passing **only compact failure context**:
  - Task + Plan + Edit summary
  - Failing command, exit code, and truncated error tail
  - `git diff`
  - Re-run the test command to confirm the fix.
- **If tests passed and `git diff` is non-empty:** Spawn a lightweight `Agent` with `model: "haiku"` to perform a static sanity review of `git diff` (no shell commands).

## Final Summary
Report concisely: final status, changed files, test command result, models used per phase, whether escalation occurred, and any diff review findings.
