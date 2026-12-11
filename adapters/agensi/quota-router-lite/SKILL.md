---
name: quota-router-lite
description: Route exploration and routine edits to lighter models, run local tests deterministically, and escalate to frontier models only on failure or high risk.
---

# Quota Router Lite — Multi-Tier Agent Orchestration Skill

Use this self-contained skill to reduce reliance on expensive frontier models during coding sessions by preserving prompt cache, delegating exploration and routine work to lighter models, verifying changes deterministically in a local shell, and escalating to heavy reasoning models only on concrete risk or failure triggers.

## When to Use vs. Skip

- **Use** for multi-step feature work, cross-file refactoring, or bug fixes that can be verified with a local test, lint, typecheck, or build command.
- **Skip** for trivial 1–2 line edits, simple single-file lookups, or pure Q&A with no code changes.

## 1. Three-Tier Model Routing Policy

Route each step by cognitive load and risk rather than using the heaviest model for every turn:

| Tier | Role | Typical Tasks |
| :--- | :--- | :--- |
| **Lightweight** | Fast scanning & triage | Read-only file search, symbol lookup, log filtering, diff sanity review |
| **Standard** | Routine engineering | Focused codebase exploration, concrete planning, single-module edits |
| **Heavy** | Frontier reasoning | Complex architecture, concurrency bugs, security-sensitive tasks, failure escalation |

### Concrete Escalation Triggers

Start routine implementation on **Lightweight** and **Standard** tiers. Escalate to the **Heavy** tier only when one or more of the following triggers occur:

1. **Repeated failure:** A test, lint, or build check fails repeatedly on the same error after a Standard-tier attempt.
2. **Cross-cutting scope:** More than 6 files are impacted or architectural trade-offs span multiple subsystems.
3. **Concurrency or security sensitivity:** Race conditions, locking, state synchronization, or any task matching the security blocklist below.

### Security Blocklist (Never Downgrade)

Never route or downgrade tasks involving any of the following domains to Lightweight or Standard tiers; always assign them to the **Heavy** tier:

- `auth` (authentication, authorization, session/token validation, access control)
- `security` (vulnerability fixes, sandboxing, input sanitization, privilege boundaries)
- `audit` (security audits, compliance checks, integrity verification)
- `crypto` (cryptography, hashing, signing, encryption, key management)
- `payment` (payments, billing, checkout, financial transactions)

## 2. Main Session Cache Hygiene

- Keep the main orchestration session focused on decisions, planning, and targeted edits.
- Never dump large search outputs, full build logs, or bulk file contents into the main context; filter command output (for example, trailing lines or targeted test flags) or delegate read-only triage to a Lightweight worker.
- Prefer deterministic local CLI tools (test runners, linters, typecheckers, `rg`) over multi-turn LLM reasoning loops.
- **Context pinning:** Keep the same Standard-tier worker warm across **Plan** and **Edit** so its cached prefix is reused.
- **Compact escalation:** When escalating to the Heavy tier, pass only compact failure context (task goal, concise plan, `git diff`, failing command, exit code, and truncated error tail) — never full raw logs.

## 3. Five-Phase Workflow (`Search -> Plan -> Edit -> Test -> Review`)

### Phase 1 — Search (Lightweight Tier, or Heavy for Security Blocklist, Read-Only)
- If the task touches any security blocklist domain (`auth`, `security`, `audit`, `crypto`, `payment`), run Search on the **Heavy** tier directly; otherwise use the **Lightweight** tier.
- Scan only the relevant files and symbols using read-only tools.
- Return a compact handoff containing: `files`, `key_symbols`, `summary`, `estimated_risk` (`low`, `medium`, or `high`), and `risk_reason`.
- Never run test suites, builds, or long-running servers during Search.

### Phase 2 — Plan (Standard Tier, or Heavy on High Risk / Security Blocklist)
- Check triggers before planning: if `estimated_risk == "high"`, more than 6 files are involved, or any security blocklist domain (`auth`, `security`, `audit`, `crypto`, `payment`) applies, route to the **Heavy** tier and keep the task on the **Heavy** tier across all remaining LLM phases (never downgrade after planning).
- Otherwise, plan on the **Standard** tier and keep that worker context warm for Phase 3.
- Produce concrete `steps`, `target_files`, and `verification_notes`.

### Phase 3 — Edit (Same Standard Worker, or Heavy for Blocklisted Tasks)
- Keep the same **Standard** worker warm from Phase 2, or stay on the **Heavy** tier whenever any security blocklist domain (`auth`, `security`, `audit`, `crypto`, `payment`) applies (never downgrade a blocklisted task after planning).
- Apply minimal, clean, well-tested changes using standard local file-editing tools without duplicating logic or making unrelated edits.
- Report `changed_files`, a concise `summary`, and a suggested non-interactive verification command.
- Never auto-execute unverified model-suggested shell commands; run only user-approved or explicitly configured verification commands.

### Phase 4 — Test (Local Deterministic Shell, Zero LLM Tokens)
- Run the approved verification command locally in non-interactive mode (e.g., `CI=true`, no watch mode or background daemons).
- Capture only the exit code and a truncated output tail (such as the last 80 lines) so passing logs do not waste context tokens.

### Phase 5 — Escalate or Review
- **On failure:** Escalate to the **Heavy** tier with compact failure context only (plan, edit summary, failing command, exit code, error tail, and `git diff`), apply a targeted fix, and re-run deterministic verification.
- **On pass:** If `git diff` is non-empty, perform a read-only sanity review of the diff on the **Heavy** tier when any security blocklist domain (`auth`, `security`, `audit`, `crypto`, `payment`) applies (never downgrade to Lightweight), or on the **Lightweight** tier otherwise, to catch obvious bugs, unused code, or regressions without running shell commands.

## 4. Scope & Permissions

This skill is pure prompt-level orchestration combined with local deterministic verification:

- **Zero network access:** Never initiates outbound HTTP requests, downloads remote payloads, or contacts external endpoints.
- **Zero telemetry:** Collects, records, or transmits no analytics, prompts, code snippets, or usage metrics.
- **No destructive commands:** Operates only within the active project workspace using non-destructive edits and non-interactive verification commands; never executes destructive filesystem wipes or unapproved shell commands.
- **No credential harvesting:** Never reads, requests, or forwards environment secrets, API keys, tokens, or credential files, and excludes sensitive values from escalation summaries.
- **Provider compliance:** Users remain responsible for following the terms of service of their chosen AI model providers.
