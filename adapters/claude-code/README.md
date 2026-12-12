# Claude Code Adapter

Installs the Quota Router policy (`CLAUDE.md`), the `goat-router` skill (`~/.claude/skills/goat-router/SKILL.md`), the `PreToolUse` model-tiering hook (`~/.claude/hooks/enforce_subagent_model.py`), and registers the hook automatically in `~/.claude/settings.json`.

## Quick Install

```bash
./install.sh --claude-code
```

The installer automatically merges the Quota Router `PreToolUse` entry into `~/.claude/settings.json`:
- Creates `~/.claude/settings.json` if it does not exist.
- Creates a non-clobbering `~/.claude/settings.json.bak` backup before modifying an existing file.
- Preserves all unrelated settings, other hook events, and existing `PreToolUse` hooks.
- Supports `./install.sh --uninstall --claude-code` (restores `.bak` if present, or strips only the Quota Router entry).

## Wiring the `PreToolUse` Hook (Manual Reference)

For manual setups, ensure the following entry is present in your `~/.claude/settings.json` to automatically route unspecified `Agent`/`Task` subagents to `haiku` or `sonnet` (while always respecting explicit `opus` escalations):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Agent|Task",
        "hooks": [
          {
            "type": "command",
            "command": "python3 ~/.claude/hooks/enforce_subagent_model.py"
          }
        ]
      }
    ]
  }
}
```
