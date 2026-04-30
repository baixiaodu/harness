# Step 4: Pick Highest Priority Item

## 4a. Detect Execution Mode

```bash
resolve_manifest_file() {
  local shared="projects/.ralph/phases/manifest.json"
  local project_local="projects/$PROJECT_NAME/.ralph/phases/manifest.json"

  if [ -f "$shared" ]; then
    echo "$shared"
    echo "[implement] manifest source: shared ($shared)" >&2
  elif [ -f "$project_local" ]; then
    echo "$project_local"
    echo "[implement] manifest source: project-local ($project_local)" >&2
  else
    echo ""
  fi
}

MANIFEST_FILE=$(resolve_manifest_file)
MODE="single"
[ -n "$MANIFEST_FILE" ] && MODE="multi"
echo "[implement] Mode: $MODE"
```

## 4b. Multi-Phase Mode

```bash
if [ "$MODE" = "multi" ]; then
  LAST=$(jq '.lastCompletedPhase // 0' "$MANIFEST_FILE")

  # --- Auto-fix: update lastCompletedPhase from .status == "completed" phases
  # Find highest phase number with status = "completed"
  HIGHEST_COMPLETED=$(jq '[.phases[] | select(.status == "completed") | (.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber))] | max // 0' "$MANIFEST_FILE")
  if [ "$HIGHEST_COMPLETED" -gt "$LAST" ]; then
    echo "[implement] Sync lastCompletedPhase: $LAST → $HIGHEST_COMPLETED (from phase.status)"
    TMP_MANIFEST="${MANIFEST_FILE}.tmp"
    jq --argjson n "$HIGHEST_COMPLETED" '.lastCompletedPhase = $n | .currentPhase = ($n + 1)' "$MANIFEST_FILE" > "$TMP_MANIFEST" && mv "$TMP_MANIFEST" "$MANIFEST_FILE"
    LAST=$HIGHEST_COMPLETED
  fi

  # Support: .number (canonical), .phase (legacy), .id="phase-N" (new)
  # Filter: only phases with status != "completed"
  NEXT_PHASE=$(jq --argjson last "$LAST" '[.phases[] | select((.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber)) > $last and .status != "completed")] | first | (.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber))' "$MANIFEST_FILE")

  if [ -z "$NEXT_PHASE" ] || [ "$NEXT_PHASE" = "null" ]; then
    echo "[implement] NO-OP: All phases completed"
    # → Memory Protocol → HEARTBEAT_OK → exit
  fi

  TASK_ID="$NEXT_PHASE"
  # Support: .number (canonical), .phase (legacy), .id="phase-N" (new); .title/.name for title
  ITEM_TITLE=$(jq -r --argjson n "$NEXT_PHASE" '.phases[] | select((.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber)) == $n) | (.title // .name)' "$MANIFEST_FILE")
  ITEM_BRANCH=$(jq -r --argjson n "$NEXT_PHASE" '.phases[] | select((.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber)) == $n) | (.branchName // .branch_name // "agent/my-app")' "$MANIFEST_FILE")
  echo "[implement] Next phase: #$TASK_ID — $ITEM_TITLE"
fi
```

## 4c. Single-Phase Mode

```bash
if [ "$MODE" = "single" ]; then
  [ -f "ROADMAP.md" ] || { echo "FATAL: ROADMAP.md not found"; exit 1; }

  # Extract first "Building Now" item from ROADMAP.md
  # ROADMAP format: | # | Title | Priority | Status | ...
  # Status column contains "Building Now" or "🔄"
  FIRST_ITEM=$(grep -E '^\|.*Building Now\|' ROADMAP.md | head -1)
  if [ -z "$FIRST_ITEM" ]; then
    FIRST_ITEM=$(grep -E '^\|.*🔄\|' ROADMAP.md | head -1)
  fi
  if [ -z "$FIRST_ITEM" ]; then
    echo "[implement] NO-OP: No items in 'Building Now' status"
    # → Memory Protocol → HEARTBEAT_OK → exit
  fi

  # Extract task ID (first numeric field in the row)
  TASK_ID=$(echo "$FIRST_ITEM" | grep -oE '[0-9]+' | head -1)
  if [ -z "$TASK_ID" ]; then
    TASK_ID=1  # Fallback if no numeric ID found
  fi

  # Extract title (second pipe-delimited field after the ID)
  ITEM_TITLE=$(echo "$FIRST_ITEM" | awk -F'|' '{gsub(/^[ \t]+|[ \t]+$/, "", $4); print $4}')
  [ -z "$ITEM_TITLE" ] && ITEM_TITLE=$(echo "$FIRST_ITEM" | awk -F'|' '{gsub(/^[ \t]+|[ \t]+$/, "", $3); print $3}')
  echo "[implement] Single mode: #${TASK_ID} — ${ITEM_TITLE}"
fi
```

## 4d. Check Branch Existence

```bash
cd "projects/$PROJECT_NAME"
EXISTING=$(git branch --list "feat/$(printf '%03d' $TASK_ID)-*" --format='%(refname:short)' | head -1)
cd "$WORKSPACE_ROOT"

if [ -n "$EXISTING" ]; then
  echo "[implement] SKIP: Branch $EXISTING already exists for task #${TASK_ID}"
  # → Memory Protocol → HEARTBEAT_OK → exit
fi
```

If no valid item found: log `[implement] NO-OP: No validated items ready to build` → Memory Protocol → `HEARTBEAT_OK` → exit.
