# Quota Router (`goat-router`)

**English** | [Português (BR)](README.pt-BR.md)

A **multi-CLI orchestration plugin, policy, and staged coding workflow** designed to reduce unnecessary frontier-model token burn and preserve prompt cache across AI coding agents — starting with full native support for **Google Antigravity (`agy`)** and ready-to-use adapters for **Claude Code**, **OpenAI Codex CLI**, and **OpenCode**.

---

## Why Quota Router?

Single-tier orchestration wastes frontier-model quota (`Pro` / `Opus` / reasoning models) whenever every phase defaults to the heaviest model tier:
1. **Unbounded exploration** — dumping massive `grep` results and raw file reads into the main session, bloating context and breaking prompt cache.
2. **Routine single-module edits** — using the most expensive tier to implement straightforward changes.
3. **LLM-driven test loops** — burning tokens just to run `pytest` / `npm test` and read passing logs.

**Quota Router** addresses this with two layers:
- **Layer 1 — Policy + `PreToolUse` Hook:** Keeps main-session context clean and automatically routes lightweight subagents (exploration, scanning, log triage) to lighter/faster models while always respecting explicit frontier escalations and a security blocklist.
- **Layer 2 — `goat-router` Staged Pipeline:** Orchestrates `Search -> Plan -> Edit -> Test -> Escalate/Review` using lighter models first, **cache pinning** across Plan + Edit, **zero-LLM deterministic test execution**, and **compact escalation** to a frontier model only when tests fail or risk is high.

---

## Benchmark (Modeled, N=12)

To avoid unverified claims, Quota Router includes a reproducible **N=12 deterministic modeled benchmark** in [docs/benchmarks/BENCHMARK-v0.1.md](docs/benchmarks/BENCHMARK-v0.1.md) (generated from versioned task profiles and dated reference pricing):

| Metric | Baseline (All-Heavy) | Quota Router | Modeled Reduction |
| :--- | ---: | ---: | ---: |
| **Total Tokens (N=12)** | 960,050 | 813,800 | 146,250 (15.2%) |
| **Estimated Cost (USD)** | $1.8629 | $0.5562 | $1.3067 (70.1%) |

Reproduce the table directly from the repository root (Python 3.10+ stdlib only):

```bash
python3 benchmarks/run_benchmark.py --markdown
```

> **Transparency Note:** These figures come from a **deterministic modeled benchmark** across 12 versioned tasks (`docs/benchmarks/BENCHMARK-v0.1.md`), **not** live production telemetry. Real-world token and cost savings vary by codebase size, prompt-cache hit rates, retry frequency, and provider pricing.

---

## Architecture (`goat-router` Pipeline)

```mermaid
flowchart LR
    U[Task + test_cmd] --> S["Phase 1: Search<br/>Fast Tier (read-only)"]
    S -->|high risk or >6 files| PP["Phase 2: Plan<br/>Frontier Tier"]
    S -->|low/medium risk| PF["Phase 2: Plan<br/>Balanced Tier (pinned)"]
    PP --> E["Phase 3: Edit<br/>Balanced Tier (pinned)"]
    PF --> E
    E --> T["Phase 4: Test<br/>Deterministic Shell (0 LLM tokens)"]
    T -->|pass + diff| R["Phase 5: Sanity Review<br/>Fast Tier (static diff)"]
    T -->|fail| ESC["Phase 5: Escalate<br/>Frontier Tier (compact diff + error)"]
    ESC --> T2["Re-run Test<br/>Deterministic Shell"]
```

---

## Supported CLIs

| CLI | Policy Rules | `goat-router` Skill | `PreToolUse` Model Hook | Automated Pipeline | Status |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Google Antigravity (`agy`)** | `rules/AGENTS.md` | Native (`run_workflow`) | `enforce_subagent_model.py` | `goat_pipeline.py` | Full native |
| **Claude Code** | `CLAUDE.md` | Native (`Agent` + `Bash`) | `enforce_subagent_model.py` | Skill-guided | Ready |
| **OpenAI Codex CLI** | `AGENTS.md` | Portable `SKILL.md` | — | Skill-guided | Starter |
| **OpenCode** | `AGENTS.md` | Portable `SKILL.md` | — | Skill-guided | Starter |

Contributions for additional CLIs (Cursor, Windsurf, Aider, Cline, Gemini CLI, etc.) are welcome — see [docs/architecture.md](docs/architecture.md).

---

## Quickstart (<= 5 Minutes: Install -> Check -> Demo -> Uninstall)

**Requirements:** Bash and **Python >= 3.10** (standard library only, zero external dependencies).

```bash
# 1. Clone and preview changes without touching any files
git clone https://github.com/nailtonoliveira/quota-router.git
cd quota-router
chmod +x install.sh
./install.sh --all --dry-run

# 2. Install all adapters (or pick one: --antigravity, --claude-code, --codex, --opencode)
./install.sh --all

# 3. Verify installed files, managed policy blocks, and VERSION
./install.sh --check

# 4. Run the local test suite as a quick verification demo
python3 -m unittest discover -s tests -v

# 5. Cleanly uninstall and restore any pre-existing files from .bak backups
./install.sh --uninstall --all
```

> **Backups & Reversibility:** Before overwriting an existing target or appending a managed policy block, `install.sh` creates a `.bak` backup alongside the target. Running `./install.sh --uninstall --all` (or specifying a target flag such as `--antigravity`, `--claude-code`, `--codex`, or `--opencode`) removes installed artifacts, strips managed policy blocks, and restores any `.bak` backups automatically.

> **Note for Claude Code:** After running `./install.sh --claude-code`, wire the optional `PreToolUse` hook in `~/.claude/settings.json` as shown in [adapters/claude-code/README.md](adapters/claude-code/README.md).

---

## Demo

Example terminal walkthrough of the full `install -> check -> uninstall` lifecycle:

```text
$ ./install.sh --all --dry-run
[dry-run] mkdir -p ~/.gemini/config/plugins/quota-router/rules ...
[dry-run] write VERSION (0.1.0) -> ~/.gemini/config/plugins/quota-router/VERSION
...

$ ./install.sh --all
Installing Antigravity plugin -> ~/.gemini/config/plugins/quota-router
  ✓ Antigravity plugin installed (v0.1.0).
Installing Claude Code adapter -> ~/.claude
  ✓ Claude Code skill, hook, and CLAUDE.md policy installed (v0.1.0).
Installing Codex CLI adapter -> ~/.codex
  ✓ Codex CLI skill and AGENTS.md policy installed (v0.1.0).
Installing OpenCode adapter -> ~/.config/opencode
  ✓ OpenCode skill and AGENTS.md policy installed (v0.1.0).

$ ./install.sh --check
Checking Quota Router installation (expected version: 0.1.0)...
  ✓ antigravity: installed (version 0.1.0)
  ✓ claude-code: installed (version 0.1.0)
  ✓ codex: installed (version 0.1.0)
  ✓ opencode: installed (version 0.1.0)

$ ./install.sh --uninstall --all
Uninstalling Antigravity plugin -> ~/.gemini/config/plugins/quota-router
  ✓ Antigravity plugin uninstalled.
...
```

> *Demo recording placeholder: an asciinema cast / GIF walkthrough of this flow will be linked here for release v0.1.0.*

---

## Example Usage (`goat-router`)

In **Antigravity (`agy`)**, simply ask the agent to run a multi-step task (or explicitly mention `goat-router`). The agent invokes `run_workflow` with `goat_pipeline.py`:

```json
{
  "ScriptPath": "~/.gemini/config/plugins/quota-router/skills/goat-router/scripts/goat_pipeline.py",
  "Description": "GOAT pipeline: add rate limiter middleware",
  "Args": {
    "task": "Add token-bucket rate limiting middleware to src/api/server.py and unit tests.",
    "test_cmd": "pytest tests/test_rate_limit.py -q",
    "allow_suggested_test_cmd": false,
    "scope_hint": "src/api/, tests/",
    "complexity": "auto",
    "max_flash_retries": 0,
    "allow_edit": true,
    "run_diff_review": true
  }
}
```

> **Opt-In Execution & Security Note:**
> - `test_cmd` runs a **single explicit command** directly via `shell=False` (`shlex.split`), rejecting unquoted shell operators (`&&`, `||`, `;`, `|`, redirects, or command substitution).
> - `allow_suggested_test_cmd` defaults to **`false`** so LLM-suggested test commands are never executed unless you explicitly opt in. Even when enabled in trusted repositories, suggested commands are validated against a strict runner allowlist (`pytest`, `python3 -m unittest`, `npm test`, `vitest --run`, `go test`, `cargo test`) with no shell metacharacters, dangerous runner flags, or `..` path traversal.

In **Claude Code / Codex / OpenCode**, invoke the `goat-router` skill with your task and test command; the agent follows the same 5-phase model-tiered workflow.

---

## When NOT to Use

Do **not** route a task through the multi-stage `goat-router` pipeline when:
- **Trivial 1–2 line edits:** A direct single-turn edit is faster and cheaper than spawning multiple pipeline phases.
- **Pure Q&A or read-only explanation:** No file changes or test runs are needed.
- **Security-sensitive changes (`auth`, `crypto`, `payment`, `security`, `audit`):** Do **not** run these through `goat-router` — `goat_pipeline.py` does not enforce a security blocklist and still runs Search on `flash_lite` and Edit on `flash` (only the `PreToolUse` subagent hooks enforce the security blocklist). Run security-critical changes directly on the heavy/frontier tier instead.
- **Tasks without automated verification:** If no test, lint, typecheck, or build command can validate the result, Phase 4 cannot verify correctness deterministically.

---

## Repository Structure

```text
quota-router/
├── core/                         # CLI-agnostic policy & portable Agent Skills spec
│   ├── AGENTS.md
│   └── skills/goat-router/SKILL.md
├── adapters/
│   ├── antigravity/              # Full native Antigravity plugin (hooks + rules + run_workflow)
│   ├── claude-code/              # Claude Code CLAUDE.md + skill + PreToolUse hook
│   ├── codex/                    # OpenAI Codex CLI starter adapter
│   └── opencode/                 # OpenCode starter adapter
├── tests/                        # Unit tests for hooks, pipeline, installer & README compliance
├── docs/architecture.md          # Design deep-dive & guide for adding new CLI adapters
└── install.sh                    # Idempotent, reversible multi-CLI installer (--dry-run, --check, --uninstall)
```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## Official Repository vs. Forks

- **Canonical Repository:** The official source for Quota Router is [`nailtonoliveira/quota-router`](https://github.com/nailtonoliveira/quota-router).
- **MIT License & Forks:** Forks and adaptations are welcome under the [MIT License](LICENSE). Third-party forks are independent and should not represent themselves as official upstream releases.
- **Release Integrity:** Official releases include a `VERSION` file and `SHA256SUMS` checksums so you can verify artifact integrity before installation.

---

## Legal & Disclaimers

- **Non-Affiliation Notice:** Quota Router is an independent open-source project and is **not affiliated with, endorsed by, or sponsored by** **Google** (Antigravity / Gemini), **Anthropic** (Claude / Claude Code), **OpenAI** (Codex), or **OpenCode**. All product names, logos, and trademarks belong to their respective owners and are used solely to identify compatibility.
- **As-Is Warranty Disclaimer:** This software is provided **"AS IS"**, without warranty of any kind, express or implied, under the [MIT License](LICENSE).
- **User Responsibility & Provider Terms of Service:** You are solely responsible for reviewing commands executed locally and for complying with your AI provider's **Terms of Service**, usage limits, rate limits, and billing policies. Quota Router is a local routing and workflow tool — it does not bypass provider limits or automate account cycling.
- **Privacy & Network Behavior:** Quota Router performs **zero telemetry** and **zero external network calls**; all hooks, scripts, and installer operations run locally.

---

## License

[MIT](LICENSE)
