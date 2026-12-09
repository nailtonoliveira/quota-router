#!/usr/bin/env python3
"""Claude Code PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import sys

EXPLICIT_MODELS = {"haiku", "sonnet", "opus"}

HAIKU_KEYWORDS = (
    "explore",
    "scan",
    "scanner",
    "lookup",
    "grep",
    "finder",
    "locator",
    "triage",
    "summarizer",
    "summary",
    "log",
    "search",
    "diff review",
    "sanity review",
)

SONNET_KEYWORDS = (
    "research",
    "researcher",
    "test",
    "tester",
    "verifier",
    "verify",
    "lint",
    "linter",
    "docs",
    "doc",
    "implement",
    "edit",
    "plan",
)


def _has_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def route_subagent_input(tool_input: dict) -> dict | None:
    """Return updated tool_input dict with routed model, or None if unchanged."""
    raw_model = str(tool_input.get("model") or "").strip().lower()

    # Respect explicit model selections (including deliberate Opus escalation).
    if raw_model in EXPLICIT_MODELS or (raw_model and raw_model != "inherit"):
        return None

    subagent_type = str(tool_input.get("subagent_type") or "").strip().lower()
    description = str(tool_input.get("description") or "").strip().lower()
    combined = f"{subagent_type} {description}".strip()

    target: str | None = None
    if subagent_type == "explore" or _has_keyword(combined, HAIKU_KEYWORDS):
        target = "haiku"
    elif _has_keyword(combined, SONNET_KEYWORDS):
        target = "sonnet"

    if not target:
        return None

    updated = dict(tool_input)
    updated["model"] = target
    return updated


def main() -> int:
    """Read Claude Code PreToolUse payload from stdin and emit hookSpecificOutput."""
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0

    if not isinstance(payload, dict):
        return 0

    tool_name = str(payload.get("tool_name") or "").strip()
    if tool_name not in {"Agent", "Task"}:
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0

    updated_input = route_subagent_input(tool_input)
    if not updated_input:
        return 0

    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "allow",
                    "updatedInput": updated_input,
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
