# Claude Code Adapter

Installs the Quota Router policy (`CLAUDE.md`), the `goat-router` skill (`~/.claude/skills/goat-router/SKILL.md`), and the optional `PreToolUse` model-tiering hook (`~/.claude/hooks/enforce_subagent_model.py`).

## Quick Install

```bash
./install.sh --claude-code
```

## Wiring the `PreToolUse` Hook

Add the following entry to your `~/.claude/settings.json` to automatically route unspecified `Agent`/`Task` subagents to `haiku` or `sonnet` (while always respecting explicit `opus` escalations):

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
