# Step 8–11: Verify + PRD→Wiki + Wiki-lint + Launch + Memory

## Step 8: Verify CLAUDE.md Rules

Verify workspace `.ralph/CLAUDE.md` contains required `##` headings.
(CLAUDE.md lives in workspace `.ralph/`, not in the project directory.)

**Use a bash array** — a space-separated string would word-split phrases like
`Browser QA Procedure` into three useless tokens.

```bash
CLAUDE_MD=".ralph/CLAUDE.md"
REQUIRED_SECTIONS=(
  "Design Reference Workflow"
  "Browser QA Procedure"
  "Visual Fidelity Checklist"
  "Quality Gate Per Story"
)
MISSING=()
echo "[implement] Verifying $CLAUDE_MD sections:"
for section in "${REQUIRED_SECTIONS[@]}"; do
  if grep -qF "## $section" "$CLAUDE_MD"; then
    echo "  PASS  ## $section"
  else
    echo "  FAIL  ## $section"
    MISSING+=("$section")
  fi
done
if [ ${#MISSING[@]} -gt 0 ]; then
  echo "[implement] Missing sections: ${MISSING[*]} — re-running Step 1 sync"
  # Re-run Step 1 sync, then re-verify ONCE; if still missing → FATAL.
fi
```

Do NOT append content — only verify. Missing sections mean the workspace template
(`.ralph/CLAUDE.md`) is out of sync with this required list.
If a second sync still fails, log `FATAL: CLAUDE.md template missing sections` and
stop — do not launch Ralph against an incomplete rule set.

## Step 8.5: PRD Summary → Wiki

Record the finalized PRD summary into wiki before launch. See `steps/08-wiki-record.md` for full details.

**Summary:**
1. Check `wiki/` directory exists — skip if absent
2. Determine current phase number from manifest or default to 1
3. Read prd.json, extract structured summary → `wiki/sources/<name>-phase-N-prd-summary.md`
4. Invoke `/wiki-ingest <filename>` to create/update wiki pages
5. Log result — non-blocking, never delay launch

**Quick check:**

```bash
# Prefer project-level wiki, fallback to workspace-level
WIKI_DIR="${PROJECT_DIR:+$PROJECT_DIR/wiki}"
[ ! -d "$WIKI_DIR" ] && WIKI_DIR="$WORKSPACE_ROOT/wiki"
if [ -d "$WIKI_DIR" ]; then
  echo "[implement] Wiki found — proceeding to PRD→wiki record (Step 8.5)"
  # → Claude executes steps/08-wiki-record.md
else
  echo "[implement] No wiki/ — skip PRD→wiki (Step 8.5)"
fi
```

## Step 9: Wiki-lint

If `wiki/` exists in the project or workspace (check `$PROJECT_DIR/wiki/` first, then `$WORKSPACE_ROOT/wiki/`), run `wiki-lint audit` to verify structural health including any newly ingested PRD content:

```bash
if [ -d "../wiki" ]; then
  echo "[implement] Wiki found — running pre-flight lint..."
  # The AI should run /wiki-lint audit here
  # Results feed into the launch summary
fi
```

- If lint passes: proceed to launch
- If lint finds issues: report them but do NOT block launch (wiki issues shouldn't block implementation)
- Include lint results in the memory protocol summary

## Step 10: Launch Ralph in tmux

**Runtime CWD guard** — verify PROJECT_DIR is a git repo before launch:

```bash
PROJECT_DIR="projects/$PROJECT_NAME"
[ -d "$PROJECT_DIR/.git" ] || { echo "FATAL: $PROJECT_DIR is not a git repo"; exit 1; }
```

**Dynamic iteration limit:**

```bash
if [ "$MODE" = "multi" ]; then
  MAX_ITER=20
else
  STORY_COUNT=$(jq '.userStories | length' "$PRD_FILE" 2>/dev/null || echo "0")
  if [ "$STORY_COUNT" -le 4 ]; then MAX_ITER=10
  elif [ "$STORY_COUNT" -le 7 ]; then MAX_ITER=15
  else MAX_ITER=20; fi
fi
```

**Launch:**

```bash
SESSION_NAME="ralph-${PROJECT_NAME}"
WORKSPACE_ROOT="$(pwd)"

# Resolve MANIFEST_FILE to absolute path before passing to tmux.
# tmux CWD will be projects/$PROJECT_NAME/, so workspace-root-relative
# paths like "projects/.ralph/phases/manifest.json" will NOT resolve.
ABS_MANIFEST=""
if [ "$MODE" = "multi" ] && [ -n "$MANIFEST_FILE" ]; then
  ABS_MANIFEST="$(pwd)/$MANIFEST_FILE"
  if [ ! -f "$ABS_MANIFEST" ]; then
    echo "FATAL: manifest not found at $ABS_MANIFEST"
    exit 1
  fi
fi

# Pre-create and export RALPH_RUNTIME_DIR so downstream scripts don't
# need to derive it from MANIFEST_FILE path (which is wrong for
# shared-phases layout at projects/.ralph/phases/).
RALPH_RUNTIME_DIR="$(pwd)/.ralph/projects/${PROJECT_NAME}"
mkdir -p "$RALPH_RUNTIME_DIR/state" "$RALPH_RUNTIME_DIR/diagnostics" "$RALPH_RUNTIME_DIR/logs"

# Use workspace .ralph/ absolute path — do NOT copy scripts into project dir.
# This eliminates the copy-then-delete churn where Step 1 copies .ralph/ to
# the project and ralph-runner.sh immediately deletes it as "legacy cleanup".
RALPH_SCRIPT="$(pwd)/.ralph/ralph.sh"
[ -x "$RALPH_SCRIPT" ] || { echo "FATAL: $RALPH_SCRIPT not found or not executable"; exit 1; }

# Preserve PATH to ensure claude/harness commands are found in tmux
RALPH_CMD="export PROJECT_DIR=\$(pwd); export PATH=\"${PATH}\"; export RALPH_RUNTIME_DIR=\"${RALPH_RUNTIME_DIR}\"; \"$RALPH_SCRIPT\" --tool claude"
[ -n "$ABS_MANIFEST" ] && RALPH_CMD="$RALPH_CMD --manifest $ABS_MANIFEST"
RALPH_CMD="$RALPH_CMD $MAX_ITER 2>&1 | tee \"$RALPH_RUNTIME_DIR/logs/ralph-\$(date +%Y%m%d-%H%M).log\""

if [ -d /home/sandbox ]; then
  tmux new-session -d -s "$SESSION_NAME" -c "$PROJECT_DIR" \
    "export WORKSPACE_ROOT=${WORKSPACE_ROOT}; export HOME=/home/sandbox; $RALPH_CMD"
else
  tmux new-session -d -s "$SESSION_NAME" -c "$PROJECT_DIR" \
    "export WORKSPACE_ROOT=${WORKSPACE_ROOT}; $RALPH_CMD"
fi

sleep 2
tmux has-session -t "$SESSION_NAME" 2>/dev/null || {
  echo "WARN: tmux session exited immediately — falling back to foreground run"
  cd "$PROJECT_DIR" && RALPH_RUNTIME_DIR="$RALPH_RUNTIME_DIR" "$RALPH_SCRIPT" --tool claude $([ "$MODE" = "multi" ] && echo "--manifest $ABS_MANIFEST") $MAX_ITER
  exit $?
}
echo "[implement] OP: Launched Ralph in tmux '$SESSION_NAME' for task #${TASK_ID} \"${ITEM_TITLE}\""
```

## Step 11: Memory Protocol

Append to `projects/$PROJECT_NAME/memory/$(date +%Y-%m-%d).md`:

```markdown
## Implement — HH:MM UTC
- **Result**: OP | NO-OP | SKIP | FATAL
- **Item**: #<TASK_ID> "<title>" (or "none")
- **Action**: [Ralph launched / skipped / no items / FATAL: <reason>]
- **Duration**: ~Xs
- **Observation**: [one sentence]
```

Report:
- `HEARTBEAT_OK` — skip/no-op
- `HEARTBEAT_OK — Ralph launched for task #<TASK_ID>` — op
- `[implement] FATAL: <reason>` — fatal
