#!/usr/bin/env python3
"""Claude Code PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import re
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
    "logs",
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


SECURITY_BLOCKLIST_RE = re.compile(
    r"\b(?:security|securities|audit(?:s|ed|ing|or|ors)?|"
    r"auth(?:enticat(?:e|ed|es|ing|ion)|oriz(?:e|ed|es|ing|ation)|n|z)?|"
    r"crypto(?:graphy|graphic)?|payments?)\b",
    re.IGNORECASE,
)


def _has_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    if not text:
        return False
    return any(re.search(rf"\b{re.escape(kw)}\b", text, re.IGNORECASE) for kw in keywords)


def _is_security_sensitive(text: str) -> bool:
    return bool(text and SECURITY_BLOCKLIST_RE.search(text))


def route_subagent_input(tool_input: dict) -> dict | None:
    """Return updated tool_input dict with routed model, or None if unchanged."""
    raw_model = str(tool_input.get("model") or "").strip().lower()

    # Respect explicit model selections (including deliberate Opus escalation).
    if raw_model in EXPLICIT_MODELS or (raw_model and raw_model != "inherit"):
        return None

    subagent_type = str(tool_input.get("subagent_type") or "").strip().lower()
    description = str(tool_input.get("description") or "").strip().lower()
    prompt = str(tool_input.get("prompt") or "").strip().lower()

    if _is_security_sensitive(f"{subagent_type} {description} {prompt}".strip()):
        return None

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
