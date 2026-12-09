# Quota Router — OpenCode Policy

Optimize OpenCode token usage and session quota by preserving prompt cache, routing exploration and routine edits to lighter models, running verification deterministically, and escalating to frontier models only on failure or high risk.

## 1. Context & Cache Hygiene
- Keep the main session focused on decisions, plans, and targeted edits.
- Filter noisy shell output (`| tail -n 80`, targeted test flags) instead of dumping raw logs into context.
- Prefer deterministic CLI tools (`rg`, linters, typecheckers, targeted test runners) over LLM loops.

## 2. Cheap-First & Escalation Ladder
- Use fast/lightweight models for read-only discovery, symbol lookup, and diff sanity review.
- Use balanced models for routine planning and single-module edits.
- Escalate to frontier reasoning models only on repeated test failure, >6 files impacted, or security/concurrency-critical changes, passing only compact failure context (plan, `git diff`, error tail).

## 3. Staged Multi-Step Workflow (`goat-router`)
- Follow the `goat-router` skill (`Search -> Plan -> Edit -> Test -> Escalate/Review`) for non-trivial multi-step coding tasks.
- Skip it for trivial 1–2 line edits or pure Q&A.
