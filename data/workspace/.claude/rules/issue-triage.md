# Issue Triage Workflow (Local Git)

## Decision Flow

When triaging tasks from `projects/$PROJECT_NAME/tasks/_backlog/`:

1. **Always log first** — echo op/no-op BEFORE any mutation
2. **Check all guards** — branch exists? MERGE_REQUEST.md exists? Already in-progress? Skip if any guard triggers
3. **Move before planning** — `mv projects/$PROJECT_NAME/tasks/_backlog/ projects/$PROJECT_NAME/tasks/_in-progress/` locks the task
4. **Parallel sub-agents** — spawn Implementer, Critic, PM simultaneously (never sequentially)
5. **Council synthesizes** — single Expert AI Council pass produces the final plan
6. **MERGE_REQUEST.md IS the plan** — no separate plan files committed to the branch
7. **Feature branch convention** — `feat/<ID>-<shortdesc>` (lowercase, hyphens, max 40 chars)
8. **Commit format** — `<type>(#<ID>): <description>`
9. **Memory protocol** — log + qualify + improve at the end of EVERY run

## Sub-Agent Rules

- Each sub-agent reads IDENTITY.md and `projects/$PROJECT_NAME/MEMORY.md` for stack context
- Sub-agents produce concise analyses (< 500 words each), NOT full plans
- The three perspectives must be adversarial/complementary — they should challenge each other
- Sub-agents do NOT see each other's output — only the Council sees all three

## Template Matching

| Task Category | Template |
|---------------|----------|
| feature | feature template |
| task | task template |
| bug | bug template |
| skill | skill template |
| no match | task template (default) |

## Idempotency

- Query uses `projects/$PROJECT_NAME/tasks/_backlog/` — already-assigned tasks are invisible
- Branch guard prevents duplicate branches
- MERGE_REQUEST.md guard prevents duplicate plans
- flock prevents overlapping heartbeat runs
