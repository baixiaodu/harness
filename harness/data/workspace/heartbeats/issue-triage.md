# Issue Triage (Local Git Workflow)

Check for pending tasks in `tasks/_backlog/` and create implementation plans via parallel expert sub-agents + AI council review. Process one task per run (oldest first).

## Tasks

1. Run the `/issue-triage` skill — it handles all logic:
   - List tasks in `tasks/_backlog/`
   - Log op/no-op before any action
   - Guard against duplicate branches
   - Move task to `_in-progress/`, spawn sub-agents, council review, create `MERGE_REQUEST.md`
2. If the skill found no pending tasks, reply `HEARTBEAT_OK`
3. If the skill triaged a task, report the task ID and feature branch name
4. Run the Memory Improvement Protocol (AGENTS.md) — log, qualify, improve

## Reporting

- If no pending tasks exist, reply `HEARTBEAT_OK`
- If a task was triaged, report: task ID, branch name, and MERGE_REQUEST.md location
- Append summary to `memory/YYYY-MM-DD.md` (today's date)
