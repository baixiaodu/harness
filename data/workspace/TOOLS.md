# Tools & Environment

## Environment

- **OS**: Debian Bookworm (slim)
- **User**: `sandbox` (passwordless sudo)
- **Working directory**: `/home/sandbox/harness/workspace` (persisted via bind mount)
- **Docker**: CLI + Compose available; host Docker socket mounted for container management
- **Node.js**: 22.x required (enforced via `.nvmrc` and `engines`)
- **Permissions**: `--dangerously-skip-permissions` is the default for Claude Code (aliased in `.bashrc`)

## Installed Tools

| Tool | Usage |
|------|-------|
| Node.js 22.x | `node`, `npm`, `npx` |
| uv | `uv` (Python package manager) |
| Docker | `docker`, `docker compose` |
| tmux | `tmux` |
| ripgrep | `rg` |
| git | `git` |
| jq | `jq` |
| mysql | `mysql` (MySQL client) |
| Claude Code | `claude` |
| Codex | `codex` |
| Pi Agent | `pi` |

## Services

| Service | Host | Port | Credentials |
|---------|------|------|-------------|
| MySQL 8 | `mysql` | 3306 | `root` / `sandbox` / `sandbox` |
| NestJS Backend | `localhost` | 3000 | -- |
| Vue3 Frontend | `localhost` | 5173 | -- |

## Tool Use Principles

- Check `.claude/rules/` for coding-specific standards before writing code
- Use Ant Design Vue components from `ant-design-vue` — import on demand
- Use Prisma for all database access — no raw SQL unless absolutely necessary
- Use NestJS modules and providers for backend architecture
- Use `agent-browser` for QA verification at `http://localhost:5173`
- Use `uv` for any Python tooling, `npm` for JavaScript/TypeScript

## Common Workflows

```bash
cd projects/nestjs-vue

# Backend
cd backend
npm run start:dev                            # NestJS dev server (port 3000)
npx prisma migrate dev --name add-users      # Create migration
npx prisma generate                          # Regenerate client
npx prisma studio                            # Browse data (port 5555)
mysql -u root -psandbox -e "SELECT * FROM users"  # Direct SQL
npm run test                                 # Jest
npm run lint && npm run format               # Lint + format

# Frontend
cd ../frontend
npm run dev                                  # Vite dev server (port 5173)
npm run build                                # Production build
npm run lint                                 # ESLint
```

## Ralph (Autonomous Agent Loop)

Works through a PRD, implementing user stories one at a time in a loop.

| File | Purpose |
|------|---------|
| `.ralph/prd.json` | User stories with `passes: true/false` |
| `.ralph/progress.txt` | Append-only log + Codebase Patterns section |
| `.ralph/prompt.md` | Agent instructions per iteration (amp) |
| `.ralph/CLAUDE.md` | Agent instructions per iteration (claude) |
| `.ralph/archives/` | Archived prd.json + progress.txt from completed runs (YYYY-MM-DD/feature/) |

**Triggered by `/implement` skill**: The implementer heartbeat picks the top validated roadmap item, generates a PRD via `/prd`, converts to prd.json via `/ralph`, injects execution rules (1:1 story iterations, browser QA, US-FINAL with draft PR + CI green), and launches `ralph.sh` in a tmux session.

**Slack notifications**: hooks send updates via `.claude/hooks/notify_slack.sh`. Configure webhook URL in `.claude/.env.claude`.
