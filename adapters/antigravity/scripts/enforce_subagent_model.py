#!/usr/bin/env python3
"""PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import sys

EXPLICIT_TIERS = {"flash_lite", "flash", "pro"}

FLASH_LITE_KEYWORDS = (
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
)

FLASH_KEYWORDS = (
    "research",
    "researcher",
    "search",
    "explore",
    "explorer",
    "test",
    "tester",
    "verifier",
    "verify",
    "lint",
    "linter",
    "docs",
    "doc",
)


def _has_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def main() -> int:
    """Read PreToolUse payload from stdin and emit allow/overwrite JSON."""
    try:
        payload = json.load(sys.stdin)
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return 0

    if not isinstance(payload, dict):
        print(json.dumps({"decision": "allow"}))
        return 0

    tool_call = payload.get("toolCall")
    args = tool_call.get("args") if isinstance(tool_call, dict) else None
    if not isinstance(args, dict):
        print(json.dumps({"decision": "allow"}))
        return 0

    model_key = "Model" if "Model" in args else ("model" if "model" in args else "Model")
    raw_model = args.get(model_key)
    current_model = str(raw_model or "").strip().lower()

    # Respect deliberate non-inherit tier selections (e.g., explicit pro escalation).
    if current_model in EXPLICIT_TIERS:
        print(json.dumps({"decision": "allow"}))
        return 0

    if current_model not in {"", "inherit"}:
        print(json.dumps({"decision": "allow"}))
        return 0

    type_name = str(args.get("TypeName") or args.get("typeName") or "").strip().lower()
    role = str(args.get("Role") or args.get("role") or "").strip().lower()

    target: str | None = None
    if type_name == "research":
        target = "flash_lite" if _has_keyword(role, FLASH_LITE_KEYWORDS) else "flash"
    elif _has_keyword(role, FLASH_LITE_KEYWORDS):
        target = "flash_lite"
    elif _has_keyword(role, FLASH_KEYWORDS):
        target = "flash"

    if not target:
        print(json.dumps({"decision": "allow"}))
        return 0

    previous_label = str(raw_model).strip() if raw_model else "unset"
    print(
        json.dumps(
            {
                "decision": "allow",
                "reason": (
                    f"quota-router: set subagent {model_key} from {previous_label} "
                    f"to {target} to preserve session quota"
                ),
                "overwrite": {model_key: target},
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
