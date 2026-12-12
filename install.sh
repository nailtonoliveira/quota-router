#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=false
MODE="install"
TARGET_ANTIGRAVITY=false
TARGET_CLAUDE_CODE=false
TARGET_CODEX=false
TARGET_OPENCODE=false
START_MARKER="<!-- quota-router:start -->"
END_MARKER="<!-- quota-router:end -->"
VERSION=""

usage() {
  cat <<'EOF'
Quota Router Installer

Usage:
  ./install.sh [OPTIONS]

Options:
  --antigravity   Target native Antigravity (agy) plugin (~/.gemini/config/plugins/quota-router)
  --claude-code   Target Claude Code skill, hook, and CLAUDE.md policy (~/.claude)
  --codex         Target OpenAI Codex CLI skill and AGENTS.md policy (~/.codex)
  --opencode      Target OpenCode skill and AGENTS.md policy (~/.config/opencode)
  --all           Target all supported CLIs
  --uninstall     Uninstall selected targets and restore backups / strip managed blocks
  --check         Verify installation status and VERSION without modifying files
  --dry-run       Show what would be changed without modifying files
  -h, --help      Show this help message
EOF
}

if [[ $# -eq 0 ]]; then
  usage
  exit 1
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --antigravity) TARGET_ANTIGRAVITY=true ;;
    --claude-code) TARGET_CLAUDE_CODE=true ;;
    --codex) TARGET_CODEX=true ;;
    --opencode) TARGET_OPENCODE=true ;;
    --all)
      TARGET_ANTIGRAVITY=true
      TARGET_CLAUDE_CODE=true
      TARGET_CODEX=true
      TARGET_OPENCODE=true
      ;;
    --uninstall)
      if [[ "$MODE" == "check" ]]; then
        echo "Error: --uninstall cannot be combined with --check." >&2
        exit 1
      fi
      MODE="uninstall"
      ;;
    --check)
      if [[ "$MODE" == "uninstall" ]]; then
        echo "Error: --check cannot be combined with --uninstall." >&2
        exit 1
      fi
      MODE="check"
      ;;
    --dry-run) DRY_RUN=true ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage
      exit 1
      ;;
  esac
  shift
done

if [[ "$TARGET_ANTIGRAVITY" == false && "$TARGET_CLAUDE_CODE" == false && "$TARGET_CODEX" == false && "$TARGET_OPENCODE" == false ]]; then
  if [[ "$MODE" == "check" ]]; then
    TARGET_ANTIGRAVITY=true
    TARGET_CLAUDE_CODE=true
    TARGET_CODEX=true
    TARGET_OPENCODE=true
  else
    echo "Error: select at least one target (--antigravity, --claude-code, --codex, --opencode, or --all)." >&2
    usage
    exit 1
  fi
fi

validate_python() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 (>= 3.10) is required but was not found on PATH." >&2
    exit 1
  fi

  local py_ver
  py_ver="$(python3 -c 'import sys; sys.stdout.write(".".join(map(str, sys.version_info[:3])))' 2>/dev/null || true)"
  if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    echo "Error: Python 3.10+ is required (found ${py_ver:-unknown})." >&2
    exit 1
  fi
}

resolve_version() {
  local version_file="$REPO_DIR/VERSION"
  if [[ -f "$version_file" ]]; then
    VERSION="$(tr -d '[:space:]' < "$version_file")"
    if [[ -z "$VERSION" ]]; then
      echo "Error: $version_file is empty." >&2
      exit 1
    fi
  else
    VERSION="0.1.0"
    if [[ "$MODE" == "install" ]]; then
      if [[ "$DRY_RUN" == true ]]; then
        echo "[dry-run] create $version_file ($VERSION)"
      else
        printf '%s\n' "$VERSION" > "$version_file"
      fi
    fi
  fi
}

run_cmd() {
  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

write_version_file() {
  local dst_file="$1"
  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] write VERSION ($VERSION) -> $dst_file"
  else
    printf '%s\n' "$VERSION" > "$dst_file"
  fi
}

backup_target() {
  local target="$1"
  local already_installed="${2:-false}"
  local backup="${target}.bak"

  if [[ ! -e "$target" || -e "$backup" || "$already_installed" == true ]]; then
    return 0
  fi

  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] backup $target -> $backup"
  else
    cp -a "$target" "$backup"
  fi
}

backup_policy_file() {
  local target="$1"
  local backup="${target}.bak"

  if [[ ! -e "$target" || -e "$backup" ]]; then
    return 0
  fi

  if grep -Fq "$START_MARKER" "$target" 2>/dev/null; then
    return 0
  fi

  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] backup $target -> $backup"
  else
    cp -a "$target" "$backup"
  fi
}

remove_and_restore_target() {
  local target="$1"
  local backup="${target}.bak"

  if [[ -e "$target" ]]; then
    if [[ "$DRY_RUN" == true ]]; then
      echo "[dry-run] remove $target"
    else
      rm -rf "$target"
    fi
  fi

  if [[ -e "$backup" ]]; then
    if [[ "$DRY_RUN" == true ]]; then
      echo "[dry-run] restore $backup -> $target"
    else
      mkdir -p "$(dirname "$target")"
      mv "$backup" "$target"
    fi
  fi
}

remove_and_restore_if_owned() {
  local target="$1"
  local repo_copy="$2"
  local marker="$3"

  if [[ -e "${target}.bak" || -f "$marker" ]] || { [[ -f "$target" && -f "$repo_copy" ]] && cmp -s "$target" "$repo_copy"; }; then
    remove_and_restore_target "$target"
  fi
}

append_managed_block() {
  local src_file="$1"
  local dst_file="$2"

  backup_policy_file "$dst_file"

  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] upsert managed policy block from $src_file -> $dst_file"
    return
  fi

  mkdir -p "$(dirname "$dst_file")"
  touch "$dst_file"

  python3 - "$src_file" "$dst_file" "$START_MARKER" "$END_MARKER" <<'PY'
import pathlib, re, sys

src, dst, start, end = sys.argv[1:5]
block = f"{start}\n{pathlib.Path(src).read_text(encoding='utf-8').strip()}\n{end}\n"
dst_path = pathlib.Path(dst)
existing = dst_path.read_text(encoding="utf-8")

pattern = re.compile(re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.DOTALL)
if pattern.search(existing):
    updated = pattern.sub(lambda _: block, existing, count=1)
else:
    sep = "\n\n" if existing.strip() else ""
    updated = existing.rstrip() + sep + block

dst_path.write_text(updated, encoding="utf-8")
PY
}

uninstall_policy_file() {
  local dst_file="$1"
  local backup="${dst_file}.bak"

  if [[ -e "$backup" ]]; then
    if [[ "$DRY_RUN" == true ]]; then
      echo "[dry-run] restore $backup -> $dst_file"
    else
      mv "$backup" "$dst_file"
    fi
    return 0
  fi

  if [[ ! -f "$dst_file" ]]; then
    return 0
  fi

  if [[ "$DRY_RUN" == true ]]; then
    if grep -Fq "$START_MARKER" "$dst_file" 2>/dev/null; then
      echo "[dry-run] strip managed policy block from $dst_file"
    fi
    return 0
  fi

  python3 - "$dst_file" "$START_MARKER" "$END_MARKER" <<'PY'
import pathlib, re, sys

dst, start, end = sys.argv[1:4]
dst_path = pathlib.Path(dst)
existing = dst_path.read_text(encoding="utf-8")
pattern = re.compile(re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.DOTALL)
if not pattern.search(existing):
    sys.exit(0)

updated = pattern.sub("", existing, count=1)
if not updated.strip():
    dst_path.unlink()
else:
    updated = re.sub(r"\n{3,}", "\n\n", updated).strip("\n") + "\n"
    dst_path.write_text(updated, encoding="utf-8")
PY
}

manage_claude_settings() {
  local action="$1"
  local settings_file="$2"
  local backup_file="${settings_file}.bak"

  if [[ "$action" == "uninstall" && -e "$backup_file" ]]; then
    if [[ "$DRY_RUN" == true ]]; then
      echo "[dry-run] restore $backup_file -> $settings_file"
    else
      mkdir -p "$(dirname "$settings_file")"
      mv "$backup_file" "$settings_file"
    fi
    return 0
  fi

  if [[ ( "$action" == "uninstall" || "$action" == "validate" ) && ! -e "$settings_file" ]]; then
    return 0
  fi

  python3 - "$action" "$settings_file" "$backup_file" "$DRY_RUN" <<'PY'
import copy
import json
import os
import pathlib
import re
import shlex
import shutil
import sys

action, settings_raw, backup_raw, dry_run_raw = sys.argv[1:5]
dry_run = dry_run_raw == "true"
settings_path = pathlib.Path(settings_raw)
backup_path = pathlib.Path(backup_raw)

HOOK_COMMAND = "python3 ~/.claude/hooks/enforce_subagent_model.py"
QUOTA_HOOK = {"type": "command", "command": HOOK_COMMAND}
QUOTA_ENTRY = {"matcher": "Agent|Task", "hooks": [QUOTA_HOOK]}
MANAGED_HOOK_PATH = (
    pathlib.Path.home() / ".claude" / "hooks" / "enforce_subagent_model.py"
).resolve(strict=False)


def _is_env_assignment(token: str) -> bool:
    name, sep, _ = token.partition("=")
    return bool(sep) and name.isidentifier()


def _extract_command_target(command: str) -> str | None:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None

    idx = 0
    while idx < len(tokens) and _is_env_assignment(tokens[idx]):
        idx += 1
    if idx >= len(tokens):
        return None

    if os.path.basename(tokens[idx]) == "env":
        idx += 1
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "--":
                idx += 1
                break
            if tok.startswith("-") or _is_env_assignment(tok):
                idx += 1
                continue
            break
        if idx >= len(tokens):
            return None

    if os.path.basename(tokens[idx]).startswith("python"):
        idx += 1
        while idx < len(tokens):
            tok = tokens[idx]
            if tok == "--":
                idx += 1
                break
            if tok in ("-c", "-m") or tok.startswith(("-c", "-m")):
                return None
            if tok in ("-W", "-X") and idx + 1 < len(tokens):
                idx += 2
                continue
            if tok.startswith("-"):
                idx += 1
                continue
            break
        if idx >= len(tokens):
            return None

    return tokens[idx]


def is_quota_hook_item(item: object) -> bool:
    if not isinstance(item, dict) or item.get("type") != "command":
        return False
    cmd = item.get("command")
    if not isinstance(cmd, str):
        return False
    target = _extract_command_target(cmd)
    if target is None:
        return False
    expanded = os.path.expanduser(os.path.expandvars(target))
    return pathlib.Path(expanded).resolve(strict=False) == MANAGED_HOOK_PATH


def entry_has_quota_hook(entry: object) -> bool:
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("hooks"), list)
        and any(is_quota_hook_item(item) for item in entry["hooks"])
    )


def matcher_covers_agent_and_task(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    matcher = entry.get("matcher")
    if not isinstance(matcher, str):
        return False
    try:
        return (
            re.fullmatch(matcher, "Agent") is not None
            and re.fullmatch(matcher, "Task") is not None
        )
    except re.error:
        return False


def load_settings() -> dict:
    try:
        raw = settings_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON in {settings_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object root in {settings_path}")
    if "hooks" in data and not isinstance(data["hooks"], dict):
        raise ValueError(f"expected 'hooks' to be a JSON object in {settings_path}")
    hooks = data.get("hooks")
    if isinstance(hooks, dict) and "PreToolUse" in hooks and not isinstance(hooks["PreToolUse"], list):
        raise ValueError(f"expected 'hooks.PreToolUse' to be a JSON array in {settings_path}")
    return data


if action == "check":
    if not settings_path.is_file():
        print(f"missing settings.json: {settings_path}")
        sys.exit(1)
    try:
        data = load_settings()
    except ValueError as exc:
        print(str(exc))
        sys.exit(1)
    pre_tool_use = data.get("hooks", {}).get("PreToolUse", [])
    if not any(
        entry_has_quota_hook(entry) and matcher_covers_agent_and_task(entry)
        for entry in pre_tool_use
    ):
        print(f"missing or incomplete PreToolUse Agent|Task hook in {settings_path}")
        sys.exit(1)
    sys.exit(0)

if action == "validate":
    if settings_path.exists():
        try:
            load_settings()
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
    sys.exit(0)

if action == "install":
    if not settings_path.exists():
        data = {"hooks": {"PreToolUse": [QUOTA_ENTRY]}}
        if dry_run:
            print(f"[dry-run] create {settings_path} with Quota Router PreToolUse hook")
            sys.exit(0)
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        sys.exit(0)

    try:
        data = load_settings()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    original_data = copy.deepcopy(data)
    hooks = data.setdefault("hooks", {})
    pre_tool_use = hooks.setdefault("PreToolUse", [])

    new_pre_tool_use = []
    canonical_present = False
    for entry in pre_tool_use:
        if not entry_has_quota_hook(entry):
            new_pre_tool_use.append(entry)
            continue

        if entry.get("matcher") == "Agent|Task":
            updated_hooks = []
            entry_quota_added = False
            for item in entry["hooks"]:
                if is_quota_hook_item(item):
                    if not canonical_present and not entry_quota_added:
                        updated_hooks.append(QUOTA_HOOK)
                        canonical_present = True
                        entry_quota_added = True
                else:
                    updated_hooks.append(item)
            if updated_hooks:
                updated_entry = dict(entry)
                updated_entry["hooks"] = updated_hooks
                new_pre_tool_use.append(updated_entry)
        else:
            remaining_hooks = [
                item for item in entry["hooks"] if not is_quota_hook_item(item)
            ]
            if remaining_hooks:
                updated_entry = dict(entry)
                updated_entry["hooks"] = remaining_hooks
                new_pre_tool_use.append(updated_entry)

    if not canonical_present:
        new_pre_tool_use.append(QUOTA_ENTRY)

    hooks["PreToolUse"] = new_pre_tool_use
    changed = data != original_data

    if dry_run:
        if changed:
            if not backup_path.exists():
                print(f"[dry-run] backup {settings_path} -> {backup_path}")
            print(f"[dry-run] merge Quota Router PreToolUse hook into {settings_path}")
        else:
            print(f"[dry-run] Quota Router PreToolUse hook already registered in {settings_path}")
        sys.exit(0)

    if changed:
        if not backup_path.exists():
            shutil.copy2(settings_path, backup_path)
        settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    sys.exit(0)

if action == "uninstall":
    if not settings_path.exists():
        sys.exit(0)
    try:
        data = load_settings()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    hooks = data.get("hooks")
    if not hooks or "PreToolUse" not in hooks:
        sys.exit(0)

    pre_tool_use = hooks["PreToolUse"]
    new_pre_tool_use = []
    changed = False
    for entry in pre_tool_use:
        if not entry_has_quota_hook(entry):
            new_pre_tool_use.append(entry)
            continue
        changed = True
        remaining_hooks = [item for item in entry["hooks"] if not is_quota_hook_item(item)]
        if remaining_hooks:
            updated_entry = dict(entry)
            updated_entry["hooks"] = remaining_hooks
            new_pre_tool_use.append(updated_entry)

    if not changed:
        sys.exit(0)

    if new_pre_tool_use:
        hooks["PreToolUse"] = new_pre_tool_use
    else:
        del hooks["PreToolUse"]
        if not hooks:
            del data["hooks"]

    if dry_run:
        if not data:
            print(f"[dry-run] remove empty {settings_path}")
        else:
            print(f"[dry-run] remove Quota Router PreToolUse hook from {settings_path}")
        sys.exit(0)

    if not data:
        settings_path.unlink()
    else:
        settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    sys.exit(0)
PY
}

install_antigravity() {
  local dst="$HOME/.gemini/config/plugins/quota-router"
  local src="$REPO_DIR/adapters/antigravity"
  local already_installed=false
  [[ -f "$dst/VERSION" ]] && already_installed=true
  echo "Installing Antigravity plugin -> $dst"

  backup_target "$dst" "$already_installed"
  run_cmd mkdir -p "$dst/rules" "$dst/scripts" "$dst/skills/goat-router/scripts"
  run_cmd cp "$src/plugin.json" "$dst/plugin.json"
  run_cmd cp "$src/hooks.json" "$dst/hooks.json"
  run_cmd cp "$REPO_DIR/core/tiers.json" "$dst/tiers.json"
  run_cmd cp "$src/rules/AGENTS.md" "$dst/rules/AGENTS.md"
  run_cmd cp "$src/scripts/enforce_subagent_model.py" "$dst/scripts/enforce_subagent_model.py"
  run_cmd chmod +x "$dst/scripts/enforce_subagent_model.py"
  run_cmd cp "$src/skills/goat-router/scripts/goat_pipeline.py" "$dst/skills/goat-router/scripts/goat_pipeline.py"

  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] render $src/skills/goat-router/SKILL.md ({{PLUGIN_DIR}} -> $dst) -> $dst/skills/goat-router/SKILL.md"
  else
    python3 - "$src/skills/goat-router/SKILL.md" "$dst/skills/goat-router/SKILL.md" "$dst" <<'PY'
import pathlib, sys
src, dst, plugin_dir = sys.argv[1:4]
text = pathlib.Path(src).read_text(encoding="utf-8").replace("{{PLUGIN_DIR}}", plugin_dir)
pathlib.Path(dst).write_text(text, encoding="utf-8")
PY
  fi
  write_version_file "$dst/VERSION"
  echo "  ✓ Antigravity plugin installed (v$VERSION)."
}

install_claude_code() {
  local base="$HOME/.claude"
  local src="$REPO_DIR/adapters/claude-code"
  local already_installed=false
  [[ -f "$base/skills/goat-router/VERSION" ]] && already_installed=true
  echo "Installing Claude Code adapter -> $base"

  manage_claude_settings validate "$base/settings.json"
  backup_target "$base/skills/goat-router" "$already_installed"
  backup_target "$base/hooks/enforce_subagent_model.py" "$already_installed"
  backup_target "$base/hooks/tiers.json" "$already_installed"
  run_cmd mkdir -p "$base/skills/goat-router" "$base/hooks"
  run_cmd cp "$src/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  write_version_file "$base/skills/goat-router/VERSION"
  run_cmd cp "$src/hooks/enforce_subagent_model.py" "$base/hooks/enforce_subagent_model.py"
  run_cmd chmod +x "$base/hooks/enforce_subagent_model.py"
  run_cmd cp "$REPO_DIR/core/tiers.json" "$base/hooks/tiers.json"
  append_managed_block "$src/CLAUDE.md" "$base/CLAUDE.md"
  manage_claude_settings install "$base/settings.json"
  echo "  ✓ Claude Code skill, hook, CLAUDE.md policy, and settings.json hook installed (v$VERSION)."
}

install_codex() {
  local base="$HOME/.codex"
  local src="$REPO_DIR/adapters/codex"
  local already_installed=false
  [[ -f "$base/skills/goat-router/VERSION" ]] && already_installed=true
  echo "Installing Codex CLI adapter -> $base"

  backup_target "$base/skills/goat-router" "$already_installed"
  run_cmd mkdir -p "$base/skills/goat-router"
  run_cmd cp "$REPO_DIR/core/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  write_version_file "$base/skills/goat-router/VERSION"
  append_managed_block "$src/AGENTS.md" "$base/AGENTS.md"
  echo "  ✓ Codex CLI skill and AGENTS.md policy installed (v$VERSION)."
}

install_opencode() {
  local base="$HOME/.config/opencode"
  local src="$REPO_DIR/adapters/opencode"
  local already_installed=false
  [[ -f "$base/skills/goat-router/VERSION" ]] && already_installed=true
  echo "Installing OpenCode adapter -> $base"

  backup_target "$base/skills/goat-router" "$already_installed"
  run_cmd mkdir -p "$base/skills/goat-router"
  run_cmd cp "$REPO_DIR/core/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  write_version_file "$base/skills/goat-router/VERSION"
  append_managed_block "$src/AGENTS.md" "$base/AGENTS.md"
  echo "  ✓ OpenCode skill and AGENTS.md policy installed (v$VERSION)."
}

uninstall_antigravity() {
  local dst="$HOME/.gemini/config/plugins/quota-router"
  echo "Uninstalling Antigravity plugin -> $dst"
  remove_and_restore_target "$dst"
  echo "  ✓ Antigravity plugin uninstalled."
}

uninstall_claude_code() {
  local base="$HOME/.claude"
  local marker="$base/skills/goat-router/VERSION"
  echo "Uninstalling Claude Code adapter -> $base"
  remove_and_restore_if_owned \
    "$base/hooks/enforce_subagent_model.py" \
    "$REPO_DIR/adapters/claude-code/hooks/enforce_subagent_model.py" \
    "$marker"
  remove_and_restore_if_owned \
    "$base/hooks/tiers.json" \
    "$REPO_DIR/core/tiers.json" \
    "$marker"
  remove_and_restore_target "$base/skills/goat-router"
  uninstall_policy_file "$base/CLAUDE.md"
  manage_claude_settings uninstall "$base/settings.json"
  echo "  ✓ Claude Code adapter uninstalled."
}

uninstall_codex() {
  local base="$HOME/.codex"
  echo "Uninstalling Codex CLI adapter -> $base"
  remove_and_restore_target "$base/skills/goat-router"
  uninstall_policy_file "$base/AGENTS.md"
  echo "  ✓ Codex CLI adapter uninstalled."
}

uninstall_opencode() {
  local base="$HOME/.config/opencode"
  echo "Uninstalling OpenCode adapter -> $base"
  remove_and_restore_target "$base/skills/goat-router"
  uninstall_policy_file "$base/AGENTS.md"
  echo "  ✓ OpenCode adapter uninstalled."
}

check_target() {
  local name="$1"
  local version_file="$2"
  local policy_file="$3"
  local extra_error="$4"
  shift 4
  local required_files=("$@")
  local missing=()

  for f in "${required_files[@]}"; do
    if [[ ! -f "$f" ]]; then
      missing+=("missing file: $f")
    fi
  done

  if [[ -n "$policy_file" ]]; then
    if [[ ! -f "$policy_file" ]]; then
      missing+=("missing policy file: $policy_file")
    elif ! grep -Fq "$START_MARKER" "$policy_file" 2>/dev/null || ! grep -Fq "$END_MARKER" "$policy_file" 2>/dev/null; then
      missing+=("missing managed block in $policy_file")
    fi
  fi

  if [[ -n "$extra_error" ]]; then
    missing+=("$extra_error")
  fi

  local installed_ver=""
  if [[ -f "$version_file" ]]; then
    installed_ver="$(tr -d '[:space:]' < "$version_file")"
  fi
  if [[ -z "$installed_ver" ]]; then
    missing+=("missing VERSION: $version_file")
  elif [[ -n "$VERSION" && "$installed_ver" != "$VERSION" ]]; then
    missing+=("version mismatch: installed $installed_ver != expected $VERSION")
  fi

  if [[ ${#missing[@]} -eq 0 ]]; then
    echo "  ✓ $name: installed (version $installed_ver)"
    return 0
  else
    echo "  ✗ $name: not installed or incomplete (${missing[*]})"
    return 1
  fi
}

check_claude_code() {
  local base="$HOME/.claude"
  local settings_err=""
  settings_err="$(manage_claude_settings check "$base/settings.json" 2>&1)" || true
  check_target "claude-code" "$base/skills/goat-router/VERSION" "$base/CLAUDE.md" "$settings_err" \
    "$base/skills/goat-router/SKILL.md" \
    "$base/skills/goat-router/VERSION" \
    "$base/hooks/enforce_subagent_model.py" \
    "$base/hooks/tiers.json"
}

check_all_selected() {
  local ok=true
  echo "Checking Quota Router installation (expected version: ${VERSION:-unknown})..."

  if [[ "$TARGET_ANTIGRAVITY" == true ]]; then
    local dst="$HOME/.gemini/config/plugins/quota-router"
    check_target "antigravity" "$dst/VERSION" "" "" \
      "$dst/plugin.json" \
      "$dst/hooks.json" \
      "$dst/tiers.json" \
      "$dst/rules/AGENTS.md" \
      "$dst/scripts/enforce_subagent_model.py" \
      "$dst/skills/goat-router/SKILL.md" \
      "$dst/skills/goat-router/scripts/goat_pipeline.py" \
      "$dst/VERSION" || ok=false
  fi

  if [[ "$TARGET_CLAUDE_CODE" == true ]]; then
    check_claude_code || ok=false
  fi

  if [[ "$TARGET_CODEX" == true ]]; then
    local base="$HOME/.codex"
    check_target "codex" "$base/skills/goat-router/VERSION" "$base/AGENTS.md" "" \
      "$base/skills/goat-router/SKILL.md" \
      "$base/skills/goat-router/VERSION" || ok=false
  fi

  if [[ "$TARGET_OPENCODE" == true ]]; then
    local base="$HOME/.config/opencode"
    check_target "opencode" "$base/skills/goat-router/VERSION" "$base/AGENTS.md" "" \
      "$base/skills/goat-router/SKILL.md" \
      "$base/skills/goat-router/VERSION" || ok=false
  fi

  if [[ "$ok" == true ]]; then
    return 0
  fi
  return 1
}

validate_python
resolve_version

case "$MODE" in
  install)
    [[ "$TARGET_ANTIGRAVITY" == true ]] && install_antigravity
    [[ "$TARGET_CLAUDE_CODE" == true ]] && install_claude_code
    [[ "$TARGET_CODEX" == true ]] && install_codex
    [[ "$TARGET_OPENCODE" == true ]] && install_opencode
    echo "Done."
    ;;
  uninstall)
    [[ "$TARGET_ANTIGRAVITY" == true ]] && uninstall_antigravity
    [[ "$TARGET_CLAUDE_CODE" == true ]] && uninstall_claude_code
    [[ "$TARGET_CODEX" == true ]] && uninstall_codex
    [[ "$TARGET_OPENCODE" == true ]] && uninstall_opencode
    echo "Done."
    ;;
  check)
    check_all_selected
    ;;
esac
