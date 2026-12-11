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
  echo "  ✓ Claude Code skill, hook, and CLAUDE.md policy installed (v$VERSION)."
  echo "  ℹ See adapters/claude-code/README.md to wire the PreToolUse hook in ~/.claude/settings.json."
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
  shift 3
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

check_all_selected() {
  local ok=true
  echo "Checking Quota Router installation (expected version: ${VERSION:-unknown})..."

  if [[ "$TARGET_ANTIGRAVITY" == true ]]; then
    local dst="$HOME/.gemini/config/plugins/quota-router"
    check_target "antigravity" "$dst/VERSION" "" \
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
    local base="$HOME/.claude"
    check_target "claude-code" "$base/skills/goat-router/VERSION" "$base/CLAUDE.md" \
      "$base/skills/goat-router/SKILL.md" \
      "$base/skills/goat-router/VERSION" \
      "$base/hooks/enforce_subagent_model.py" \
      "$base/hooks/tiers.json" || ok=false
  fi

  if [[ "$TARGET_CODEX" == true ]]; then
    local base="$HOME/.codex"
    check_target "codex" "$base/skills/goat-router/VERSION" "$base/AGENTS.md" \
      "$base/skills/goat-router/SKILL.md" \
      "$base/skills/goat-router/VERSION" || ok=false
  fi

  if [[ "$TARGET_OPENCODE" == true ]]; then
    local base="$HOME/.config/opencode"
    check_target "opencode" "$base/skills/goat-router/VERSION" "$base/AGENTS.md" \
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
