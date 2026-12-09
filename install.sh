#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=false
INSTALL_ANTIGRAVITY=false
INSTALL_CLAUDE_CODE=false
INSTALL_CODEX=false
INSTALL_OPENCODE=false

usage() {
  cat <<'EOF'
Quota Router Installer

Usage:
  ./install.sh [OPTIONS]

Options:
  --antigravity   Install native Antigravity (agy) plugin (~/.gemini/config/plugins/quota-router)
  --claude-code   Install Claude Code skill, hook, and CLAUDE.md policy (~/.claude)
  --codex         Install OpenAI Codex CLI skill and AGENTS.md policy (~/.codex)
  --opencode      Install OpenCode skill and AGENTS.md policy (~/.config/opencode)
  --all           Install adapters for all supported CLIs
  --dry-run       Show what would be installed without modifying files
  -h, --help      Show this help message
EOF
}

if [[ $# -eq 0 ]]; then
  usage
  exit 1
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --antigravity) INSTALL_ANTIGRAVITY=true ;;
    --claude-code) INSTALL_CLAUDE_CODE=true ;;
    --codex) INSTALL_CODEX=true ;;
    --opencode) INSTALL_OPENCODE=true ;;
    --all)
      INSTALL_ANTIGRAVITY=true
      INSTALL_CLAUDE_CODE=true
      INSTALL_CODEX=true
      INSTALL_OPENCODE=true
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

run_cmd() {
  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

append_managed_block() {
  local src_file="$1"
  local dst_file="$2"
  local start_marker="<!-- quota-router:start -->"
  local end_marker="<!-- quota-router:end -->"

  if [[ "$DRY_RUN" == true ]]; then
    echo "[dry-run] upsert managed policy block from $src_file -> $dst_file"
    return
  fi

  mkdir -p "$(dirname "$dst_file")"
  touch "$dst_file"

  python3 - "$src_file" "$dst_file" "$start_marker" "$end_marker" <<'PY'
import pathlib, re, sys

src, dst, start, end = sys.argv[1:5]
block = f"{start}\n{pathlib.Path(src).read_text(encoding='utf-8').strip()}\n{end}\n"
dst_path = pathlib.Path(dst)
existing = dst_path.read_text(encoding="utf-8")

pattern = re.compile(re.escape(start) + r".*?" + re.escape(end) + r"\n?", re.DOTALL)
if pattern.search(existing):
    updated = pattern.sub(block, existing, count=1)
else:
    sep = "\n\n" if existing.strip() else ""
    updated = existing.rstrip() + sep + block

dst_path.write_text(updated, encoding="utf-8")
PY
}

install_antigravity() {
  local dst="$HOME/.gemini/config/plugins/quota-router"
  local src="$REPO_DIR/adapters/antigravity"
  echo "Installing Antigravity plugin -> $dst"

  run_cmd mkdir -p "$dst/rules" "$dst/scripts" "$dst/skills/goat-router/scripts"
  run_cmd cp "$src/plugin.json" "$dst/plugin.json"
  run_cmd cp "$src/hooks.json" "$dst/hooks.json"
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
  echo "  ✓ Antigravity plugin installed."
}

install_claude_code() {
  local base="$HOME/.claude"
  local src="$REPO_DIR/adapters/claude-code"
  echo "Installing Claude Code adapter -> $base"

  run_cmd mkdir -p "$base/skills/goat-router" "$base/hooks"
  run_cmd cp "$src/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  run_cmd cp "$src/hooks/enforce_subagent_model.py" "$base/hooks/enforce_subagent_model.py"
  run_cmd chmod +x "$base/hooks/enforce_subagent_model.py"
  append_managed_block "$src/CLAUDE.md" "$base/CLAUDE.md"
  echo "  ✓ Claude Code skill, hook, and CLAUDE.md policy installed."
  echo "  ℹ See adapters/claude-code/README.md to wire the PreToolUse hook in ~/.claude/settings.json."
}

install_codex() {
  local base="$HOME/.codex"
  local src="$REPO_DIR/adapters/codex"
  echo "Installing Codex CLI adapter -> $base"

  run_cmd mkdir -p "$base/skills/goat-router"
  run_cmd cp "$REPO_DIR/core/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  append_managed_block "$src/AGENTS.md" "$base/AGENTS.md"
  echo "  ✓ Codex CLI skill and AGENTS.md policy installed."
}

install_opencode() {
  local base="$HOME/.config/opencode"
  local src="$REPO_DIR/adapters/opencode"
  echo "Installing OpenCode adapter -> $base"

  run_cmd mkdir -p "$base/skills/goat-router"
  run_cmd cp "$REPO_DIR/core/skills/goat-router/SKILL.md" "$base/skills/goat-router/SKILL.md"
  append_managed_block "$src/AGENTS.md" "$base/AGENTS.md"
  echo "  ✓ OpenCode skill and AGENTS.md policy installed."
}

[[ "$INSTALL_ANTIGRAVITY" == true ]] && install_antigravity
[[ "$INSTALL_CLAUDE_CODE" == true ]] && install_claude_code
[[ "$INSTALL_CODEX" == true ]] && install_codex
[[ "$INSTALL_OPENCODE" == true ]] && install_opencode

echo "Done."
