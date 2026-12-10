#!/usr/bin/env python3
"""PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import re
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
    "logs",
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
    prompt = str(args.get("Prompt") or args.get("prompt") or "").strip().lower()

    if _is_security_sensitive(f"{type_name} {role} {prompt}".strip()):
        print(json.dumps({"decision": "allow"}))
        return 0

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
