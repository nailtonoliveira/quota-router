# Architecture & Design Principles

Quota Router is structured around a **Core + Adapters** model so the orchestration principles remain consistent across AI coding CLIs while taking advantage of each platform's native capabilities (hooks, subagents, dynamic workflows).

## Core Design Principles

1. **Prompt Cache Pinning**
   - In standard agent loops, mixing large search outputs with edits invalidates or bloats the prefix cache.
   - `goat-router` isolates read-only discovery in a fast-tier worker and pins **Plan + Edit** to the *same* balanced-tier worker conversation so the editing turn reuses the warm cache created during planning.

2. **Deterministic Zero-LLM Verification**
   - Running tests and reading exit codes does not require an LLM turn.
   - Phase 4 runs `test_cmd` directly in a non-interactive shell (`CI=true`) and truncates output to the tail (last 4,000 characters), spending zero tokens when tests pass.

3. **Compact Escalation**
   - Frontier models (`pro` / `opus`) are invoked only on concrete triggers:
     - Search flags `estimated_risk == "high"` or `>6` files impacted.
     - Automated tests fail after balanced-tier edits.
   - Escalation passes only structured, compact context: task, plan, edit summary, failing command + tail output, and `git diff`.

4. **Defense-in-Depth via `PreToolUse` Hooks**
   - Even when the main agent forgets to pass an explicit model tier to a research/explore subagent, `enforce_subagent_model.py` intercepts the tool call and assigns the appropriate lightweight tier — while never overriding an explicit frontier escalation.

## Adding a New CLI Adapter

To add support for another coding CLI (e.g., Cursor, Windsurf, Cline, Gemini CLI):

1. Create `adapters/<cli-name>/` with:
   - `README.md` (installation & configuration notes)
   - Policy file in that CLI's native format (mapping the 3 tiers: Fast / Balanced / Frontier)
   - Optional `PreToolUse` hook or native workflow script if the CLI supports it
2. Reuse `core/skills/goat-router/SKILL.md` unless the CLI needs tool-specific instructions.
3. Add a `--<cli-name>` flag to `install.sh` using `append_managed_block` for idempotent rule installation.
4. Add unit tests under `tests/` if your adapter includes executable scripts/hooks.
