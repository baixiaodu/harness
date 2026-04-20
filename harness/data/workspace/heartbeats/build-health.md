# Build Health Check

Run a quick health check on the project. This catches regressions early.

## Tasks

0. `cd projects/nestjs-vue` — all commands run from the project directory
1. **Backend**: `cd backend && npm run build && npm run test && npm run lint`
2. **Frontend**: `cd ../frontend && npm run build && npm run test && npm run lint`
3. Check MySQL is reachable: `mysql -u root -psandbox -h 127.0.0.1 -e "SELECT 1"`

## Reporting

- If all checks pass, reply `HEARTBEAT_OK`
- If any check fails, report the specific failure with error output
- Append a summary to `memory/YYYY-MM-DD.md` (today's date) noting the result
