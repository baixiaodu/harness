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
STALE_THRESHOLD=600  # 10 minutes

# --- Single project mode ---

check_project() {
  local project_name="$1"
  local session_name="ralph-${project_name}"
  local project_dir="$WORKSPACE_DIR/projects/${project_name}"
  local heartbeat_persistent="$ralph_runtime_dir/state/.heartbeat"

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
    if [ -f "$heartbeat_persistent" ]; then
      local last_heartbeats
      last_heartbeats=$(stat -f %m "$heartbeat_persistent" 2>/dev/null || stat -c %Y "$heartbeat_persistent" 2>/dev/null || echo "0")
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

        # Backup state before recovery so we can rollback if restart fails
        local _state_backup="${state_file}.recovery-backup"
        cp "$state_file" "$_state_backup" 2>/dev/null || true

        # Run recovery
        bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$ralph_runtime_dir" "$project_dir"
        local recovery_result=$?

        if [ "$recovery_result" -eq 0 ]; then
          echo "[watchdog] Recovery applied — restarting session"
          if restart_session "$project_name" "$session_name" "$project_dir"; then
            rm -f "$_state_backup"
          else
            echo "[watchdog] Restart failed — rolling back state"
            mv "$_state_backup" "$state_file" 2>/dev/null || true
            echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|restart_failed|${project_name}|recovery succeeded but restart failed — state rolled back|$(date +%s)" >> "$ralph_runtime_dir/diagnostics/.alerts"
          fi
        else
          echo "[watchdog] Recovery failed — manual intervention needed"
          rm -f "$_state_backup"
        fi
      else
        echo "[watchdog] OK — heartbeat is ${age}s old, session healthy"
      fi
    else
      echo "[watchdog] WARNING: No persistent heartbeat found for $project_name"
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

          # Infer failure type from overseer's last alert instead of hardcoding "crash"
          local _failure_type="crash"
          local _diagnosis_details="Session interrupted unexpectedly"
          local _overseer_status="$ralph_runtime_dir/diagnostics/overseer-status.json"
          if [ -f "$_overseer_status" ]; then
            local _last_alert
            _last_alert=$(jq -r '.alerts[-1].type // ""' "$_overseer_status" 2>/dev/null || echo "")
            case "$_last_alert" in
              timeout_escalation|timeout_skip)
                _failure_type="timeout"
                _diagnosis_details="Timeout escalation detected by overseer (alert: $_last_alert)"
                ;;
              memory_danger|memory_pressure)
                _failure_type="oom_kill"
                _diagnosis_details="Memory pressure detected by overseer (alert: $_last_alert)"
                ;;
              spinning)
                _failure_type="idle_loop"
                _diagnosis_details="Agent spinning detected by overseer"
                ;;
              stuck_story)
                _failure_type="crash"
                _diagnosis_details="Story stuck detected by overseer"
                ;;
            esac
          fi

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
  "failureType": "$_failure_type",
  "timeoutSeconds": $timeout,
  "durationSeconds": 0,
  "timestamp": "$now",
  "lastOutputLines": ["Session interrupted — no output available"],
  "lastProgressEntry": "N/A",
  "recoveryAttempts": 0,
  "maxRecoveryAttempts": 3,
  "skipped": false,
  "diagnosis": {
    "category": "$_failure_type",
    "details": "$_diagnosis_details"
  }
}
EOF

          # Backup state before recovery so we can rollback if restart fails
          local _state_backup2="${state_file}.recovery-backup"
          cp "$state_file" "$_state_backup2" 2>/dev/null || true

          bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$ralph_runtime_dir" "$project_dir"
          local _recovery_result2=$?

          if [ "$_recovery_result2" -eq 0 ]; then
            if ! restart_session "$project_name" "$session_name" "$project_dir"; then
              echo "[watchdog] Restart failed — rolling back state"
              mv "$_state_backup2" "$state_file" 2>/dev/null || true
              echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|restart_failed|${project_name}|recovery succeeded but restart failed — state rolled back|$(date +%s)" >> "$ralph_runtime_dir/diagnostics/.alerts"
            else
              rm -f "$_state_backup2"
            fi
          else
            echo "[watchdog] Recovery failed — manual intervention needed"
            rm -f "$_state_backup2"
          fi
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

  # Update state: status=running (via unified state API)
  if [ -f "$state_file" ]; then
    source "$RALPH_TEMPLATES_DIR/ralph-state.sh" 2>/dev/null || true
    state_mark_session_status "$state_file" "running" 2>/dev/null || true
  fi

  # Determine which script to run
  local runner="$RALPH_TEMPLATES_DIR/ralph.sh"
  if [ -f "$ralph_runtime_dir/phases/manifest.json" ]; then
    runner="$RALPH_TEMPLATES_DIR/ralph.sh"
    echo "[watchdog] Using multi-phase runner"
  fi

  # Launch new tmux session
  if ! tmux new-session -d -s "$session_name" -c "$project_dir" \
    "HOME=/home/sandbox $runner --tool claude 15 2>&1 | tee $ralph_runtime_dir/logs/ralph-\$(date +%Y%m%d-%H%M)-recovered.log" 2>/dev/null; then
    echo "[watchdog] Failed to create tmux session: $session_name"
    return 1
  fi

  echo "[watchdog] Restarted session: $session_name (timeout: ${timeout}s)"
  return 0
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
