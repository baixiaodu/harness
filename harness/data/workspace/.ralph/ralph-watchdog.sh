#!/bin/bash
# ralph-watchdog.sh — On-demand Ralph health check and recovery
# Triggered by heartbeat (not a daemon) — checks staleness, diagnoses, recovers
#
# Usage: bash .ralph/ralph-watchdog.sh [project-name]
#   If project-name is omitted, scans all active ralph sessions

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Directory resolution: find dir with bash scripts + Python lib
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

RALPH_DIR="$WORKSPACE_DIR/.ralph"
HEARTBEAT_BASE="/tmp/ralph-heartbeat"
STALE_THRESHOLD=600  # 10 minutes

# --- Single project mode ---

check_project() {
  local project_name="$1"
  local session_name="ralph-${project_name}"
  local heartbeat_file="${HEARTBEAT_BASE}-${project_name}"
  local project_dir="$WORKSPACE_DIR/projects/${project_name}"

  # Resolve runtime dir: multi-project first, then single-project fallback
  local ralph_runtime_dir="$RALPH_DIR/projects/$project_name"
  if [ ! -d "$ralph_runtime_dir" ] && [ -f "$RALPH_DIR/state/session-state.json" ]; then
    # Single-project layout: state lives directly in workspace/.ralph/
    ralph_runtime_dir="$RALPH_DIR"
    project_dir="$WORKSPACE_DIR"
  fi

  local state_file="$ralph_runtime_dir/state/session-state.json"
  local progress_file="$ralph_runtime_dir/state/progress.txt"

  echo "[watchdog] Checking project: $project_name"

  # Check if tmux session is alive
  if tmux has-session -t "$session_name" 2>/dev/null; then
    # Session running — check heartbeat staleness
    if [ -f "$heartbeat_file" ]; then
      local last_heartbeats
      last_heartbeats=$(stat -f %m "$heartbeat_file" 2>/dev/null || stat -c %Y "$heartbeat_file" 2>/dev/null || echo "0")
      local now
      now=$(date +%s)
      local age=$((now - last_heartbeats))

      if [ "$age" -gt "$STALE_THRESHOLD" ]; then
        echo "[watchdog] WARNING: Heartbeat is ${age}s old (threshold: ${STALE_THRESHOLD}s) — session may be stuck"

        # Snapshot working tree BEFORE killing — preserves uncommitted changes
        if [ -f "$state_file" ]; then
          local current_story
          current_story=$(jq -r '.currentStory.id // "unknown"' "$state_file" 2>/dev/null || echo "unknown")
          source "$RALPH_TEMPLATES_DIR/ralph-state.sh" 2>/dev/null || true
          state_snapshot_working_tree "$ralph_runtime_dir" "$project_dir" "$current_story" 2>/dev/null || true
        fi

        # Kill the stuck session
        echo "[watchdog] Killing stuck session: $session_name"
        tmux kill-session -t "$session_name" 2>/dev/null || true

        # Run recovery
        bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$ralph_runtime_dir" "$project_dir"
        local recovery_result=$?

        if [ "$recovery_result" -eq 0 ]; then
          echo "[watchdog] Recovery applied — restarting session"
          restart_session "$project_name" "$session_name" "$project_dir"
        else
          echo "[watchdog] Recovery failed — manual intervention needed"
        fi
      else
        echo "[watchdog] OK — heartbeat is ${age}s old, session healthy"
      fi
    else
      echo "[watchdog] WARNING: No heartbeat file found for $project_name"
    fi
  else
    # Session not running — check if it was interrupted
    if [ -f "$state_file" ]; then
      local status
      status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null || echo "unknown")

      if [ "$status" = "running" ] || [ "$status" = "recovering" ]; then
        echo "[watchdog] Session $session_name not found but state says '$status' — interrupted run"

        # Check if we should recover
        local current_story
        current_story=$(jq -r '.currentStory.id // ""' "$state_file" 2>/dev/null || echo "")
        local attempt
        attempt=$(jq -r '.currentStory.attemptNumber // 0' "$state_file" 2>/dev/null || echo "0")

        if [ -n "$current_story" ] && [ "$attempt" -gt 0 ]; then
          echo "[watchdog] Story $current_story was on attempt $attempt — recovering"

          # Write a synthetic failure snapshot so recovery can work
          mkdir -p "$ralph_runtime_dir"
          local failure_file="$ralph_runtime_dir/diagnostics/failure-snapshot.json"
          local now
          now=$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")
          local timeout
          timeout=$(jq -r '.currentStory.timeoutSeconds // 900' "$state_file" 2>/dev/null || echo "900")
          local story_title
          story_title=$(jq -r '.currentStory.title // ""' "$state_file" 2>/dev/null || echo "")
          local iteration
          iteration=$(jq -r '.session.currentIteration // 0' "$state_file" 2>/dev/null || echo "0")

          cat > "$failure_file" << EOF
{
  "version": 1,
  "storyId": "$current_story",
  "storyTitle": "$story_title",
  "iteration": $iteration,
  "attemptNumber": $attempt,
  "exitCode": 1,
  "failureType": "crash",
  "timeoutSeconds": $timeout,
  "durationSeconds": 0,
  "timestamp": "$now",
  "lastOutputLines": ["Session interrupted — no output available"],
  "lastProgressEntry": "N/A",
  "recoveryAttempts": 0,
  "maxRecoveryAttempts": 3,
  "skipped": false,
  "diagnosis": {
    "category": "crash",
    "details": "Session interrupted unexpectedly"
  }
}
EOF

          bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$ralph_runtime_dir" "$project_dir"
          restart_session "$project_name" "$session_name" "$project_dir"
        else
          echo "[watchdog] No active story to recover — clean stop"
        fi
      else
        echo "[watchdog] Session not running, status=$status — no recovery needed"
      fi
    else
      echo "[watchdog] No state file — never started or already archived"
    fi
  fi
}

# --- Restart a Ralph session ---

restart_session() {
  local project_name="$1"
  local session_name="$2"
  local project_dir="$3"

  # Runtime state dir
  local ralph_runtime_dir="$RALPH_DIR/projects/$project_name"

  # Get timeout from recovery config if set
  local state_file="$ralph_runtime_dir/state/session-state.json"
  local recovery_file="$ralph_runtime_dir/diagnostics/recovery-config.json"
  local timeout=900

  if [ -f "$recovery_file" ] && [ -f "$state_file" ]; then
    local story_id
    story_id=$(jq -r '.currentStory.id // ""' "$state_file" 2>/dev/null || echo "")
    local override
    override=$(jq -r --arg sid "$story_id" '.storyTimeoutOverrides[$sid] // "0"' "$recovery_file" 2>/dev/null || echo "0")
    if [ "$override" != "0" ] && [ -n "$override" ]; then
      timeout=$override
      echo "[watchdog] Using recovery timeout: ${timeout}s for $story_id"
    fi
  fi

  # Update state: status=running
  if [ -f "$state_file" ]; then
    local tmp="${state_file}.tmp"
    jq '.session.status = "running"' "$state_file" > "$tmp" && mv "$tmp" "$state_file"
  fi

  # Determine which script to run
  local runner="$RALPH_TEMPLATES_DIR/ralph.sh"
  if [ -f "$ralph_runtime_dir/phases/manifest.json" ]; then
    runner="$RALPH_TEMPLATES_DIR/ralph.sh"
    echo "[watchdog] Using multi-phase runner"
  fi

  # Launch new tmux session
  tmux new-session -d -s "$session_name" -c "$project_dir" \
    "HOME=/home/sandbox $runner --tool claude 15 2>&1 | tee $ralph_runtime_dir/logs/ralph-\$(date +%Y%m%d-%H%M)-recovered.log"

  echo "[watchdog] Restarted session: $session_name (timeout: ${timeout}s)"
}

# --- Main ---

if [ -n "$1" ]; then
  # Single project mode
  check_project "$1"
else
  # Scan all active projects
  echo "[watchdog] Scanning for active Ralph sessions..."
  for session in $(tmux list-sessions -F '#{session_name}' 2>/dev/null | grep '^ralph-'); do
    project="${session#ralph-}"
    check_project "$project"
  done

  # Also check multi-project runtime dirs that may have crashed
  for state_file in "$WORKSPACE_DIR"/.ralph/projects/*/state/session-state.json; do
    if [ -f "$state_file" ]; then
      project=$(basename "$(dirname "$state_file")")
      session="ralph-${project}"

      if ! tmux has-session -t "$session" 2>/dev/null; then
        check_project "$project"
      fi
    fi
  done

  # Also check single-project layout (session-state.json directly in workspace/.ralph/)
  if [ -f "$WORKSPACE_DIR/.ralph/state/session-state.json" ]; then
    if ! tmux has-session -t "ralph-workspace" 2>/dev/null; then
      check_project "workspace"
    fi
  fi
fi
