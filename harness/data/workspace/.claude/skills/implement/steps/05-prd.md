# Step 5, 6, 7: PRD + US-FINAL

## Step 5: Generate PRD → prd.json

**6a. Archive previous run** (if prd.json + progress.txt both exist and non-empty):

```bash
PRD_FILE=".ralph/projects/$PROJECT_NAME/state/prd.json"
PROGRESS_FILE=".ralph/projects/$PROJECT_NAME/state/progress.txt"

if [ -f "$PRD_FILE" ] && [ -s "$PRD_FILE" ] && [ -f "$PROGRESS_FILE" ] && [ -s "$PROGRESS_FILE" ]; then
  PREV_BRANCH=$(jq -r '.branchName // "unknown"' "$PRD_FILE")
  ARCHIVE_DIR=".ralph/projects/$PROJECT_NAME/archives/$(date +%Y-%m-%d)/${PREV_BRANCH}"
  mkdir -p "$ARCHIVE_DIR"
  mv "$PRD_FILE" "$ARCHIVE_DIR/"
  mv "$PROGRESS_FILE" "$ARCHIVE_DIR/"
  echo "[implement] Archived previous run to $ARCHIVE_DIR"
fi
```

**5b.** Run `/prd` skill with full context. If Step 4.5 questionnaire was completed, include the requirements summary as structured input. Save to `projects/$PROJECT_NAME/prd-<slug>.md`.

**5c.** Run `/ralph` skill with PRD content → produces `.ralph/projects/$PROJECT_NAME/state/prd.json`.

**5d. Validate:**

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
  "id": "US-FINAL-P{phase_num}",
  "title": "Archive Ralph run, create feature branch, verify local CI green, and run browser audit",
  "acceptanceCriteria": [
    "Archive prd.json + progress.txt to .ralph/projects/$PROJECT_NAME/archives/YYYY-MM-DD/<feature>/",
    "Create feat/<TASK_ID_PADDED>-<shortdesc> from agent/$PROJECT_NAME",
    "Create MERGE_REQUEST.md with Closes task reference and Roadmap Context",
    "Run $WORKSPACE_ROOT/.claude/skills/ci-status/ci-local.sh — must exit 0",
    "Verify dev server returns HTTP 200",
    "If $PROJECT_DIR/wiki/ or $WORKSPACE_ROOT/wiki/ exists: run wiki-lint check (bash $WORKSPACE_ROOT/.ralph/wiki-lint.sh $WORKSPACE_ROOT), report any issues in progress.txt",
    "If project is a web app (has package.json with dev script): start dev server, run Chrome DevTools Lighthouse audit on every route/page, save results to .ralph/projects/$PROJECT_NAME/audit-results.json"
  ],
  "priority": "<MAX_P + 1>",
  "passes": false
}
```

For split A/B/C, see original SKILL.md Step 7 for the three sub-story definitions.
