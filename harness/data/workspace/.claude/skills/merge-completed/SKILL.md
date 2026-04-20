---
name: merge-completed
description: |
  Auto-merge completed feat/* branches into agent/$PROJECT_NAME. Scans for branches
  with all stories passing, verifies CI green, then merges and cleans up.
  TRIGGER when: /implement detects completed feat/* branches, after Ralph finishes
  a US-FINAL, or when asked to merge completed branches, clean up branches.
  Also triggers on: heartbeat (every 4h).
---

# Merge Completed Branches

Scan for feat/* branches that have completed all their stories, verify CI, merge into agent branch, and clean up.

## Decision Flow

```mermaid
flowchart TD
    A["Step 1: Scan feat/* branches per project"] --> B{Any branches?}
    B -->|No| SKIP[NO-OP — nothing to merge]
    B -->|Yes| C["Step 2: Check completion status"]
    C --> D["Read progress.txt for passes:true count"]
    D --> E["Check MERGE_REQUEST.md exists"]
    E --> F["Run local CI (ci-local.sh)"]
    F --> G{CI green + MR exists?}
    G -->|Yes| H["Step 3: Merge to agent/$PROJECT_NAME"]
    G -->|No| I["Step 4: Mark as NEEDS_WORK"]
    I --> REPORT_SKIP["Log: branch not ready"]
    H --> J["Move task card _in-progress/ → _done/"]
    J --> K["Delete feat/* branch"]
    K --> L["Update ROADMAP.md status"]
    L --> REPORT["Report: merged N branches"]
```

## Instructions

### 1. Scan Feature Branches

**For each healthy project** (read health-report.json if available, otherwise scan all):

```bash
cd "projects/$PROJECT_NAME"

BRANCHES=$(git branch --list 'feat/*' --format='%(refname:short)')

if [ -z "$BRANCHES" ]; then
  echo "[merge] No feat/* branches in $PROJECT_NAME"
  continue
fi

for branch in $BRANCHES; do
  echo "[merge] Checking $branch in $PROJECT_NAME..."
```

### 2. Check Completion Status

**For each branch, verify 3 conditions**:

```bash
# Condition 1: Check progress.txt has all stories passing
git show "$branch:progress.txt" 2>/dev/null | grep -c "passes: true"
# Compare against expected story count (from prd.json or MR)

# Condition 2: Check MERGE_REQUEST.md exists
git show "$branch:MERGE_REQUEST.md" 2>/dev/null | head -1
if [ $? -ne 0 ]; then
  echo "[merge] $branch: NO MERGE_REQUEST.md — not ready"
  continue
fi

# Condition 3: Check out the branch and run CI
git stash push --include-untracked -m "merge-completed-stash" --quiet 2>/dev/null || true
git checkout "$branch" --quiet 2>/dev/null || {
  echo "[merge] $branch: checkout failed — has uncommitted changes, skipping"
  git stash pop --quiet 2>/dev/null || true
  continue
}

# Run CI checks
.ci-status/ci-local.sh . 2>/dev/null || $WORKSPACE_ROOT/.claude/skills/ci-status/ci-local.sh . 2>/dev/null
CI_EXIT=$?

# Return to agent branch
git checkout "agent/$PROJECT_NAME" --quiet 2>/dev/null

if [ $CI_EXIT -ne 0 ]; then
  echo "[merge] $branch: CI RED — not ready for merge"
  # → Memory Protocol → report and skip
  continue
fi
```

### 3. Merge to Agent Branch

**If all 3 conditions pass**:

```bash
git checkout "agent/$PROJECT_NAME" --quiet

# Create a merge commit with structured message
TASK_ID=$(git show "$branch:MERGE_REQUEST.md" 2>/dev/null | grep -oP '#\d+' | head -1 | tr -d '#')
MR_TITLE=$(git show "$branch:MERGE_REQUEST.md" 2>/dev/null | grep "^## " | head -1 | sed 's/^## //')

git merge "$branch" --no-ff -m "merge: $branch into agent/$PROJECT_NAME

Closes #$TASK_ID
Source: $branch

Co-Authored-By: Claude <noreply@anthropic.com>"

echo "[merge] Merged $branch into agent/$PROJECT_NAME"
```

**Safety rules**:
- NEVER merge to `main` or `development` — only to `agent/$PROJECT_NAME`
- ALWAYS use `--no-ff` to preserve the feature branch history
- If merge conflicts occur: abort and log the conflict

```bash
if git merge --abort 2>/dev/null; then
  echo "[merge] CONFLICT merging $branch — manual resolution needed"
  # Log the conflict for manual review
  # → Memory Protocol (Result: CONFLICT)
fi
```

### 4. Post-Merge Cleanup

**Move task card, delete branch, update roadmap**:

```bash
# Move task card from _in-progress/ to _done/
TASK_CARD=$(ls tasks/_in-progress/$(printf '%03d' $TASK_ID)-*.md 2>/dev/null | head -1)
if [ -n "$TASK_CARD" ] && [ -f "$TASK_CARD" ]; then
  mv "$TASK_CARD" "tasks/_done/"
  echo "[merge] Moved task card to _done/: $(basename $TASK_CARD)"
fi

# Delete the feature branch
git branch -d "$branch" 2>/dev/null || git branch -D "$branch" 2>/dev/null
echo "[merge] Deleted branch: $branch"

# Update ROADMAP.md status
if [ -f "../../ROADMAP.md" ]; then
  # Update the status column for this item from "in-progress" to "done"
  sed -i '' "s/| $TASK_ID | \(.*\) | in-progress |/| \1 | done |/" "../../ROADMAP.md" 2>/dev/null || true
  echo "[merge] Updated ROADMAP.md: #$TASK_ID → done"
fi
```

### 5. Write Merge Report

```bash
mkdir -p ~/.claude/memory/ralph-state

cat > ~/.claude/memory/ralph-state/merge-report.json << EOF
{
  "timestamp": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "merged": ["$(echo $MERGED_BRANCHES | tr ' ' ', ')"],
  "skipped": ["$(echo $SKIPPED_BRANCHES | tr ' ' ', ')"],
  "conflicts": ["$(echo $CONFLICT_BRANCHES | tr ' ' ', ')"],
  "totalScanned": $TOTAL_COUNT,
  "totalMerged": $MERGED_COUNT
}
EOF
```

### 6. Report

```
[merge] Scanned N branches across M projects
[merge] Merged: feat/001-item-a (project-x), feat/002-item-b (project-y)
[merge] Skipped: feat/003-item-c (CI red), feat/004-item-d (no MR)
[merge] Conflicts: none
```

**If no branches to merge**: `[merge] NO-OP — no completed branches to merge`.

## Safety Rules

1. **Only merge to `agent/$PROJECT_NAME`** — never main or development
2. **Always verify CI first** — red CI = no merge, ever
3. **Always use --no-ff** — preserve feature branch history for audit
4. **Abort on conflict** — never force-merge with conflicts
5. **Log everything** — every decision (merge/skip/conflict) goes to merge-report.json

## Reference

| Resource | Path |
|----------|------|
| Health report | `~/.claude/memory/ralph-state/health-report.json` |
| Merge report | `~/.claude/memory/ralph-state/merge-report.json` |
| CI checker | `.claude/skills/ci-status/ci-local.sh` |
| ROADMAP.md | `ROADMAP.md` (workspace root) |
| Task cards | `projects/$PROJECT_NAME/tasks/_in-progress/`, `_done/` |
