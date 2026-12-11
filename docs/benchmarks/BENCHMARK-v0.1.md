# Quota Router Benchmark Report (v0.1.0)

**Tasks Evaluated:** 12 · **Pricing Reference Date:** 2026-12-09 · **Currency:** USD

> [!NOTE]
> **Transparency & Limitations:** This is a **deterministic modeled benchmark** built from versioned task token profiles (`benchmarks/tasks.json`) and dated reference pricing (`benchmarks/pricing.json`), **not** cherry-picked live production telemetry. Real-world savings depend on codebase size, prompt-cache hit rates, retry frequency, and provider rate changes. Reference tier pricing as of 2026-12-09 for reproducible benchmark modeling. Actual provider pricing, prompt-caching discounts, and tier names may change over time.

## Summary

| Metric | Baseline (All-Heavy) | Quota Router | Savings |
| :--- | ---: | ---: | ---: |
| **Total Tokens (N=12)** | 960,050 | 813,800 | 146,250 (15.2%) |
| **Estimated Cost (USD)** | $1.8629 | $0.6901 | $1.1728 (63.0%) |

- **Security-sensitive tasks (2/12):** 100% of active LLM phases retained on Heavy tier (never downgraded).
- **Multi-file architecture tasks >6 files (2/12):** Planning and editing escalated to Heavy tier.
- **Retry/failure escalations (4/12):** Phase 5 escalated to Heavy tier.

## Methodology

### 1. Reference Tier Pricing

Reference rates per 1M tokens as of **2026-12-09**:

| Tier | Reference Model | Input ($/1M) | Cached Input ($/1M) | Output ($/1M) |
| :--- | :--- | ---: | ---: | ---: |
| **Lightweight** | `gemini-2.5-flash-lite` | $0.1000 | $0.0250 | $0.4000 |
| **Standard** | `gemini-2.5-flash` | $0.3000 | $0.0750 | $2.5000 |
| **Heavy** | `gemini-2.5-pro` | $1.2500 | $0.3125 | $10.0000 |

### 2. Routing & Accounting Rules

- **Baseline (Single-Tier Heavy):** Executes all five phases (`search`, `plan`, `edit`, `test_triage`, `review`) on the **Heavy** tier. Includes LLM test-loop overhead (`test_triage`) and bills `input + cached_input` at the uncached input rate (no cross-phase prompt-cache preservation).
- **Quota Router (3-Tier + Deterministic Verification):**
  - **Phase 1 (`search`) & Phase 5 (`review`):** Routed to **Lightweight** tier.
  - **Phase 2 (`plan`) & Phase 3 (`edit`):** Routed to **Standard** tier with prompt-cache preservation (`cached_input` billed at cached rate).
  - **Phase 4 (`test_triage`):** Executed deterministically in the shell with **0 LLM tokens**.
  - **Escalation & Security Blocklist:**
    - `security_sensitive=True` (or matching `auth`/`crypto`/`payment`/`security`/`audit`): **all LLM phases stay on Heavy tier** (never downgraded).
    - `files_touched > 6`: `plan` and `edit` escalate to **Heavy** tier.
    - `escalated=True`: `review` (failure fix & review) escalates to **Heavy** tier.

### 3. Reproducibility

Run a single command from the repository root (zero external dependencies, Python 3.10+ stdlib only):

```bash
python3 benchmarks/run_benchmark.py --write-report docs/benchmarks/BENCHMARK-v0.1.md
```

## Per-Task Comparison

| ID | Task | Category | Triggers | Active Tiers | Baseline Tokens | QR Tokens | Baseline Cost | QR Cost | Cost Savings |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| T01 | Explore adapter hook entrypoints and list symbols | exploration | none | lightweight | 31,600 | 29,350 | $0.0535 | $0.0026 | 95.1% |
| T02 | Summarize CI failure logs and extract root error | summarization | none | lightweight | 37,950 | 34,850 | $0.0628 | $0.0034 | 94.6% |
| T03 | Update CLI usage examples and module docstrings | boilerplate | none | lightweight, standard | 34,300 | 29,900 | $0.0674 | $0.0078 | 88.4% |
| T04 | Fix off-by-one pagination slice in list endpoint | bugfix | none | lightweight, standard | 61,150 | 51,250 | $0.1154 | $0.0124 | 89.2% |
| T05 | Add unit tests for JSON schema validation edge cases | testing | none | lightweight, standard | 54,050 | 42,900 | $0.1082 | $0.0121 | 88.8% |
| T06 | Extract shared path normalization helper in adapter | refactor | none | lightweight, standard | 77,450 | 65,450 | $0.1471 | $0.0167 | 88.6% |
| T07 | Fix regex word-boundary regression in hook matcher | bugfix | escalated | lightweight, standard, heavy | 75,150 | 61,950 | $0.1477 | $0.0377 | 74.5% |
| T08 | Refactor subprocess argument builder with retry on quoting | refactor | escalated | lightweight, standard, heavy | 95,950 | 80,050 | $0.1895 | $0.0485 | 74.4% |
| T09 | Centralize tier definitions across adapters and installers | architecture | files>6 | lightweight, heavy | 141,250 | 120,450 | $0.2750 | $0.1218 | 55.7% |
| T10 | Migrate telemetry-free runner interface across 9 plugins | architecture | files>6, escalated | lightweight, heavy | 169,500 | 144,800 | $0.3387 | $0.1795 | 47.0% |
| T11 | Harden OAuth2 JWT verification and auth middleware | security | security | heavy | 92,350 | 77,550 | $0.1797 | $0.1236 | 31.2% |
| T12 | Fix HMAC crypto signature check for payment webhooks | security | security, escalated | heavy | 89,350 | 75,300 | $0.1777 | $0.1239 | 30.3% |

## Cost Comparison Chart

Series 1 (first bar per task): **Baseline (All-Heavy)** · Series 2 (second bar per task): **Quota Router**.

```mermaid
xychart-beta
    title "Estimated Cost per Task: Baseline vs Quota Router (USD)"
    x-axis ["T01", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09", "T10", "T11", "T12"]
    y-axis "Estimated Cost (USD)" 0 --> 0.40
    bar [0.0535, 0.0628, 0.0674, 0.1154, 0.1082, 0.1471, 0.1477, 0.1895, 0.2750, 0.3387, 0.1797, 0.1777]
    bar [0.0026, 0.0034, 0.0078, 0.0124, 0.0121, 0.0167, 0.0377, 0.0485, 0.1218, 0.1795, 0.1236, 0.1239]
```
