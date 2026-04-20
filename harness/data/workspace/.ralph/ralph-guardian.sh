#!/bin/bash
# ralph-guardian.sh — External guardian: detect dead Ralph sessions
# and trigger auto-resume. Designed for cron/heartbeat (every 3 min).
# Lightweight, idempotent, no external dependencies.
#
# Usage: bash ralph-guardian.sh [--workspace /path]

set -eo pipefail

# Resolve workspace root
WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Accept explicit workspace path
while [[ $# -gt 0 ]]; do
  case $1 in
    --workspace) WORKSPACE="$2"; shift 2 ;;
    --workspace=*) WORKSPACE="${1#*=}"; shift ;;
    *) shift ;;
  esac
done

# Source template directory resolution: find dir with bash scripts + Python lib
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

# Source cross-platform date utilities
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"

# --- Resource budget check ---
check_system_resources() {
  # Check available memory before resuming
  # Returns 0 if resources are sufficient, 1 if not
  local free_mb=-1

  # Use Python health module for cross-platform memory check
  free_mb=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_memory_free_mb / 2>/dev/null || echo "-1")

  if [ "$free_mb" = "-1" ]; then
    # Fallback: allow resume if we can't detect memory
    echo "[guardian] WARNING: Cannot detect system memory — allowing resume"
    return 0
  fi

  # Require at least 500MB free to resume a session
  local min_free_mb=500
  if [ "$free_mb" -lt "$min_free_mb" ] 2>/dev/null; then
    echo "[guardian] INSUFFICIENT MEMORY: ${free_mb}MB free (need ${min_free_mb}MB)"
    return 1
  fi

  echo "[guardian] Memory check: ${free_mb}MB free — OK"
  return 0
}

# Update guardian marker (liveness proof for other watchers)
STATE_MARKER="$WORKSPACE/.ralph/.guardian-last-check"
date +%s > "$STATE_MARKER"

DETECTED=0
RESUMED=0

# Scan all projects with .ralph/session-state.json
for state_file in "$WORKSPACE"/projects/*/.ralph/session-state.json; do
  [ -f "$state_file" ] || continue

  project_dir=$(dirname "$(dirname "$state_file")")
  project_name=$(basename "$project_dir")
  session="ralph-${project_name}"
  ralph_dir="$project_dir/.ralph"

  # Skip if tmux session is alive
  tmux has-session -t "$session" 2>/dev/null && continue

  # Check session status
  status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null)

  # Only resume sessions that were actively running
  case "$status" in
    running|recovering) ;;
    *) continue ;;
  esac

  # Check heartbeat staleness (allow 10min grace for brief restarts)
  hb_file="/tmp/ralph-heartbeat-${project_name}"
  if [ -f "$hb_file" ]; then
    hb_age=$(( $(date +%s) - $(stat -f %m "$hb_file" 2>/dev/null || stat -c %Y "$hb_file" 2>/dev/null || echo 0) ))
    [ "$hb_age" -lt 600 ] && continue
  fi

  # Fallback: check persistent heartbeat
  hb_persistent="$ralph_dir/.heartbeat"
  if [ -f "$hb_persistent" ]; then
    hb_epoch=$(cut -d'|' -f2 "$hb_persistent" 2>/dev/null || echo 0)
    hb_age=$(( $(date +%s) - hb_epoch ))
    [ "$hb_age" -lt 600 ] && continue
  fi

  echo "[guardian] Dead session detected: $session (status=$status)"

  # Check backoff before resuming
  recovery_file="$ralph_dir/recovery-config.json"
  if [ -f "$recovery_file" ]; then
    backoff=$(jq '.resumeBackoff // null' "$recovery_file" 2>/dev/null || echo "null")
    if [ "$backoff" != "null" ]; then
      consecutive=$(echo "$backoff" | jq -r '.consecutiveResumes // 0')
      max_resumes=$(echo "$backoff" | jq -r '.maxConsecutiveResumes // 5')
      if [ "$consecutive" -ge "$max_resumes" ]; then
        echo "[guardian] UNRECOVERABLE: $consecutive resumes exceeded max ($max_resumes) — skipping"
        jq '.session.status = "unrecoverable"' "$state_file" > "${state_file}.tmp" 2>/dev/null && mv "${state_file}.tmp" "$state_file"
        continue
      fi
      next_allowed=$(echo "$backoff" | jq -r '.nextAllowedAt // "now"')
      now_epoch=$(date +%s)
      next_epoch=$(_ralph_date_to_epoch "$next_allowed")
      if [ "$now_epoch" -lt "$next_epoch" ]; then
        wait_time=$((next_epoch - now_epoch))
        echo "[guardian] Backoff active: ${wait_time}s remaining — skipping"
        continue
      fi
    fi
  fi

  DETECTED=$((DETECTED + 1))

  # Check system resources before resuming
  if ! check_system_resources; then
    echo "[guardian] Skipping resume for $project_name due to insufficient resources"
    echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|resource_budget|resume_blocked|insufficient_memory|$(date +%s)" >> "$ralph_dir/.alerts"
    continue
  fi

  # Trigger resume via ralph-resume.sh
  if bash "$RALPH_TEMPLATES_DIR/ralph-resume.sh" "$project_name" 2>&1; then
    RESUMED=$((RESUMED + 1))
    echo "[guardian] Resume successful for $project_name"
  else
    echo "[guardian] Resume failed for $project_name"
  fi
done

# Summary
if [ "$DETECTED" -eq 0 ]; then
  echo "[guardian] All sessions healthy — no action needed"
else
  echo "[guardian] Scan complete: $DETECTED dead sessions found, $RESUMED resumed"
fi
