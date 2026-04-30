# Step 8: Critic Review

Inline review of `$PRD_FILE` (resolved to `.ralph/projects/$PROJECT_NAME/state/prd.json`). Max 2 rounds.

```bash
PRD_FILE=".ralph/projects/${PROJECT_NAME}/state/prd.json"
```

## Severity Classification

**Blocking** (must fix before launch):
- Story exceeds one context window (description > 3 sentences)
- US-FINAL creates branch from wrong base (not `agent/$PROJECT_NAME`)
- US-FINAL missing CI path (`ci-local.sh`)
- Phase budget exceeded (> 7 stories per phase)

**Warning** (log and continue):
- Missing browser QA for UI stories
- Vague acceptance criteria ("works correctly", "good UX")
- Missing typecheck criterion

## Checklist (output `[PASS]` or `[FAIL: reason]` per item)

```
Critic Review Round N/2:
[ ] Story size: each story ≤ 3 sentences description
[ ] Criteria limit: each story ≤ 5 acceptance criteria
[ ] Infrastructure stories split into ≤ 3 sub-stories
[ ] Phase budget: total stories ≤ 7
[ ] Browser QA: every UI story has agent-browser verification  [warning]
[ ] Typecheck: every story has "typecheck passes" criterion    [warning]
[ ] Dependency order: schema → backend → frontend → integration
[ ] Criteria verifiable: no vague criteria                    [warning]
[ ] Scope: total stories ≤ 15
[ ] US-FINAL branch: from agent/$PROJECT_NAME (not main)
[ ] US-FINAL CI: uses $WORKSPACE_ROOT/.claude/skills/ci-status/ci-local.sh
[ ] US-FINAL roadmap context: rank/category/signal or phase title/branch
```

## Story Granularity Rules (Blocking)

Apply these checks to EACH story in prd.json. Any failure is blocking.

| Check | Rule | Split Trigger |
|-------|------|---------------|
| Criteria count | ≤ 5 per story | > 5 → split into sub-stories (US-NNNa, US-NNNb) |
| Estimated time | ≤ 600s (~10min) per story | If a single criterion would take >5min → split |
| Conjunction words | No "及" "和" "以及" "包含" "and" in criteria | These indicate merged tasks → split |
| Prisma schema | ≤ 3 models per story | > 3 → split by domain (e.g., user models vs course models) |
| Frontend page | ≤ 1 page/view per story | Multiple pages → split (page + its components = 1 story) |
| API endpoints | ≤ 2 related endpoints per story | CRUD for 1 resource = 1 story; 2+ resources → split |
| Migration + seed | Separate migration story from seed story | Never combine schema creation with seed data |

### Split Examples

**Bad**: "Create User, Role, Student, Teacher, Course, Grade, Class, Semester models and migrations and seed data"
→ Too many models (8), contains "and", estimated >30min

**Good**: Split into 3 stories:
- US-002a: Core User Schema (User + Role enum + Student + Teacher) — `npx prisma generate` succeeds
- US-002b: Course & Grade Schema (Course + Grade + Class + Semester + relations) — `npx prisma migrate dev` succeeds
- US-002c: Seed Data (admin account + sample class/course/student data) — `npx prisma db seed` succeeds

## Decision Logic

```
Round 1: Any FAIL?
  → Blocking FAILs: fix PRD, go to Round 2
  → Warning FAILs only: log warnings, proceed to Step 9

Round 2: Any blocking FAIL?
  → YES: STOP — log "FATAL: PRD has unresolvable blocking issues after 2 rounds"
           List blocking FAILs → Memory Protocol (Result: FATAL) → exit
  → NO: proceed to Step 9 (log any remaining warnings)
```
