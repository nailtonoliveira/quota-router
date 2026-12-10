# Contributing to Quota Router

Thank you for your interest in contributing to **Quota Router**!

## Core Principles

- **Zero external runtime dependencies:** runtime scripts use Python 3.10+ standard library and Bash only. Do not add third-party runtime dependencies without prior discussion in an Issue.
- **MIT License:** this project is licensed under the MIT License. All contributions are accepted under the same license. Do not modify `LICENSE` in pull requests.
- **Small, focused PRs:** keep each Pull Request scoped to a single Issue or change.

## Pull Request Workflow

1. Fork the repository and create a branch from `main`:
   ```bash
   git checkout -b feat/short-description
   ```
2. Make minimal, clean changes and add or update unit tests under `tests/`.
3. Run checks locally before opening a PR:
   ```bash
   python3 -m unittest discover -s tests -v
   bash -n install.sh
   ./install.sh --all --dry-run
   ```
4. Sign off every commit with the Developer Certificate of Origin (**DCO**, required by CI):
   ```bash
   git commit -s -m "feat: add support for <adapter>"
   ```
   Using `-s` appends `Signed-off-by: Your Name <your@email>` to the commit message, certifying that you have the right to submit the code under the project license (see [developercertificate.org](https://developercertificate.org/)).
5. Open a Pull Request targeting `main` and complete the PR checklist.

## Commit Message Convention

Use [Conventional Commits](https://www.conventionalcommits.org/):
- `feat:` new feature or CLI adapter
- `fix:` bug or security fix
- `docs:` documentation updates
- `ci:` CI/CD, GitHub Actions, or governance changes
- `test:` test additions or improvements
- `refactor:` code restructuring without behavioral change

## Review Process (CodeRabbit + Maintainer)

- **Automated review:** every Pull Request targeting `main` is automatically reviewed by **CodeRabbit** (configured in `.coderabbit.yaml`). CodeRabbit comments on style, security, and project rules, and does **not** have merge permissions.
- **Final approval and merge:** all PRs require green CI checks and review/merge by the repository maintainer (`@nailtonoliveira`, enforced via `.github/CODEOWNERS` and GitHub Rulesets).

## Adding a New CLI Adapter

See [docs/architecture.md](docs/architecture.md) for the Core + Adapters layout and checklist for adding a new coding CLI (e.g., Cursor, Windsurf, Cline, Gemini CLI).

## CI/CD & Supply Chain Security Rules

When contributing to `.github/workflows/`:
- Pin every third-party GitHub Action to a full 40-character commit SHA (with the release tag in a comment).
- Declare explicit minimal `permissions:` (`contents: read` by default).
- Never use `pull_request_target` to execute untrusted fork code.
- Never expose repository secrets to untrusted Pull Request workflows.
