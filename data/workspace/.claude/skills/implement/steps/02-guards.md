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

## Guard 2: Unmerged Feature Branch Check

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
