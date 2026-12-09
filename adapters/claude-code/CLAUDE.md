# Quota Router — Claude Code Policy

Optimize Claude Code session quota and token spend by preserving prompt cache, offloading exploration to Haiku/Sonnet subagents, running tests deterministically via Bash, and escalating to Opus only on failure or high risk.

## 1. Main Session Cache Hygiene
- Keep the main conversation focused on decisions, architecture, and targeted edits.
- Never dump full test logs, huge `grep` outputs, or bulk file reads into the main session. Filter output (`| tail -n 80`, targeted test flags) or delegate exploration to a `haiku` subagent.
- Prefer deterministic CLI tools (`rg`, linters, typecheckers, targeted test commands) over LLM reasoning loops.

## 2. Subagent Model Tiering
When spawning subagents via the `Agent` / `Task` tool, always specify `model` explicitly:
- `model: "haiku"` — codebase scanning, file/symbol lookup, log triage, diff sanity review, Explore subagents.
- `model: "sonnet"` — routine planning, single-module implementation, test triage, refactoring.
- `model: "opus"` — ONLY for cross-cutting architecture (>6 files), subtle security/concurrency bugs, or **escalation** after a lighter tier fails.

*(The optional `PreToolUse` hook `enforce_subagent_model.py` automatically routes `Explore` / lightweight subagents left without an explicit `model` to `haiku` or `sonnet`.)*

## 3. Cheap-First & Escalation Ladder
- Start routine implementation on `sonnet` (with `haiku` for initial search).
- Escalate to `opus` only on concrete triggers: repeated test/build failure on the same error, >6 files impacted, or security/concurrency-critical changes.
- Pass only compact failure context on escalation (plan, `git diff`, exact failing error tail) — never raw full logs.

## 4. Staged Multi-Step Tasks (`goat-router`)
- For non-trivial multi-step coding tasks (`Search -> Plan -> Edit -> Test -> Escalate/Review`), load and follow the **`goat-router`** skill.
- Skip `goat-router` for trivial 1–2 line edits or pure Q&A.
