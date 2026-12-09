# Quota Router (`goat-router`)

**English** | [Português (BR)](README.pt-BR.md)

A **multi-CLI orchestration plugin, policy, and staged coding workflow** designed to dramatically reduce frontier-model token burn and preserve prompt cache across AI coding agents — starting with full native support for **Google Antigravity (`agy`)** and ready-to-use adapters for **Claude Code**, **OpenAI Codex CLI**, and **OpenCode**.

---

## Why Quota Router?

Most AI coding sessions waste 60–80% of their frontier-model quota (`Pro` / `Opus` / reasoning models) on:
1. **Unbounded exploration** — dumping massive `grep` results and raw file reads into the main session, bloating context and breaking prompt cache.
2. **Routine single-module edits** — using the most expensive tier to implement straightforward changes.
3. **LLM-driven test loops** — burning tokens just to run `pytest` / `npm test` and read passing logs.

**Quota Router** fixes this with two layers:
- **Layer 1 — Policy + `PreToolUse` Hook:** Keeps main-session context clean and automatically routes lightweight subagents (exploration, scanning, log triage) to cheap/fast models while always respecting explicit frontier escalations.
- **Layer 2 — `goat-router` Staged Pipeline:** Orchestrates `Search -> Plan -> Edit -> Test -> Escalate/Review` using cheap models first, **cache pinning** across Plan + Edit, **zero-LLM deterministic test execution**, and **compact escalation** to a frontier model only when tests fail or risk is high.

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

## Quick Install

Clone the repository and run `install.sh` for the CLI(s) you use:

```bash
git clone https://github.com/nailtonoliveira/quota-router.git
cd quota-router
chmod +x install.sh

# Install for a specific CLI
./install.sh --antigravity
./install.sh --claude-code
./install.sh --codex
./install.sh --opencode

# Or install all adapters at once
./install.sh --all

# Preview changes without modifying any files
./install.sh --all --dry-run
```

> **Note for Claude Code:** After running `./install.sh --claude-code`, wire the optional `PreToolUse` hook in `~/.claude/settings.json` as shown in [adapters/claude-code/README.md](adapters/claude-code/README.md).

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
    "scope_hint": "src/api/, tests/",
    "complexity": "auto",
    "max_flash_retries": 0,
    "allow_edit": true,
    "run_diff_review": true
  }
}
```

In **Claude Code / Codex / OpenCode**, invoke the `goat-router` skill with your task and test command; the agent follows the same 5-phase model-tiered workflow.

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
├── tests/                        # Unit tests for PreToolUse routing hooks
├── docs/architecture.md          # Design deep-dive & guide for adding new CLI adapters
└── install.sh                    # Idempotent multi-CLI installer (--dry-run supported)
```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

---

## License

[MIT](LICENSE)
