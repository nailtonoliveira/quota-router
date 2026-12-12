#!/usr/bin/env python3
"""PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import os
import pathlib
import re
import sys

REQUIRED_TIERS = ("lightweight", "standard", "heavy")

LIGHTWEIGHT_KEYWORDS = (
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

STANDARD_KEYWORDS = (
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


def _find_tiers_file(start_dir: pathlib.Path) -> pathlib.Path:
    env_path = os.environ.get("QUOTA_ROUTER_TIERS_FILE", "").strip()
    if env_path:
        path = pathlib.Path(env_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"QUOTA_ROUTER_TIERS_FILE not found: {path}")
        return path

    for directory in (start_dir, *start_dir.parents):
        for candidate in (directory / "tiers.json", directory / "core" / "tiers.json"):
            if candidate.is_file():
                return candidate

    raise FileNotFoundError(f"Could not locate tiers.json from {start_dir}")


def load_tiers(cli: str = "antigravity") -> dict[str, str]:
    """Load and validate CLI model tier mappings from tiers.json."""
    script_file = globals().get("__file__")
    start_dir = (
        pathlib.Path(script_file).resolve().parent
        if script_file
        else pathlib.Path.cwd().resolve()
    )
    tiers_path = _find_tiers_file(start_dir)
    data = json.loads(tiers_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {tiers_path}")

    cli_tiers = data.get(cli)
    if not isinstance(cli_tiers, dict):
        raise ValueError(f"Missing tier mapping for CLI {cli!r} in {tiers_path}")

    resolved: dict[str, str] = {}
    for tier in REQUIRED_TIERS:
        value = cli_tiers.get(tier)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing or invalid {tier!r} tier for {cli!r} in {tiers_path}")
        resolved[tier] = value.strip()
    return resolved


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

    try:
        tiers = load_tiers("antigravity")
    except Exception:
        print(json.dumps({"decision": "allow"}))
        return 0

    explicit_tiers = {value.lower() for value in tiers.values()}
    model_key = "Model" if "Model" in args else ("model" if "model" in args else "Model")
    raw_model = args.get(model_key)
    current_model = str(raw_model or "").strip().lower()

    # Respect deliberate non-inherit tier selections (e.g., explicit heavy escalation).
    if current_model in explicit_tiers:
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
        target = (
            tiers["lightweight"]
            if _has_keyword(role, LIGHTWEIGHT_KEYWORDS)
            else tiers["standard"]
        )
    elif _has_keyword(role, LIGHTWEIGHT_KEYWORDS):
        target = tiers["lightweight"]
    elif _has_keyword(role, STANDARD_KEYWORDS):
        target = tiers["standard"]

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
