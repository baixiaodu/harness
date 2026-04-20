---
name: implement
description: |
  Pick the highest-priority validated roadmap item, convert it to a Ralph PRD,
  and run the Ralph loop inside a tmux session. The final user story always
  archives the Ralph run, creates a feature branch with MERGE_REQUEST.md,
  and verifies local CI is green.
  TRIGGER when: heartbeat (every 2h, 9am-9pm) or when asked to implement the next
  roadmap item, run ralph, start building, or execute the top priority.
  ALSO TRIGGER for: Axure UI workflow, 视觉还原，UI 原型实现，design prototype 相关的实现任务
  NOTE: If user asks for "plan first" or "方案", trigger /axure-ui-plan instead.
---

# Implement (Local Git Workflow)

Pick the highest-priority validated roadmap item and execute a full Ralph implementation loop in a tmux session.

## Decision Flow

```mermaid
flowchart TD
    A["Step 0: bootstrap + resolve PROJECT_NAME + ready-state"] --> B
    B["Step 1: Sync .ralph/ scripts to project"] --> C
    C["Step 2: Guard — tmux session alive?"]
    C -->|Yes, fresh| SKIP1["SKIP — Ralph in progress → HEARTBEAT_OK"]
    C -->|No / stale| D["Step 3: Guard — unmerged feat/* branches?"]
    D -->|Yes| MERGE["Call /merge-completed"]
    MERGE -->|Still unmerged| SKIP2["SKIP — awaiting merge → HEARTBEAT_OK"]
    MERGE -->|All merged| E
    D -->|No| E["Step 4: Pick top item (single or multi-phase)"]
    E -->|None| SKIP3["NO-OP → HEARTBEAT_OK"]
    E -->|Found| F["Step 5: Create task card"]
    F --> G["Step 6: /prd → prd.md → /ralph → prd.json (validate)"]
    G -->|FAIL| ERR1["FATAL: PRD conversion failed"]
    G -->|OK| H["Step 7: Inject US-FINAL"]
    H --> I["Step 8: Critic review (max 2 rounds)"]
    I -->|Blocking FAIL after 2 rounds| ERR2["FATAL: PRD unresolvable"]
    I -->|OK| J["Step 9: Verify CLAUDE.md rules"]
    J --> K["Step 10: Launch Ralph in tmux"]
    K -->|FAIL| ERR3["FATAL: tmux launch failed"]
    K -->|OK| L["Step 11: Memory Protocol → HEARTBEAT_OK"]
```

## Step Index

| Step | Detail |
|------|--------|
| 0: Bootstrap + Project + Ready | [steps/00-bootstrap.md](steps/00-bootstrap.md) |
| 1: Sync scripts | [steps/01-sync.md](steps/01-sync.md) |
| 2–3: Guards | [steps/02-guards.md](steps/02-guards.md) |
| 4: Pick item | [steps/03-pick-item.md](steps/03-pick-item.md) |
| 5–7: Task card + PRD + US-FINAL | [steps/04-prd.md](steps/04-prd.md) |
| 8: Critic review | [steps/05-critic.md](steps/05-critic.md) |
| 9–11: Verify + Launch + Memory | [steps/06-launch.md](steps/06-launch.md) |

## Git Repository Rule (CRITICAL)

**All git operations run inside `projects/$PROJECT_NAME/` — never at workspace root.**

- Steps 0–8 run from workspace root
- Steps that need git: `cd projects/$PROJECT_NAME` then `cd "$WORKSPACE_ROOT"` after

## Reference

| Resource | Path |
|----------|------|
| Roadmap | `ROADMAP.md` |
| Task cards | `projects/$PROJECT_NAME/tasks/_backlog/` |
| Ralph script (source) | `.ralph/ralph.sh` |
| Ralph script (project) | `projects/$PROJECT_NAME/.ralph/ralph.sh` |
| Ralph phases (shared) | `projects/.ralph/phases/` |
| Ralph archives | `projects/$PROJECT_NAME/.ralph/archives/` |
| CI checker | `.claude/skills/ci-status/ci-local.sh` |
| Health report | `~/.claude/memory/ralph-state/health-report.json` |
| Daily logs | `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md` |
