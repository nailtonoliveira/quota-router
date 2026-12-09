# Quota Router — Senior & GOAT Orchestration Policy

Optimize session and weekly Gemini quota by preserving prompt cache, offloading heavy exploration, and escalating to heavier tiers only when needed.

## 1. Main Session Cache Hygiene
- Keep the main session focused on decisions, planning, and targeted edits.
- Never dump large grep outputs, full build logs, or bulk file reads into the main session. Filter command output (`| tail -n 80`, targeted test flags) or delegate reading/triage to a subagent.
- Prefer deterministic CLI tools (linters, typecheckers, `rg`, targeted test runs) over LLM reasoning loops.

## 2. Subagent Model Tiering (Senior Level)
When calling `invoke_subagent`, always pass `Model` explicitly instead of `"inherit"`:
- `Model: "flash_lite"` — high-volume scanning, simple file/symbol lookup, log summarization, boilerplate extraction.
- `Model: "flash"` — codebase exploration (`TypeName: "research"`), test running/triage, diff checks, straightforward single-module tasks.
- `Model: "pro"` — ONLY for complex architecture, subtle security/concurrency bugs, or **escalation** after a lighter tier fails.

*(A `PreToolUse` hook automatically downgrades `research` and lightweight subagents left on `"inherit"` or omitted to `"flash"` / `"flash_lite"`.)*

## 3. Cheap-First & Escalation Ladder
- Start routine implementation and verification on lighter tiers (`flash` / `flash_lite`).
- Escalate to `"pro"` only on concrete triggers: repeated test/build failure on the same error, cross-cutting architectural complexity (>6 files), or security/concurrency-critical changes.
- When escalating, pass only compact failure context (plan, `git diff`, exact error), never full raw logs.

## 4. Staged Multi-Step Tasks (GOAT Level)
- For non-trivial multi-step coding tasks (`Search → Plan → Edit → Test → Review`), especially when an automated test/build command exists, load and follow the **`goat-router`** skill to run its staged `run_workflow` pipeline (`flash_lite` search → pinned `flash` plan/edit → zero-LLM test → `pro` escalation only on failure).
- Skip `goat-router` for trivial 1–2 step edits or pure Q&A.
