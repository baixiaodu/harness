# Context Monitor Heartbeat

Run `harness context --alert` to scan the distributed context system health.
Checks today.md, projects.md, wiki/, and Ralph state.

## Tasks

1. Run `harness context --alert` from workspace root
2. If score >= 80 and status == "healthy" → `HEARTBEAT_OK`
3. If degraded/critical:
   - Alert entry written to today.md automatically (via --alert)
   - Log context scan JSON to `~/.claude/memory/context-monitor.log`
4. Append summary to `memory/YYYY-MM-DD.md`

## Reporting

- Healthy: `HEARTBEAT_OK`
- Degraded: summary of warnings + alert written to today.md
- Critical: immediate attention flag
