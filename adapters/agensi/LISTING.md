# Agensi Marketplace Listing — Quota Router Lite

## Skill Name

Quota Router Lite

## Short Description

Route exploration and routine edits to lighter models, run local tests deterministically, and escalate to frontier models only on failure or high risk.

## Category

Agents & Orchestration

## Tags

`llm-routing`, `token-optimization`, `prompt-cache`, `multi-agent`, `workflow`

## Long Description

### What It Does

Quota Router Lite is a self-contained orchestration skill that helps reduce unnecessary frontier-model usage during AI-assisted coding sessions. Instead of sending every search, edit, and retry loop to your heaviest reasoning model, it structures work around cognitive load, preserves prompt cache across planning and editing, and relies on deterministic local verification before escalating.

### How It Works

1. **Three-Tier Model Routing:** Assigns tasks across **Lightweight** (read-only scanning, log triage, diff review), **Standard** (focused exploration, planning, routine single-module edits), and **Heavy** (complex architecture, concurrency, security-critical work, and failure recovery).
2. **Security Blocklist:** Tasks touching `auth`, `security`, `audit`, `crypto`, or `payment` are never downgraded and always stay on the Heavy tier.
3. **Cache Hygiene:** Keeps the main session focused on decisions and targeted edits, truncates noisy tool outputs, keeps the same Standard worker warm between planning and editing, and passes only compact failure context on escalation.
4. **Five-Phase Pipeline (`Search -> Plan -> Edit -> Test -> Review`):** Separates read-only discovery from planning and editing, runs non-interactive local tests with zero LLM tokens, and escalates to the Heavy tier only when checks fail or risk is high.

### When NOT to Use

- Trivial 1–2 line edits, simple single-file lookups, or pure Q&A with no code changes.
- Environments restricted to a single fixed model where multi-tier delegation is unavailable.
- Workflows that lack any local verification command (tests, linter, or typechecker) and require purely exploratory brainstorming.

### Permissions & Zero-Telemetry Guarantee

Quota Router Lite contains prompt-level workflow instructions only. It requires **zero network access**, collects **zero telemetry**, performs **no credential harvesting**, and executes **no destructive commands**. All verification runs locally in your workspace using explicit, non-interactive commands you approve.

### Disclaimers & Marketplace Terms

- **Non-Affiliation Disclaimer:** Quota Router Lite is an independent skill and is not affiliated with, endorsed by, or sponsored by Google, Anthropic, or OpenAI. Users are responsible for complying with the terms of service of their chosen AI model providers.
- **Standard Terms:** This listing is governed exclusively by Agensi's standard marketplace terms and refund policy; no custom refund terms are offered.

---

## Creator Pre-Submission Note (Internal — Do Not Publish)

- **Revenue Split:** Agensi applies a **70% creator / 30% Agensi** revenue split on paid listings (ensure payout verification via Stripe Connect or USDC is completed to avoid balance expiration).
- **Name-Collision Check (Section 6.3b):** Before submitting, manually search the Agensi catalog to confirm no existing listing violates the **80% similarity rule** (check closely related names such as `pi-quota-router` or `goat-model-router`).
- **Off-Platform Compliance (Section 6.3a):** Keep the published skill and listing completely self-contained with zero external URLs, zero repository or download links, and no custom refund terms.
