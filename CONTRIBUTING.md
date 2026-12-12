# Contributing to Quota Router

Thank you for your interest in contributing to **Quota Router**!

## Core Principles

- **Zero external runtime dependencies:** runtime scripts use Python 3.10+ standard library and Bash only. Do not add third-party runtime dependencies without prior discussion in an Issue.
- **MIT License:** this project is licensed under the MIT License. All contributions are accepted under the same license. Do not modify `LICENSE` in pull requests.
- **Small, focused PRs:** keep each Pull Request scoped to a single Issue or change.

## Branching Rules (No Stacked PRs)

- **Always branch from `origin/main`:** every Issue gets its own branch created directly from the latest `origin/main` (`git fetch origin && git checkout -b <type>/issue-<n>-<slug> origin/main`).
- **Always target `base: main`:** never open a PR targeting another feature/fix branch. Stacked PRs bypass `main` CI/CodeRabbit triggers and risk leaving commits stranded outside `main`.
- **One Issue per PR:** do not mix unrelated fixes or refactors in the same Pull Request.

## Pull Request Workflow

1. Fork the repository and create a branch from `origin/main`:
   ```bash
   git fetch origin
   git checkout -b feat/short-description origin/main
   ```
2. Make minimal, clean changes and add or update unit tests under `tests/`.
3. Run checks locally before opening a PR:
   ```bash
   python3 -m unittest discover -s tests -v
   bash -n install.sh
   ./install.sh --all --dry-run
   ./install.sh --uninstall --all --dry-run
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

- **Automated review:** every Pull Request targeting `main` is automatically reviewed in English (`en-US`, `chill` profile) by **CodeRabbit** (configured in `.coderabbit.yaml`). CodeRabbit comments on bugs, security, and project rules, and does **not** have merge permissions.
- **How to handle CodeRabbit feedback (avoid review loops):**
  - Fix **real bugs, security findings, and contract violations**.
  - Do **not** chase cosmetic nitpicks across endless push cycles; reply or resolve out-of-scope suggestions (`@coderabbitai resolve`) or open a follow-up Issue if worthwhile.
  - Aim for **at most 2 review rounds** per PR; the maintainer owns the final merge decision.
- **Final approval and merge:** all PRs require green CI checks (`ci-status`) and review/merge by the repository maintainer (`@nailtonoliveira`, enforced via `.github/CODEOWNERS` and GitHub Rulesets).

## Adding a New CLI Adapter

See [docs/architecture.md](docs/architecture.md) for the Core + Adapters layout and checklist for adding a new coding CLI (e.g., Cursor, Windsurf, Cline, Gemini CLI).

## CI/CD & Supply Chain Security Rules

When contributing to `.github/workflows/`:
- Pin every third-party GitHub Action to a full 40-character commit SHA (with the release tag in a comment).
- Declare explicit minimal `permissions:` (`contents: read` by default).
- Never use `pull_request_target` to execute untrusted fork code.
- Never expose repository secrets to untrusted Pull Request workflows.
