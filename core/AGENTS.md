# Quota Router — Universal Multi-Tier Orchestration Policy

Optimize AI coding session quota and token cost by preserving prompt cache, offloading heavy exploration to lighter models, running verification deterministically, and escalating to frontier models only on concrete triggers.

## 1. Main Session Cache Hygiene
- Keep the main session focused on decisions, planning, and targeted edits.
- Never dump large grep outputs, full build logs, or bulk file reads into the main session. Filter command output (`| tail -n 80`, targeted test flags) or delegate reading/triage to a lightweight subagent.
- Prefer deterministic CLI tools (linters, typecheckers, `rg`, targeted test runs) over LLM reasoning loops.

## 2. Three-Tier Model Routing
Route tasks by cognitive load instead of burning frontier tokens on every step:

| Tier | Role | Antigravity | Claude Code | Codex / OpenAI |
| :--- | :--- | :--- | :--- | :--- |
| **Fast / Cheap** | File scanning, symbol lookup, log triage, diff sanity review | `flash_lite` | `haiku` | `mini` / fast tier |
| **Balanced** | Codebase exploration, routine planning, single-module edits | `flash` | `sonnet` | standard / default |
| **Frontier** | Complex architecture (>6 files), concurrency/security, **escalation on failure** | `pro` | `opus` | reasoning / frontier |

## 3. Cheap-First & Escalation Ladder
- Start routine implementation and verification on the Balanced / Fast tiers.
- Escalate to the Frontier tier **only** on concrete triggers:
  1. Repeated test or build failure on the same error.
  2. Cross-cutting architectural complexity (>6 files).
  3. Security-critical or concurrency-critical changes.
- When escalating, pass only **compact failure context** (plan, `git diff`, exact failing error tail) — never raw full logs.

## 4. Staged Multi-Step Workflow (`goat-router`)
- For non-trivial multi-step coding tasks (`Search -> Plan -> Edit -> Test -> Escalate/Review`), especially when an automated test/build/lint command exists, use the **`goat-router`** skill.
- Skip `goat-router` for trivial 1–2 line edits, pure Q&A, or simple single-file lookups.
