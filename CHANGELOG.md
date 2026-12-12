# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Initial multi-CLI `quota-router` and `goat-router` architecture (`core/` + adapters for Antigravity, Claude Code, Codex CLI, and OpenCode).
- Centralized model tier mappings in `core/tiers.json` with runtime discovery and env overrides (`#18`).
- Reversible `install.sh` with `--uninstall`, `--check`, `--dry-run`, `.bak` backups, Python >= 3.10 validation, `VERSION` tracking (`#3`), and safe Claude Code `~/.claude/settings.json` `PreToolUse` hook merging (`#19`).
- Self-contained Agensi.io skill package (`adapters/agensi/quota-router-lite/SKILL.md` and `LISTING.md`) with automated zero-URL compliance tests (`#6`).
- Deterministic N=12 modeled token & cost benchmark suite (`benchmarks/run_benchmark.py`, `docs/benchmarks/BENCHMARK-v0.1.md`) (`#8`).
- Untracked file visibility in `goat_pipeline.py` diffs without mutating the Git index (`#16`).
- Unit test suite covering hooks, pipeline security, installer lifecycle, tiers, Agensi skill, benchmark determinism, and README compliance (`#7`, `#9`).
- GitHub Actions CI pipeline (Python 3.10–3.13 matrix, strict `ruff`, `bandit` across `adapters/` and `benchmarks/`, `shellcheck`, JSON/YAML/SemVer validation, installer dry-run smoke tests, `gitleaks`, workflow supply-chain checks, DCO verification, and `ci-status` gate) (`#2`).
- Tag-triggered Release pipeline (`.github/workflows/release.yml`) generating clean `.tar.gz`/`.zip` distributions, standalone Agensi Lite `.zip`, `SHA256SUMS`, and Sigstore build provenance attestations (`#5`).
- Repository security and governance baseline (`SECURITY.md`, `CONTRIBUTING.md`, `.github/CODEOWNERS`, `.github/dependabot.yml`, `.coderabbit.yaml`, and Issue/PR templates) (`#4`, `#17`, `#28`).

### Security
- Removed `shell=True` from `goat_pipeline.py` and gated LLM `suggested_test_cmd` behind opt-in `allow_suggested_test_cmd` with strict runner/flag allowlists and path-traversal rejection (`SEC-01`, `#13`).
- Switched `PreToolUse` hooks to whole-word regex matching with a security/auth/audit/crypto/payment downgrade blocklist (`SEC-03`, `#15`).
- Added secret redaction for test outputs and git diffs forwarded to escalation/review subagents (`SEC-04`, `#14`).
- Fixed `re.sub` backreference handling in `install.sh` managed policy blocks (`SEC-05`, `#3`).

### Changed
- `goat-router` pipeline (`goat_pipeline.py`) now reports `status: "unverified"` (with `trace.test_passed: null` and an explanatory `test.reason`) instead of `"passed"` when no automated test command executes (`#30`).
- Updated `README.md` and `README.pt-BR.md` with modeled benchmark numbers, non-affiliation legal notices, and official-vs-fork guidance (`#9`).
