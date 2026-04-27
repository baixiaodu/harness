#!/bin/bash
# ralph-resume.sh — Auto-resume wrapper for dead tmux sessions
# Detects dead sessions, finds incomplete phases, and relaunches ralph-phases.sh
# Includes exponential backoff to prevent resource exhaustion from crash loops.
#
# Usage: ./ralph-resume.sh [project-name]
# If no project given, finds all projects with incomplete phases.
# Designed to be called by:
#   - User: after a crash/session death
#   - Cron/heartbeat: periodic session health check
#   - implement skill: before launching new tmux session

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Directory resolution: find templates dir with both bash scripts and Python lib ---
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

# Source cross-platform date utilities
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"

# Workspace root = parent of templates dir
WORKSPACE_ROOT="$(dirname "$RALPH_TEMPLATES_DIR")"
export WORKSPACE_ROOT RALPH_TEMPLATES_DIR

# --- Exponential backoff ---

# Check if backoff is active. Returns 0 if resume is allowed, 1 if blocked.
check_backoff() {
  local ralph_dir="$1"
  local recovery_file="$ralph_dir/diagnostics/recovery-config.json"
  [ -f "$recovery_file" ] || return 0  # no config, allow resume

  local backoff
  backoff=$(jq '.resumeBackoff // null' "$recovery_file" 2>/dev/null || echo "null")
  [ "$backoff" = "null" ] && return 0

  local consecutive
  consecutive=$(echo "$backoff" | jq -r '.consecutiveResumes // 0')
  local max_resumes
  max_resumes=$(echo "$backoff" | jq -r '.maxConsecutiveResumes // 5')
  local next_allowed
  next_allowed=$(echo "$backoff" | jq -r '.nextAllowedAt // "now"')

  # Over max — mark unrecoverable
  if [ "$consecutive" -ge "$max_resumes" ]; then
    echo "[resume] UNRECOVERABLE: $consecutive consecutive resumes (max: $max_resumes)"
    echo "[resume] Manual intervention required. Check $ralph_dir/diagnostics/.alerts"
    echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|unrecoverable|session|$consecutive resumes exceeded|$(date +%s)" >> "$ralph_dir/diagnostics/.alerts"

    # Update session state so Guardian doesn't retry
    local state_file="$ralph_dir/state/session-state.json"
    if [ -f "$state_file" ]; then
      local tmp="${state_file}.tmp"
      jq '.session.status = "unrecoverable"' "$state_file" > "$tmp" 2>/dev/null && mv "$tmp" "$state_file"
    fi
    return 1
  fi

  # Not yet allowed — backoff still active
  local now_epoch
  now_epoch=$(date +%s)
  local next_epoch
  next_epoch=$(_ralph_date_to_epoch "$next_allowed")

  if [ "$now_epoch" -lt "$next_epoch" ]; then
    local wait=$((next_epoch - now_epoch))
    echo "[resume] Backoff active: waiting ${wait}s before next resume ($consecutive/$max_resumes)"
    return 1
  fi

  return 0
}

# Update backoff after a resume attempt.
# Usage: update_backoff "$RALPH_DIR" "$consecutive_count"
update_backoff() {
  local ralph_dir="$1"
  local consecutive="$2"
  local recovery_file="$ralph_dir/diagnostics/recovery-config.json"

  # Backoff sequence: 0s → 300s → 900s → 1800s → 3600s
  local wait_times=(0 300 900 1800 3600)
  local idx=$consecutive
  [ "$idx" -ge "${#wait_times[@]}" ] && idx=$((${#wait_times[@]} - 1))
  local wait=${wait_times[$idx]}
  local next_at
  next_at=$(_ralph_date_add_seconds "$wait")

  local tmp="${recovery_file}.tmp"
  jq \
    --argjson c "$((consecutive + 1))" \
    --arg next "$next_at" \
    --arg now "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")" \
    '.resumeBackoff = {
      consecutiveResumes: $c,
      lastResumeAt: $now,
      nextAllowedAt: $next,
      maxConsecutiveResumes: 5
    }' "$recovery_file" > "$tmp" 2>/dev/null && mv "$tmp" "$recovery_file"
}

# --- Resume single project ---

resume_project() {
  local project_name="$1"
  local project_dir="$WORKSPACE_ROOT/projects/$project_name"
  # Runtime state lives in workspace/.ralph/projects/<name>/
  local ralph_dir="$WORKSPACE_ROOT/.ralph/projects/$project_name"

  # Handle case where .ralph is at workspace/.ralph/ (single-project layout)
  if [ ! -d "$ralph_dir" ] || [ ! -f "$ralph_dir/state/session-state.json" ]; then
    # Check workspace-level .ralph (single-project or legacy layout)
    if [ -f "$WORKSPACE_ROOT/.ralph/state/session-state.json" ]; then
      ralph_dir="$WORKSPACE_ROOT/.ralph"
      project_dir="$WORKSPACE_ROOT"
    else
      echo "[resume] No Ralph state for '$project_name' — skip"
      return 1
    fi
  fi

  local state_file="$ralph_dir/state/session-state.json"

  # Check if tmux session is already alive
  local session_name="ralph-${project_name}"
  if tmux has-session -t "$session_name" 2>/dev/null; then
    echo "[resume] Session '$session_name' is alive — no resume needed"
    return 0
  fi

  # Check backoff
  if ! check_backoff "$ralph_dir"; then
    return 1
  fi

  # Check if session was running (not explicitly stopped)
  local status
  status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null || echo "unknown")

  case "$status" in
    running|recovering)
      # Interrupted — needs resume
      ;;
    complete)
      # Completed — check for next phase
      local manifest="$ralph_dir/phases/manifest.json"
      if [ -f "$manifest" ]; then
        local total completed
        total=$(jq '.totalPhases' "$manifest" 2>/dev/null || echo "0")
        completed=$(jq '.lastCompletedPhase // 0' "$manifest" 2>/dev/null || echo "0")
        if [ "$completed" -ge "$total" ]; then
          echo "[resume] Project '$project_name': all $total phases complete"
          return 0
        fi
        echo "[resume] Project '$project_name': phase $((completed + 1))/$total pending"
      else
        echo "[resume] Project '$project_name': already complete"
        return 0
      fi
      ;;
    stopped_max_iterations|stopped_all_skipped|stopped_empty_run|unrecoverable)
      echo "[resume] Project '$project_name': explicitly stopped (status=$status) — not resuming"
      return 1
      ;;
    *)
      echo "[resume] Project '$project_name': unknown status=$status — attempting resume"
      ;;
  esac

  local current_story
  current_story=$(jq -r '.currentStory.id // "none"' "$state_file" 2>/dev/null || echo "none")
  local attempt
  attempt=$(jq -r '.currentStory.attemptNumber // 0' "$state_file" 2>/dev/null || echo "0")
  echo "[resume] Project '$project_name': story=$current_story, attempt=$attempt"

  # Kill any dead session with same name
  tmux kill-session -t "$session_name" 2>/dev/null || true

  # Determine runner
  local runner="$ralph_dir/ralph.sh"
  local manifest="$ralph_dir/phases/manifest.json"
  if [ -f "$manifest" ]; then
    runner="$ralph_dir/ralph.sh"  # ralph.sh delegates to ralph-phases.sh automatically
  fi

  local ralph_cmd="bash $runner --tool claude 20"
  if [ -f "$manifest" ]; then
    ralph_cmd="bash $runner --tool claude --manifest $manifest 20"
  fi

  echo "  Launching: tmux new-session -d -s $session_name"
  echo "  Command: $ralph_cmd"

  if [ -d /home/sandbox ]; then
    tmux new-session -d -s "$session_name" -c "$project_dir" \
      "export WORKSPACE_ROOT=${WORKSPACE_ROOT}; export HOME=/home/sandbox; $ralph_cmd"
  else
    tmux new-session -d -s "$session_name" -c "$project_dir" \
      "export WORKSPACE_ROOT=${WORKSPACE_ROOT}; $ralph_cmd"
  fi

  # Update backoff
  local consecutive
  consecutive=$(jq '.resumeBackoff.consecutiveResumes // 0' "$state_file" 2>/dev/null || echo "0")
  # Use recovery-config.json for backoff tracking
  local recovery_file="$ralph_dir/diagnostics/recovery-config.json"
  if [ -f "$recovery_file" ]; then
    consecutive=$(jq '.resumeBackoff.consecutiveResumes // 0' "$recovery_file" 2>/dev/null || echo "0")
  fi
  update_backoff "$ralph_dir" "$consecutive"

  echo "[resume] Session '$session_name' launched"
  return 0
}

# --- Auto-resume all incomplete projects ---

resume_all() {
  local found=0
  local resumed=0

  # Scan project directories via workspace/.ralph/projects/<name>/
  for state_file in "$WORKSPACE_ROOT"/.ralph/projects/*/state/session-state.json; do
    [ -f "$state_file" ] || continue
    local project_name
    project_name=$(basename "$(dirname "$state_file")")
    local project_dir="$WORKSPACE_ROOT/projects/$project_name"

    [ -f "$state_file" ] || continue

    local status
    status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null || echo "unknown")
    case "$status" in
      running|recovering|complete|stopped_max_iterations|stopped_all_skipped|unrecoverable) ;;
      *) continue ;;  # never started or already archived
    esac

    local session="ralph-${project_name}"
    tmux has-session -t "$session" 2>/dev/null && continue

    found=$((found + 1))
    if resume_project "$project_name"; then
      resumed=$((resumed + 1))
    fi
  done

  # Also check workspace-level .ralph (single-project layout)
  if [ -f "$WORKSPACE_ROOT/.ralph/state/session-state.json" ]; then
    local state_file="$WORKSPACE_ROOT/.ralph/state/session-state.json"
    local status
    status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null || echo "unknown")
    if [[ "$status" == "running" || "$status" == "recovering" ]]; then
      tmux has-session -t "ralph-workspace" 2>/dev/null || {
        found=$((found + 1))
        if resume_project "workspace"; then
          resumed=$((resumed + 1))
        fi
      }
    fi
  fi

  echo ""
  if [ "$found" -eq 0 ]; then
    echo "[resume] No projects needing resume"
  else
    echo "[resume] Found $found projects needing resume, launched $resumed"
  fi
}

# --- Main ---

if [ $# -gt 0 ]; then
  # Resume specific project(s)
  for proj in "$@"; do
    resume_project "$proj"
  done
else
  # Auto-resume all incomplete
  resume_all
fi
