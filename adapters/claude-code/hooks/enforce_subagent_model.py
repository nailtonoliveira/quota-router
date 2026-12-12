#!/usr/bin/env python3
"""Claude Code PreToolUse hook that enforces cost-aware subagent model tiers."""

import json
import os
import pathlib
import re
import sys

REQUIRED_TIERS = ("lightweight", "standard", "heavy")

LIGHTWEIGHT_KEYWORDS = (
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

STANDARD_KEYWORDS = (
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


def load_tiers(cli: str = "claude-code") -> dict[str, str]:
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


def route_subagent_input(tool_input: dict) -> dict | None:
    """Return updated tool_input dict with routed model, or None if unchanged."""
    tiers = load_tiers("claude-code")
    explicit_models = {value.lower() for value in tiers.values()}
    raw_model = str(tool_input.get("model") or "").strip().lower()

    # Respect explicit model selections (including deliberate heavy escalation).
    if raw_model in explicit_models or (raw_model and raw_model != "inherit"):
        return None

    subagent_type = str(tool_input.get("subagent_type") or "").strip().lower()
    description = str(tool_input.get("description") or "").strip().lower()
    prompt = str(tool_input.get("prompt") or "").strip().lower()

    if _is_security_sensitive(f"{subagent_type} {description} {prompt}".strip()):
        return None

    combined = f"{subagent_type} {description}".strip()

    target: str | None = None
    if subagent_type == "explore" or _has_keyword(combined, LIGHTWEIGHT_KEYWORDS):
        target = tiers["lightweight"]
    elif _has_keyword(combined, STANDARD_KEYWORDS):
        target = tiers["standard"]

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

    try:
        updated_input = route_subagent_input(tool_input)
    except Exception:
        return 0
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
