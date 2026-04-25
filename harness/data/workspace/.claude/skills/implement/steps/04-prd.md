# Step 5, 6, 7: Task Card + PRD + US-FINAL

## Step 5: Create Task Card

```bash
TASK_DIR="projects/$PROJECT_NAME/tasks"
SLUG=$(echo "$ITEM_TITLE" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]/-/g; s/--*/-/g; s/^-//; s/-$//')
CARD_FILE="$TASK_DIR/_backlog/$(printf '%03d' $TASK_ID)-${SLUG}.md"

if [ ! -f "$CARD_FILE" ]; then
  mkdir -p "$TASK_DIR/_backlog"
  cat > "$CARD_FILE" << EOF
---
id: $TASK_ID
title: $ITEM_TITLE
priority: high
status: pending
created: $(date +%Y-%m-%d)
---

## 描述
<item description>

## 验收标准
- [ ] Criterion 1
- [ ] typecheck 通过
- [ ] 测试通过
EOF
  echo "[implement] Created task card: $CARD_FILE"
fi
```

## Step 6: Generate PRD → prd.json

**6a. Archive previous run** (if prd.json + progress.txt both exist and non-empty):

```bash
PRD_FILE="projects/$PROJECT_NAME/.ralph/prd.json"
PROGRESS_FILE="projects/$PROJECT_NAME/.ralph/progress.txt"

if [ -f "$PRD_FILE" ] && [ -s "$PRD_FILE" ] && [ -f "$PROGRESS_FILE" ] && [ -s "$PROGRESS_FILE" ]; then
  PREV_BRANCH=$(jq -r '.branchName // "unknown"' "$PRD_FILE")
  ARCHIVE_DIR="projects/$PROJECT_NAME/.ralph/archives/$(date +%Y-%m-%d)/${PREV_BRANCH}"
  mkdir -p "$ARCHIVE_DIR"
  mv "$PRD_FILE" "$ARCHIVE_DIR/"
  mv "$PROGRESS_FILE" "$ARCHIVE_DIR/"
  echo "[implement] Archived previous run to $ARCHIVE_DIR"
fi
```

**6b.** Run `/prd` skill with full context (skip clarifying questions). Save to `projects/$PROJECT_NAME/tasks/prd-<slug>.md`.

**6c.** Run `/ralph` skill with PRD content → produces `projects/$PROJECT_NAME/.ralph/prd.json`.

**6d. Validate:**

```bash
jq empty "$PRD_FILE" || { echo "FATAL: prd.json invalid JSON"; exit 1; }
STORY_COUNT=$(jq '.userStories | length' "$PRD_FILE")
[ "$STORY_COUNT" -gt 0 ] || { echo "FATAL: prd.json has no user stories"; exit 1; }
echo "[implement] prd.json valid: $STORY_COUNT stories"
```

## Step 7: Inject US-FINAL

Compute values from prd.json before writing:

```bash
MAX_P=$(jq '[.userStories[].priority] | max' "$PRD_FILE")
TASK_ID_PADDED=$(printf '%03d' $TASK_ID)
```

**Split decision** (first match wins):
1. Story count > 7 → split A/B/C
2. CI known slow (>3min) → split A/B/C
3. Otherwise → single US-FINAL

**Single US-FINAL** — append to `.userStories`:
```json
{
  "id": "US-FINAL",
  "title": "Archive Ralph run, create feature branch, and verify local CI green",
  "acceptanceCriteria": [
    "Archive prd.json + progress.txt to projects/.ralph/archives/YYYY-MM-DD/<feature>/",
    "Create feat/<TASK_ID_PADDED>-<shortdesc> from agent/$PROJECT_NAME",
    "Create MERGE_REQUEST.md with Closes task reference and Roadmap Context",
    "Move task card from _backlog/ to _in-progress/",
    "Run $WORKSPACE_ROOT/.claude/skills/ci-status/ci-local.sh — must exit 0",
    "Verify dev server returns HTTP 200",
    "If $WORKSPACE_ROOT/wiki/ exists: run wiki-lint check (bash $WORKSPACE_ROOT/.ralph/wiki-lint.sh $WORKSPACE_ROOT), report any issues in progress.txt"
  ],
  "priority": "<MAX_P + 1>",
  "passes": false
}
```

For split A/B/C, see original SKILL.md Step 7 for the three sub-story definitions.
