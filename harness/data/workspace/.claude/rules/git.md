# Git Workflow

## Git Repository Layout

**Workspace root** (`workspace/`) is a git repository that manages:
- Harness configuration files (IDENTITY.md, AGENTS.md, etc.)
- Claude rules (`.claude/rules/`)
- Git hooks (`.githooks/`)
- Scripts (`scripts/`)
- Project templates (`templates/`)
- Heartbeats and infrastructure

**Projects** (`projects/$PROJECT_NAME/`) are subdirectories tracked by the workspace repo.
- For complex projects needing independent lifecycles, create a nested git repo inside `projects/$PROJECT_NAME/`
- Simple projects (like UI HTML files) are tracked at the workspace level

## Setup

```bash
# After cloning, configure hooks:
git config core.hooksPath .githooks
```

## Branch & Commit Rules

- Protected branches: `main`, `development` — no direct commits (enforced by pre-commit hook)
- Commit format: `<type>(#<issue>): <description>`
  - Types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `ci`, `perf`, `task`, `audit`, `skill`
- Keep commits small and focused — one logical change per commit
- Never skip pre-commit hooks (`--no-verify`)

## Branch Naming

| Prefix | Purpose | Example |
|--------|---------|---------|
| `feat/` | New features | `feat/user-authentication` |
| `fix/` | Bug fixes | `fix/session-timeout` |
| `chore/` | Maintenance | `chore/update-deps` |
| `docs/` | Documentation | `docs/api-reference` |
| `test/` | Test additions | `test/auth-service` |
| `refactor/` | Code refactoring | `refactor/api-client` |

## Workflow Helper

```bash
bash scripts/git.sh feat <description>   # Create feature branch
bash scripts/git.sh fix <description>    # Create fix branch
bash scripts/git.sh status               # Quick status
bash scripts/git.sh commit               # Interactive commit
```
