# Step 2 & 3: Guards — tmux Session + Unmerged Branches

## Guard 1: tmux Session Check

```bash
SESSION_NAME="ralph-${PROJECT_NAME}"
tmux has-session -t "$SESSION_NAME" 2>/dev/null && {
  HEARTBEAT_FILE="/tmp/ralph-heartbeat-${PROJECT_NAME}"
  if [ -f "$HEARTBEAT_FILE" ]; then
    HEARTBEAT_AGE=$(( $(date +%s) - $(stat -f %m "$HEARTBEAT_FILE" 2>/dev/null || stat -c %Y "$HEARTBEAT_FILE") ))
    if [ "$HEARTBEAT_AGE" -le 600 ]; then
      echo "[implement] SKIP: Ralph session already running for ${PROJECT_NAME}"
      # → Memory Protocol → HEARTBEAT_OK → exit
    else
      echo "[implement] Stale session (${HEARTBEAT_AGE}s) — killing zombie"
      tmux kill-session -t "$SESSION_NAME" 2>/dev/null || true
      rm -f "$HEARTBEAT_FILE"
    fi
  fi
}
```

Session alive + heartbeat ≤ 10min → **SKIP**. Stale → kill and continue.

## Guard 2: Execution Consistency Check (NEW)

Detect "plan ready but Ralph never started" — the root cause of silent stalls.

```bash
STATE_FILE=".ralph/projects/${PROJECT_NAME}/state/session-state.json"
PRD_FILE=".ralph/projects/${PROJECT_NAME}/state/prd.json"
MANIFEST_FILE=".ralph/projects/${PROJECT_NAME}/phases/manifest.json"

# Case A: prd.json exists but no session-state → plan completed, implement never ran
if [ -f "$PRD_FILE" ] && [ ! -f "$STATE_FILE" ]; then
  echo "[implement] Detected ready prd.json without session state — auto-resuming"
  # Continue to Step 4 (do NOT skip)
fi

# Case B: session-state exists but status is "planned" → previous run was interrupted before Ralph launch
if [ -f "$STATE_FILE" ]; then
  SESSION_STATUS=$(jq -r '.session.status // "unknown"' "$STATE_FILE" 2>/dev/null || echo "unknown")
  if [ "$SESSION_STATUS" = "planned" ]; then
    echo "[implement] Previous session stalled at 'planned' — resuming"
    # Continue to Step 4
  fi
fi

# Case C: manifest.json exists but no prd.json → plan generated but pre-generation never ran
if [ -f "$MANIFEST_FILE" ] && [ ! -f "$PRD_FILE" ]; then
  echo "[implement] Manifest exists but prd.json missing — will pre-generate (Step 4)"
  # Continue to Step 4
fi
```

**Key insight:** The previous architecture only guarded against "already running" and "blocked by branches". It never checked "should be running but isn't". This guard closes that gap.

## Guard 3: Unmerged Feature Branch Check

```bash
cd "projects/$PROJECT_NAME"
UNMERGED=()
for branch in $(git branch --list 'feat/*' --format='%(refname:short)'); do
  git branch -a --contains "$branch" | grep -q 'agent/[^ ]*$' || UNMERGED+=("$branch")
done
cd "$WORKSPACE_ROOT"
```

**If unmerged branches exist**: call `/merge-completed` to auto-merge completed ones.

After merge attempt:
- All merged → proceed to Step 4
- Still unmerged (CI red or no MR) → log `[implement] SKIP: Feature branch awaiting merge or CI fix` → Memory Protocol → `HEARTBEAT_OK` → exit
