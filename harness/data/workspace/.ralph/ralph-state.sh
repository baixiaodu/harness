#!/bin/bash
# ralph-state.sh — Thin bash wrapper delegating to Python state library
# Sourced by ralph.sh, ralph-phases.sh, ralph-watchdog.sh, ralph-recovery.sh
#
# All function signatures are preserved for backward compatibility.

RALPH_PYTHON="python3"

_python_cli() {
  # Run python3 cli.py <command> <path> --input <json>
  "$RALPH_PYTHON" "$RALPH_TEMPLATES_DIR/lib/cli.py" "$@"
}

# --- Portable flock wrapper (macOS compatibility) ---
# Uses util-linux flock if available, falls back to python3 fcntl.flock
_flock_x() {
  if command -v flock &>/dev/null; then
    flock -x "$@"
  else
    python3 -c "
import fcntl, sys
fd = int(sys.argv[1])
fcntl.flock(fd, fcntl.LOCK_EX)
" "$@"
  fi
}

# --- Cross-platform date utilities (single-source: Python) ---

# Parse ISO 8601 timestamp to epoch seconds
# Usage: _ralph_date_to_epoch "2026-04-16T10:30:00+08:00"
_ralph_date_to_epoch() {
  python3 -c "import sys; from datetime import datetime; print(int(datetime.fromisoformat(sys.argv[1]).timestamp()))" "$1" 2>/dev/null || echo 0
}

# Add seconds to current time and format as ISO 8601 (CST+8)
# Usage: _ralph_date_add_seconds 300
_ralph_date_add_seconds() {
  python3 -c "import sys; from datetime import datetime, timedelta, timezone; CST8=timezone(timedelta(hours=8)); print((datetime.now(CST8) + timedelta(seconds=int(sys.argv[1]))).strftime('%Y-%m-%dT%H:%M:%S+08:00'))" "$1" 2>/dev/null
}

# --- Signal file utilities (with locking) ---

# Write signal file with flock protection
# Usage: _ralph_write_signal "/path/.overseer-action" "TIMEOUT_OVERRIDE|US-001|1200"
_ralph_write_signal() {
  local signal_file="$1"
  local content="$2"
  local lock_file="${signal_file}.lock"

  # Use flock if available, otherwise fall back to mkdir-based lock
  if command -v flock &>/dev/null; then
    (
      flock -x 200
      echo "$content" > "$signal_file"
    ) 200>"$lock_file"
  else
    # Fallback: mkdir-based lock (atomic on POSIX)
    local lock_dir="${signal_file}.lock.d"
    local max_wait=5
    local waited=0
    while ! mkdir "$lock_dir" 2>/dev/null; do
      sleep 0.1
      waited=$((waited + 1))
      [ "$waited" -ge $((max_wait * 10)) ] && return 1
    done
    echo "$content" > "$signal_file"
    rmdir "$lock_dir"
  fi
}

# Read and delete signal file with flock protection
# Usage: signal=$(_ralph_read_signal "/path/.overseer-action")
_ralph_read_signal() {
  local signal_file="$1"
  local lock_file="${signal_file}.lock"

  [ ! -f "$signal_file" ] && return 1

  if command -v flock &>/dev/null; then
    (
      flock -x 200
      [ -f "$signal_file" ] && cat "$signal_file" && rm -f "$signal_file"
    ) 200>"$lock_file"
  else
    # Fallback: mkdir-based lock
    local lock_dir="${signal_file}.lock.d"
    local max_wait=5
    local waited=0
    while ! mkdir "$lock_dir" 2>/dev/null; do
      sleep 0.1
      waited=$((waited + 1))
      [ "$waited" -ge $((max_wait * 10)) ] && return 1
    done
    [ -f "$signal_file" ] && cat "$signal_file" && rm -f "$signal_file"
    rmdir "$lock_dir"
  fi
}

# --- Templates directory resolution ---
# Use shared resolution function from lib/resolve.sh
_ralph_state_self_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$_ralph_state_self_dir/lib/resolve.sh"

# Resolve RALPH_TEMPLATES_DIR — this runs every time the file is sourced.
# SCRIPT_DIR should already be set by the caller (ralph.sh, ralph-phases.sh, etc.)
# If not, default to the directory of this file.
if [ -z "${RALPH_TEMPLATES_DIR:-}" ]; then
  _caller_script_dir="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
  export RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$_caller_script_dir")"
fi

# --- Initialization ---

state_init() {
  local state_file="$1" project_name="$2" project_dir="$3"
  local session_name="$4" tool="$5" max_iterations="$6"
  local phase_num="${7:-}" total_phases="${8:-}" phase_title="${9:-}"
  local prd_file="$(dirname "$state_file")/prd.json"
  local prd_path="null"
  [ -f "$prd_file" ] && prd_path="\"$prd_file\""
  local phase_json=""
  if [ -n "$phase_num" ] && [ -n "$total_phases" ]; then
    phase_json=",\"phase_num\":$phase_num,\"total_phases\":$total_phases,\"phase_title\":\"$phase_title\""
  fi
  _python_cli init_state "$state_file" --input \
    "{\"project_name\":\"$project_name\",\"project_dir\":\"$project_dir\",\"session_name\":\"$session_name\",\"tool\":\"$tool\",\"max_iterations\":$max_iterations,\"prd_path\":$prd_path$phase_json}" \
    > /dev/null
}

state_set_phase() {
  local state_file="$1" phase_num="$2" total_phases="$3" phase_title="$4"
  _python_cli set_phase "$state_file" --input \
    "{\"phase_num\":$phase_num,\"total_phases\":$total_phases,\"phase_title\":\"$phase_title\"}" \
    > /dev/null
}

# --- Per-iteration state update ---

state_update_iteration() {
  local state_file="$1" iter="$2" ec="$3" dur="$4"
  local story_id="$5" story_title="$6" pending_ids="$7"
  local session_name="$8" timeout="${9:-900}"
  _python_cli update_iteration "$state_file" --input \
    "{\"iteration\":$iter,\"exit_code\":$ec,\"duration\":$dur,\"story_id\":\"$story_id\",\"story_title\":\"$story_title\",\"pending_ids\":$pending_ids,\"session_name\":\"$session_name\",\"timeout\":$timeout}" \
    > /dev/null
}

# --- Failure recording ---

state_record_failure() {
  local failure_file="$1" state_file="$2"
  local story_id="$3" story_title="$4" iteration="$5"
  local exit_code="$6" timeout="$7" duration="$8"
  local output="$9" progress_file="${10}" failure_type_override="${11:-}"

  # Extract last 10 output lines as JSON array
  local lines_json
  lines_json=$(echo "$output" | tail -10 | jq -R -s 'split("\n") | map(select(length > 0))' 2>/dev/null || echo "[]")

  local progress_entry="N/A"
  if [ -f "$progress_file" ]; then
    progress_entry=$(grep -v "^#\|^---\|^$" "$progress_file" 2>/dev/null | tail -5 | head -1 || echo "N/A")
    [ -z "$progress_entry" ] && progress_entry="N/A"
  fi

  local progress_path="null"
  [ -f "$progress_file" ] && progress_path="\"$progress_file\""

  local ft_arg=""
  [ -n "$failure_type_override" ] && ft_arg=",\"failure_type\":\"$failure_type_override\""

  _python_cli record_failure "$failure_file" --input \
    "{\"state_path\":\"$state_file\",\"story_id\":\"$story_id\",\"story_title\":\"$story_title\",\"iteration\":$iteration,\"exit_code\":$exit_code,\"timeout\":$timeout,\"duration\":$duration,\"last_output_lines\":$lines_json,\"last_progress_entry\":\"$progress_entry\",\"progress_path\":$progress_path$ft_arg}" \
    > /dev/null
}

# --- Story completion ---

state_record_story_complete() {
  local state_file="$1" story_id="$2"
  local exit_code="${3:-0}" duration="${4:-0}"
  _python_cli record_story_complete "$state_file" --input \
    "{\"story_id\":\"$story_id\",\"exit_code\":$exit_code,\"duration\":$duration}" \
    > /dev/null
}

# --- Session status ---

state_mark_session_status() {
  local state_file="$1" status="$2"
  _python_cli mark_session_status "$state_file" --input \
    "{\"status\":\"$status\"}" \
    > /dev/null
}

# --- PRD and manifest file operations ---

state_prd_set_story_pass() {
  local prd_file="$1" story_id="$2" passes="${3:-false}"
  _python_cli prd_set_story_pass "$prd_file" --input \
    "{\"story_id\":\"$story_id\",\"passes\":$passes}" \
    > /dev/null
}

state_prd_add_stories() {
  local prd_file="$1" stories_json="$2"
  _python_cli prd_add_stories "$prd_file" --input \
    "{\"stories\":$stories_json}" \
    > /dev/null
}

state_manifest_update_phase() {
  local manifest_file="$1" current_phase="$2" last_completed_phase="$3"
  _python_cli manifest_update_phase "$manifest_file" --input \
    "{\"current_phase\":$current_phase,\"last_completed_phase\":$last_completed_phase}" \
    > /dev/null
}

state_adaptive_compute_phases() {
  local manifest_file="$1"
  _python_cli adaptive_compute_phases "$manifest_file" > /dev/null
}

# --- Diagnosis helpers (pure bash — no state mutation) ---

diagnose_failure() {
  local exit_code="$1" output_file="$2"
  [ "$exit_code" -eq 124 ] && { echo "timeout"; return; }
  [ "$exit_code" -eq 137 ] && { echo "oom_kill"; return; }
  if [ -f "$output_file" ]; then
    local content
    content=$(cat "$output_file" 2>/dev/null || echo "")
    echo "$content" | grep -qi "cannot find module\|command not found\|no such file\|module not found" && { echo "missing_dependency"; return; }
    echo "$content" | grep -qi "disk full\|no space left\|ENOSPC" && { echo "disk_full"; return; }
  fi
  echo "crash"
}

get_recovery_action() {
  case "$1" in
    timeout)           echo "increased_timeout_50pct" ;;
    oom_kill)          echo "clear_build_cache" ;;
    missing_dependency) echo "reinstall_deps" ;;
    disk_full)         echo "clean_artifacts" ;;
    *)                 echo "retry_as_is" ;;
  esac
}

# --- Recovery config helpers ---

get_timeout_override() {
  local recovery_file="$1" story_id="$2"
  [ -f "$recovery_file" ] || { echo "0"; return; }
  _python_cli get_timeout_override "$recovery_file" --input "{\"story_id\":\"$story_id\"}"
}

set_timeout_override() {
  local recovery_file="$1" story_id="$2" new_timeout="$3"
  _python_cli set_timeout_override "$recovery_file" --input \
    "{\"story_id\":\"$story_id\",\"timeout\":$new_timeout}"
}

# --- Working tree snapshot (git operations — stay in bash) ---

state_snapshot_working_tree() {
  local script_dir="$1" project_dir="$2" story_id="$3"
  local state_file="$script_dir/state/session-state.json"
  [ -d "$project_dir" ] || { echo "[snapshot] No project dir — skip" >&2; return; }
  _python_cli snapshot_working_tree "$state_file" --input \
    "{\"project_dir\":\"$project_dir\",\"story_id\":\"$story_id\"}" > /dev/null 2>&1 || true
  echo "[snapshot] Captured working tree for $story_id" >&2
}

state_restore_working_tree() {
  local script_dir="$1" project_dir="$2"
  local state_file="$script_dir/state/session-state.json"
  [ -f "$state_file" ] || return
  [ -d "$project_dir" ] || return
  cd "$project_dir" 2>/dev/null || return

  local stash_id story_id
  stash_id=$(_python_cli load_state "$state_file" 2>/dev/null | jq -r '.recovery.snapshots[-1].stashId // empty' 2>/dev/null)
  story_id=$(_python_cli load_state "$state_file" 2>/dev/null | jq -r '.recovery.snapshots[-1].storyId // empty' 2>/dev/null)

  if [ -n "$stash_id" ]; then
    if git stash list --format='%H' 2>/dev/null | grep -q "$stash_id"; then
      git stash pop "$stash_id" --quiet 2>/dev/null || { echo "[restore] Failed to pop stash $stash_id" >&2; return; }
      echo "[restore] Restored ${story_id} changes from stash $stash_id" >&2
    else
      echo "[restore] Stash $stash_id no longer exists — changes lost" >&2
    fi
    _python_cli restore_working_tree "$state_file" --input "{\"project_dir\":\"$project_dir\"}"
  fi
}

# --- Pre-story snapshot (for retry/rollback) ---

state_snapshot_pre_story() {
  local script_dir="$1" project_dir="$2" story_id="$3"
  local state_file="$script_dir/state/session-state.json"
  [ -d "$project_dir" ] || { echo "[pre-story-snapshot] No project dir — skip" >&2; return; }
  _python_cli snapshot_pre_story "$state_file" --input \
    "{\"state_file\":\"$state_file\",\"project_dir\":\"$project_dir\",\"story_id\":\"$story_id\"}" \
    > /dev/null 2>&1 || { echo "[pre-story-snapshot] WARNING: snapshot failed for $story_id" >&2; return 1; }
  echo "[pre-story-snapshot] Captured pre-story state for $story_id" >&2
}

state_restore_pre_story() {
  local script_dir="$1" project_dir="$2" story_id="$3"
  local state_file="$script_dir/state/session-state.json"
  local prd_file="$script_dir/state/prd.json"
  [ -f "$state_file" ] || { echo "[restore-pre-story] No state file — skip" >&2; return 1; }
  [ -d "$project_dir" ] || { echo "[restore-pre-story] No project dir — skip" >&2; return 1; }
  local prd_path="null"
  [ -f "$prd_file" ] && prd_path="\"$prd_file\""
  local result
  result=$(_python_cli restore_pre_story "$state_file" --input \
    "{\"state_file\":\"$state_file\",\"project_dir\":\"$project_dir\",\"story_id\":\"$story_id\",\"prd_file\":$prd_path}" 2>&1)
  local ok
  ok=$(echo "$result" | jq -r '.ok // false')
  if [ "$ok" = "true" ]; then
    echo "[restore-pre-story] Restored $story_id to pre-story state" >&2
    return 0
  else
    local err
    err=$(echo "$result" | jq -r '.error // "unknown"')
    echo "[restore-pre-story] WARNING: restore failed for $story_id: $err" >&2
    return 1
  fi
}

state_discard_pre_story_snapshot() {
  local script_dir="$1" project_dir="$2" story_id="$3"
  local state_file="$script_dir/state/session-state.json"
  [ -f "$state_file" ] || return
  [ -d "$project_dir" ] || return
  _python_cli discard_pre_story_snapshot "$state_file" --input \
    "{\"state_file\":\"$state_file\",\"project_dir\":\"$project_dir\",\"story_id\":\"$story_id\"}" \
    > /dev/null 2>&1 || true
  echo "[pre-story-snapshot] Discarded pre-story state for $story_id" >&2
}

# --- Story retry counter helpers ---

state_story_retry_get() {
  local state_file="$1" story_id="$2"
  _python_cli story_retry_get "$state_file" --input "{\"story_id\":\"$story_id\"}" 2>/dev/null | jq -r '.count // 0' || echo "0"
}

state_story_retry_increment() {
  local state_file="$1" story_id="$2"
  _python_cli story_retry_increment "$state_file" --input "{\"story_id\":\"$story_id\"}" 2>/dev/null | jq -r '.count // 0' || echo "0"
}

state_story_retry_reset() {
  local state_file="$1" story_id="$2"
  _python_cli story_retry_reset "$state_file" --input "{\"story_id\":\"$story_id\"}" > /dev/null 2>&1 || true
}

# --- Recovery context ---

state_build_recovery_context() {
  local state_file="$1" prd_file="${2:-}"
  [ -f "$state_file" ] || { echo '{"error":"no state file"}'; return; }
  local prd_path="null"
  [ -n "$prd_file" ] && [ -f "$prd_file" ] && prd_path="\"$prd_file\""
  _python_cli build_recovery_context "$state_file" --input "{\"prd_path\":$prd_path}"
}

# --- Self-healing ---

state_self_heal() {
  local runtime_dir="${1:-$RALPH_RUNTIME_DIR}"
  [ -d "$runtime_dir" ] || { echo '{"error":"no runtime dir"}'; return 1; }
  _python_cli self_heal_check /dev/null --input "{\"runtime_dir\":\"$runtime_dir\"}"
}
