# Step 8: Critic Review

Inline review of `projects/$PROJECT_NAME/.ralph/state/prd.json`. Max 2 rounds.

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
