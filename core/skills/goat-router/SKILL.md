---
name: goat-router
description: >-
  Cost-optimized multi-stage coding workflow (Search -> Plan -> Edit -> Test ->
  Escalate/Review). Preserves prompt cache, routes exploration and routine edits
  to lightweight models, runs tests deterministically with zero LLM tokens, and
  escalates to a frontier model only on failure or high risk.
---

# GOAT Router — Portable Staged Coding Workflow

Use this workflow to avoid burning frontier-model quota on codebase exploration, routine edits, and iterative test loops.

## When to Use vs. Skip
- **Use** for multi-step feature implementation, cross-file refactoring, or bug fixes where a test/build/lint command can verify the change.
- **Skip** for trivial 1–2 line edits, simple questions, or pure exploration.

## The 5-Phase Pipeline

### Phase 1 — Search (Fast Tier, Read-Only)
- Delegate read-only exploration to a lightweight subagent (e.g., `flash_lite` / `haiku` / `mini`).
- Return **only**:
  - `files`: relevant file paths
  - `key_symbols`: relevant functions/classes/types
  - `summary`: concise context
  - `estimated_risk`: `low | medium | high` (with `risk_reason`)
- Never run test suites, builds, or dev servers during Search.

### Phase 2 — Plan (Balanced Tier, or Frontier if High Risk)
- If `estimated_risk == "high"` or `len(files) > 6`, escalate Plan to the **Frontier** tier (`pro` / `opus`).
- Otherwise, plan on the **Balanced** tier (`flash` / `sonnet`) and **keep the same worker context warm** for Phase 3 (cache pinning).
- Output concrete `steps`, `target_files`, and `verification_notes`.

### Phase 3 — Edit (Same Balanced Worker)
- Implement the plan with minimal, clean changes using the same Balanced worker from Phase 2.
- Report `changed_files`, a short `summary`, and a `suggested_test_cmd`.

### Phase 4 — Test (Deterministic Shell, Zero LLM Tokens)
- Run the test/build/lint command directly via shell (`CI=true`, non-interactive, no watch mode).
- Capture only exit code + truncated tail output (e.g., last 4,000 chars).
- Do not waste LLM tokens reading full passing logs.

### Phase 5 — Escalate or Review
- **If tests failed:** Escalate to the **Frontier** tier (`pro` / `opus`) with **compact failure context only**:
  - Original task + Plan
  - Edit summary
  - Failing command, exit code, and truncated error tail
  - `git diff`
  - Re-run the test command after the fix.
- **If tests passed and `git diff` is non-empty:** Run a lightweight **Fast** tier (`flash_lite` / `haiku`) static sanity review of `git diff` for obvious bugs or regressions (no shell commands).

## Reporting
Summarize concisely for the user:
- Outcome (`passed` / `failed`), changed files, test result, models used per phase, whether escalation happened, and any diff review warnings.
