# Quota Router — Codex CLI Policy

Optimize OpenAI Codex CLI token usage and latency by keeping context clean, delegating read-only exploration to lightweight runs, verifying deterministically, and escalating to higher reasoning effort only on failure or high risk.

## 1. Context & Cache Hygiene
- Keep the main session focused on decisions, plans, and targeted patches.
- Never dump huge grep outputs or full test logs into context. Pipe through `| tail -n 80` or use targeted test flags.
- Prefer deterministic CLI tools (`rg`, linters, typecheckers, targeted tests) over multi-turn LLM guessing.

## 2. Cheap-First & Escalation Ladder
- Start with read-only targeted discovery (file list + key symbols + risk estimate).
- Keep planning and implementation concise and minimal.
- Run tests deterministically (`CI=true`, non-interactive) before any further LLM reasoning.
- Escalate to deeper reasoning / frontier models only when tests fail repeatedly, >6 files are impacted, or security/concurrency invariants are involved.

## 3. Staged Multi-Step Workflow (`goat-router`)
- Follow the `goat-router` skill (`Search -> Plan -> Edit -> Test -> Escalate/Review`) for multi-step features, refactors, and bug fixes.
- Skip it for trivial 1–2 line edits or pure Q&A.
