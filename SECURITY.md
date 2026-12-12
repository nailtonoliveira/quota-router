# Security Policy

## Supported Versions

Only the latest release on `main` receives security fixes.

| Version | Supported |
| :--- | :---: |
| `main` (v0.1.0-dev) | :white_check_mark: |

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for security vulnerabilities.

Report vulnerabilities privately using GitHub Security Advisories:
- **Private report:** https://github.com/nailtonoliveira/quota-router/security/advisories/new

Include as much detail as possible:
- Affected file(s) and adapter (`antigravity`, `claude-code`, `codex`, `opencode`, `agensi`, or `install.sh`)
- Steps to reproduce or proof of concept
- Potential impact and suggested mitigation (if any)

### Response Timeline
- **Acknowledgement:** within 72 hours
- **Initial triage & severity assessment:** within 7 days
- **Fix & coordinated disclosure:** target within 30 days for High/Critical issues

## Threat Model & Security Guarantees

`quota-router` is designed to run locally alongside your AI coding CLI with a minimal attack surface:

- **Zero external runtime dependencies:** only Python 3.10+ standard library and Bash.
- **Zero telemetry or outbound network calls:** hooks, policies, and the installer do not phone home or transmit user code or credentials to external servers.
- **Local-only file scope:** `install.sh` writes only to the explicit user CLI config directories you request (`~/.gemini/config/plugins/quota-router`, `~/.claude`, `~/.codex`, `~/.config/opencode`), creates `.bak` backups of pre-existing user files on initial install (reinstalling over an existing Quota Router installation overwrites managed plugin files without replacing the original backup), and supports `--dry-run`, `--check`, and `--uninstall`.
- **Safe command execution & Prompt Injection defense:** `goat_pipeline.py` runs commands with `shell=False` and blocks LLM-suggested test commands by default (`allow_suggested_test_cmd=false`), requiring explicit opt-in plus strict runner/flag allowlists and path-traversal checks.
- **Secret redaction before LLM prompts:** common token and credential patterns in test logs and git diffs are redacted before being forwarded to escalation or review subagents.
- **Security blocklist in hooks:** `PreToolUse` model-routing hooks use whole-word regex matching (`\b...\b`) to avoid downgrading prompts containing standalone `security`, `auth`, `audit`, `crypto`, or `payment` keywords (note: underscore-joined identifiers such as `payment_flow` are not matched by `\b`, so pass an explicit model when needed).

## CI/CD & Supply Chain Controls

To protect the official repository and published releases:
- All third-party GitHub Actions are pinned to full 40-character commit SHAs (enforced automatically in CI).
- Workflows run with minimal permissions (`permissions: contents: read` by default).
- `pull_request_target` is never used to execute untrusted fork code, and repository secrets are never exposed to untrusted PR workflows.
- `main` and release tags (`v*`) are protected by GitHub Rulesets and `CODEOWNERS`.
- Secret scanning and push protection are enabled on GitHub, alongside Gitleaks and Bandit SAST checks across `adapters/` and `benchmarks/` in CI.
- Official tag releases include `SHA256SUMS` checksums and GitHub Artifact Attestations (Sigstore build provenance) verifiable via `sha256sum -c SHA256SUMS` and `gh attestation verify <artifact> --repo nailtonoliveira/quota-router`.
