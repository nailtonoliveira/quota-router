# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- `goat-router` pipeline (`goat_pipeline.py`) now reports `status: "unverified"` (with `trace.test_passed: null` and an explanatory `test.reason`) instead of `"passed"` when no automated test command executes.

### Added
- Initial multi-CLI `quota-router` and `goat-router` architecture (`core/` + adapters for Antigravity, Claude Code, Codex CLI, and OpenCode).
- `PreToolUse` subagent model-routing hooks with unit tests (`tests/`).
- Idempotent `install.sh` script with `--dry-run` support.
- GitHub Actions CI pipeline (Python 3.10–3.13 matrix, `ruff`, `bandit`, `shellcheck`, JSON validation, installer dry-run smoke test, `gitleaks`, and DCO verification).
- Repository security and governance baseline (`SECURITY.md`, `CONTRIBUTING.md`, `.github/CODEOWNERS`, `.github/dependabot.yml`, `.coderabbit.yaml`, and Issue/PR templates).
