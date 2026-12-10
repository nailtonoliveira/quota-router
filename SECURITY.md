# Security Policy

## Supported Versions

Only the latest release on `main` receives security fixes.

| Version | Supported |
| :--- | :---: |
| `main` (pre-v0.1.0) | :white_check_mark: |

## Reporting a Vulnerability

Please **do not** open a public GitHub Issue for security vulnerabilities.

Report vulnerabilities privately using GitHub Security Advisories:
- **Private report:** https://github.com/nailtonoliveira/quota-router/security/advisories/new

Include as much detail as possible:
- Affected file(s) and adapter (`antigravity`, `claude-code`, `codex`, `opencode`, or `install.sh`)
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
- **Local-only file scope:** `install.sh` writes only to the explicit user CLI config directories you request (`~/.gemini/config/plugins/quota-router`, `~/.claude`, `~/.codex`, `~/.config/opencode`) and supports `--dry-run`.
- **Untrusted repositories & Prompt Injection:** when running automated workflows against untrusted repositories, never blindly execute shell commands suggested by an LLM. Pass explicit `test_cmd` values and review diffs before approving changes.

## CI/CD & Supply Chain Controls

To protect the official repository and published releases:
- All third-party GitHub Actions are pinned to full 40-character commit SHAs.
- Workflows run with minimal permissions (`permissions: contents: read` by default).
- `pull_request_target` is never used to execute untrusted fork code, and repository secrets are never exposed to untrusted PR workflows.
- `main` and release tags (`v*`) are protected by GitHub Rulesets and `CODEOWNERS`.
- Secret scanning and push protection are enabled on GitHub, alongside Gitleaks and Bandit SAST checks in CI.
