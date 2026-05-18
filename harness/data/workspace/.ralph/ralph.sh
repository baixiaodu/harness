#!/bin/bash
# Ralph Wiggum - Long-running AI agent loop
# Usage: ./ralph.sh [--tool amp|claude] [max_iterations]

set -eo pipefail

# Parse arguments
TOOL="claude"  # Default to claude (amp is deprecated)
MAX_ITERATIONS=10
PHASE_NUM=""
NO_OVERSEER=false

while [[ $# -gt 0 ]]; do
  case $1 in
    --tool)
      TOOL="$2"
      shift 2
      ;;
    --tool=*)
      TOOL="${1#*=}"
      shift
      ;;
    --manifest)
      MANIFEST_FILE="$2"
      shift 2
      ;;
    --manifest=*)
      MANIFEST_FILE="${1#*=}"
      shift
      ;;
    --phase)
      PHASE_NUM="$2"
      shift 2
      ;;
    --phase=*)
      PHASE_NUM="${1#*=}"
      shift
      ;;
    --no-overseer)
      NO_OVERSEER=true
      shift
      ;;
    *)
      # Assume it's max_iterations if it's a number
      if [[ "$1" =~ ^[0-9]+$ ]]; then
        MAX_ITERATIONS="$1"
      fi
      shift
      ;;
  esac
done

# Validate tool choice
if [[ "$TOOL" != "amp" && "$TOOL" != "claude" ]]; then
  echo "Error: Invalid tool '$TOOL'. Must be 'amp' or 'claude'."
  exit 1
fi
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Directory resolution: single source of truth ---
# Templates (CLAUDE.md, prompt.md, ralph-state.sh) live in workspace/.ralph/
# Runtime state (prd.json, progress.txt, session-state.json) lives in workspace/.ralph/projects/<name>/
source "$SCRIPT_DIR/lib/resolve.sh" || { echo "ERROR: resolve.sh missing"; exit 1; }
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

# Runtime directory = workspace/.ralph/projects/<project-name>/
# Respect RALPH_RUNTIME_DIR if already provided by the orchestrator (e.g. harness CLI).
# Otherwise, derive from PROJECT_DIR (project name = basename of project directory).
# Fallback: detect single-project layout (state/ in templates dir) vs multi-project.
if [ -n "${RALPH_RUNTIME_DIR:-}" ]; then
  : # keep orchestrator-provided value
elif [ -n "${PROJECT_DIR:-}" ]; then
  RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR/projects/$(basename "$PROJECT_DIR")"
else
  # Single-project layout: runtime state lives directly in templates dir
  if [ -f "$RALPH_TEMPLATES_DIR/state/prd.json" ] || [ -f "$RALPH_TEMPLATES_DIR/state/session-state.json" ]; then
    RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR"
  else
    # Try to infer project name from tmux session
    _session_name=""
    if [ -n "${TMUX:-}" ]; then
      _session_name=$(tmux display-message -p "#S" 2>/dev/null || echo "")
      if [[ "$_session_name" == ralph-* ]]; then
        _session_name="${_session_name#ralph-}"
        RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR/projects/$_session_name"
      fi
    fi
    # Final fallback: use templates dir with warning
    if [ -z "${RALPH_RUNTIME_DIR:-}" ]; then
      RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR"
      echo "  [ralph] WARNING: Could not determine RALPH_RUNTIME_DIR. Using $RALPH_TEMPLATES_DIR (single-project mode)." >&2
    fi
  fi
fi
mkdir -p "$RALPH_RUNTIME_DIR" "$RALPH_RUNTIME_DIR/state" "$RALPH_RUNTIME_DIR/diagnostics" "$RALPH_RUNTIME_DIR/logs"

export RALPH_TEMPLATES_DIR RALPH_RUNTIME_DIR

# Source state management library from templates
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"
source "$RALPH_TEMPLATES_DIR/ralph-runner.sh"
source "$RALPH_TEMPLATES_DIR/ralph-loop-handlers.sh"

PRD_FILE="$RALPH_RUNTIME_DIR/state/prd.json"
PROGRESS_FILE="$RALPH_RUNTIME_DIR/state/progress.txt"
ARCHIVE_DIR="$RALPH_RUNTIME_DIR/archives"
LAST_BRANCH_FILE="$RALPH_RUNTIME_DIR/state/.last-branch"
STATE_FILE="$RALPH_RUNTIME_DIR/state/session-state.json"
ACTION_SIGNAL="$RALPH_RUNTIME_DIR/state/.overseer-action"  # signals from overseer daemon

# --- Memory detection helper ---
# macOS caches aggressively: inactive + speculative pages are reclaimable on demand.
# free + purgeable + speculative + inactive = realistic available memory.
# Must match health.py _macos_memory_free_mb() and overseer.py detect_memory_pressure().
_get_free_memory_mb() {
  vm_stat 2>/dev/null | awk '
    /page size of/ { page_size = $8 }
    /Pages free:/ { free_pages = $3 + 0 }
    /Pages purgeable:/ { purgeable_pages = $3 + 0 }
    /Pages speculative:/ { speculative_pages = $3 + 0 }
    /Pages inactive:/ { inactive_pages = $3 + 0 }
    END {
      if (page_size == "") page_size = 4096
      total_available = free_pages + purgeable_pages + speculative_pages + inactive_pages
      print int(total_available * page_size / 1024 / 1024)
    }
  ' 2>/dev/null || echo "0"
}

# --- Logging helper ---
_log_event() {
  local level="$1" scope="$2" event="$3" event_data="${4:-null}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" log_event "" \
    --input "{\"level\":\"$level\",\"scope\":\"$scope\",\"event\":\"$event\",\"session_id\":\"$SESSION_ID\",\"data\":$event_data}" \
    > /dev/null 2>&1 || true
}

# Run a critical state operation. On failure, log the error and warn to console
# instead of silently swallowing it. The script continues regardless.
_safe_state_op() {
  local op_name="$1"
  shift
  local _stderr
  _stderr=$(mktemp)
  if "$@" 2>"$_stderr"; then
    rm -f "$_stderr"
    return 0
  else
    local _ec=$?
    local _err
    _err=$(head -5 "$_stderr")
    rm -f "$_stderr"
    echo "  [state] WARNING: $op_name failed (exit=$_ec): $_err" >&2
    _log_event "WARN" "ralph" "state_op_failed" "{\"operation\":\"$op_name\",\"exit_code\":$_ec}" 2>/dev/null || true

    # Exit code 2 = Pydantic ValidationError (state corruption) → auto-heal
    if [ "$_ec" -eq 2 ] && [[ "$_err" == *"validation error"* || "$_err" == *"ValidationError"* || "$_err" == *"state corruption"* ]]; then
      echo "  [self-heal] State corruption detected — attempting auto-repair..." >&2
      if [ -n "${RALPH_RUNTIME_DIR:-}" ] && [ -d "$RALPH_RUNTIME_DIR" ]; then
        HEAL_RESULT=$(state_self_heal "$RALPH_RUNTIME_DIR" 2>/dev/null || echo '{"healed":0}')
        HEAL_COUNT=$(echo "$HEAL_RESULT" | jq -r '.healed // 0')
        if [ "$HEAL_COUNT" -gt 0 ] 2>/dev/null; then
          echo "  [self-heal] Repaired $HEAL_COUNT issue(s) — retrying $op_name..." >&2
          _log_event "INFO" "ralph" "self_heal_retry" "{\"operation\":\"$op_name\",\"healed\":$HEAL_COUNT}" 2>/dev/null || true
          # Retry the operation once
          if "$@" 2>/dev/null; then
            echo "  [self-heal] Retry succeeded" >&2
            return 0
          fi
          echo "  [self-heal] Retry still failed" >&2
        fi
      fi
    fi
    return $_ec
  fi
}

# --- Lightweight tracing helpers ---
# Trace file path (JSON Lines, one span per line)
TRACE_FILE="${RALPH_RUNTIME_DIR:-/tmp}/logs/traces.jsonl"

_trace_span_start() {
  local trace_id="$1" span_id="$2" parent_id="${3:-}" name="$4"
  local attrs="${5:-{}}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" trace_start "$TRACE_FILE" \
    --input "{\"trace_id\":\"$trace_id\",\"span_id\":\"$span_id\",\"parent_id\":\"$parent_id\",\"name\":\"$name\",\"attributes\":$attrs}" \
    > /dev/null 2>&1 || true
}

_trace_span_end() {
  local trace_id="$1" span_id="$2"
  local attrs="${3:-{}}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" trace_end "$TRACE_FILE" \
    --input "{\"trace_id\":\"$trace_id\",\"span_id\":\"$span_id\",\"attributes\":$attrs}" \
    > /dev/null 2>&1 || true
}

# --- Pre-flight checks (via Python IPC) ---
echo "=== Pre-flight checks ==="

# Clean up stale temp files from crashed runs
rm -f /tmp/ralph-prompt-*.md /tmp/ralph-iter-*.out "$RALPH_RUNTIME_DIR/state"/*.tmp "$RALPH_RUNTIME_DIR/diagnostics"/*.tmp 2>/dev/null || true

# Multi-phase manifest check happens BEFORE preflight (preflight_run validates prd.json
# but we must intercept manifest mode to delegate to ralph-phases.sh first).
if [ -n "$MANIFEST_FILE" ] && [ -f "$MANIFEST_FILE" ]; then
  echo "  Multi-phase mode detected: $MANIFEST_FILE"
  # Ensure env vars are exported so ralph-phases.sh inherits them via exec
  export PROJECT_DIR RALPH_RUNTIME_DIR RALPH_TEMPLATES_DIR
  exec bash "$RALPH_TEMPLATES_DIR/ralph-phases.sh" --manifest "$MANIFEST_FILE" --tool "$TOOL" \
    ${PHASE_NUM:+--phase "$PHASE_NUM"} ${NO_OVERSEER:+--no-overseer} "$MAX_ITERATIONS"
  exit $?
fi

# Single Python call replaces: disk check, memory check, prd validation,
# project dir detection, node_modules, .gitignore, prd_order, auto-populate
PREFLIGHT_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" preflight_run "$RALPH_RUNTIME_DIR" \
  --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\",\"project_dir\":\"${PROJECT_DIR:-}\",\"manifest_file\":\"${MANIFEST_FILE:-}\",\"ralph_auto_install\":${RALPH_AUTO_INSTALL:-0}}" 2>/dev/null || echo '{"ok":false,"checks":[{"name":"preflight","status":"fail","detail":"preflight_run IPC failed"}]}')

PREFLIGHT_OK=$(echo "$PREFLIGHT_RESULT" | jq -r '.ok // false')
if [ "$PREFLIGHT_OK" != "true" ]; then
  echo "$PREFLIGHT_RESULT" | jq -r '.checks[] | select(.status == "fail") | "FAIL: \(.name) — \(.detail)"'
  exit 1
fi

# Report all check results (pass + warn)
echo "$PREFLIGHT_RESULT" | jq -r '.checks[] | "  \(.name): \(.status) — \(.detail)"'

# Export resolved project dir from preflight
PROJECT_DIR=$(echo "$PREFLIGHT_RESULT" | jq -r '.project_dir // ""')
export PROJECT_DIR

# Export workspace root so Ralph agent can resolve absolute paths to skill scripts
# RALPH_TEMPLATES_DIR = workspace/.ralph/; its parent IS the workspace root
WORKSPACE_ROOT="$(dirname "$RALPH_TEMPLATES_DIR")"
export WORKSPACE_ROOT

# Report story counts
TOTAL_STORIES=$(jq '.userStories | length' "$PRD_FILE" 2>/dev/null || echo "0")
PENDING_STORIES=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
COMPLETED_STORIES=$((TOTAL_STORIES - PENDING_STORIES))
echo "  Stories: $COMPLETED_STORIES/$TOTAL_STORIES completed, $PENDING_STORIES pending"
echo ""

# --- Session state initialization ---

PROJECT_NAME=$(basename "$PROJECT_DIR" 2>/dev/null || echo "unknown")
HEARTBEAT_PERSISTENT="$RALPH_RUNTIME_DIR/state/.heartbeat"
# Backward-compat alias for ralph-loop-handlers.sh
HEARTBEAT_FILE="$HEARTBEAT_PERSISTENT"

# Generate a stable session ID for this run
SESSION_ID="ralph-${PROJECT_NAME}-$(date +%Y%m%d-%H%M%S)"
RALPH_PID_FILE="$RALPH_RUNTIME_DIR/state/.ralph-shell.pid"

# --- Process lifecycle: PID file + child cleanup + signal traps ---
_cleanup_children() {
  # Kill all child processes (gtimeout, claude, etc.) to prevent orphans
  pkill -P $$ 2>/dev/null || true
}

# Check ralph-spawned claude concurrency via Python detector.
# Returns JSON to stdout; empty string on failure (caller fail-opens).
# Pass current bash PID so detector can exclude self when invoked via subshell.
_check_concurrency() {
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" check_concurrency "" \
    --input "{\"self_pid\":$$}" 2>/dev/null
}

# --- Plugin pipeline helpers ---
PLUGIN_ERROR_LOG="${RALPH_RUNTIME_DIR:-/tmp}/logs/plugin-errors.log"
_plugins_event() {
  # _plugins_event <event> [story_id] [story_title] [iteration]
  # Fires a hook against the loaded plugin registry.
  # Errors are logged to plugin-errors.log but do not kill the iteration.
  local event="$1"
  local story_id="${2:-}"
  local story_title="${3:-}"
  local iter="${4:-0}"
  local ctx_json
  ctx_json=$(jq -nc \
    --arg ev "$event" \
    --arg pd "${PROJECT_DIR:-}" \
    --arg rd "${RALPH_TEMPLATES_DIR:-}" \
    --arg sid "$story_id" \
    --arg st "$story_title" \
    --argjson it "${iter:-0}" \
    '{event:$ev, ctx:{project_dir:$pd, runtime_dir:$rd, story_id:$sid, story_title:$st, iteration:$it}}' 2>/dev/null) || return 0
  mkdir -p "$(dirname "$PLUGIN_ERROR_LOG")"
  local _pe_tmp
  _pe_tmp=$(mktemp)
  if ! python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" plugins_event "" --input "$ctx_json" >/dev/null 2>"$_pe_tmp"; then
    if [ -s "$_pe_tmp" ]; then
      cat "$_pe_tmp" >> "$PLUGIN_ERROR_LOG"
    fi
    jq -nc \
      --arg ts "$(date -u +%Y-%m-%dT%H:%M:%S+08:00)" \
      --arg event "$event" \
      --arg sid "${story_id:-}" \
      '{ts:$ts,level:"ERROR",source:"plugin",event:$event,story_id:$sid}' \
      >> "$PLUGIN_ERROR_LOG"
  elif [ -s "$_pe_tmp" ]; then
    # stderr emitted even on success (warnings, deprecation notices, etc.)
    cat "$_pe_tmp" >> "$PLUGIN_ERROR_LOG"
  fi
  rm -f "$_pe_tmp"
}

cleanup_on_exit() {
  local exit_code=$?
  # Teardown plugins (worktree cleanup, etc.) before session_end
  mkdir -p "$(dirname "$PLUGIN_ERROR_LOG")"
  local _pe_tmp
  _pe_tmp=$(mktemp)
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" sandbox_teardown "" \
    --input "{\"project_dir\":\"${PROJECT_DIR:-}\",\"runtime_dir\":\"${RALPH_TEMPLATES_DIR:-}\"}" >/dev/null 2>"$_pe_tmp" || true
  if [ -s "$_pe_tmp" ]; then
    cat "$_pe_tmp" >> "$PLUGIN_ERROR_LOG"
  fi
  rm -f "$_pe_tmp"
  # Fire session_end so plugins can flush before state is finalized
  _plugins_event session_end "" "" 0
  # Batch crystallize error patterns before session ends
  if [ -d "$RALPH_RUNTIME_DIR" ]; then
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" crystallize_batch /dev/null \
      --input "{\"state_dir\":\"$RALPH_RUNTIME_DIR\",\"wiki_dir\":\"${PROJECT_DIR:+$PROJECT_DIR/wiki}\"}" \
      > /dev/null 2>&1 || true
  fi
  _cleanup_children
  if [ -f "$STATE_FILE" ]; then
    # Skip status update if restart signal exists (handle_restart_session already
    # set status to "ready" for the new session to pick up)
    if [ -f "$RALPH_RUNTIME_DIR/state/.restart" ]; then
      echo "  [restart] Session restart signal active — preserving ready state"
    else
      # Update if in an active non-terminal state — don't overwrite explicit terminal states
      CURRENT_STATUS=$(jq -r '.session.status // "running"' "$STATE_FILE" 2>/dev/null || echo "running")
      case "$CURRENT_STATUS" in
        running|recovering|paused_by_user|ready) ;;  # active → update
        *) CURRENT_STATUS="" ;;                        # terminal → skip
      esac
      if [ -n "$CURRENT_STATUS" ]; then
        local status_label="crashed"
        if [ "$exit_code" -eq 0 ]; then
          status_label="complete"
        elif [ "$exit_code" -eq 124 ]; then
          status_label="timed_out"
        elif [ "$exit_code" -eq 1 ]; then
          status_label="stopped"
        fi
        _safe_state_op "mark_session_status($status_label)" state_mark_session_status "$STATE_FILE" "$status_label" || true
      fi
    fi
  fi
  rm -f "$HEARTBEAT_PERSISTENT" "$RALPH_PID_FILE"
}
trap cleanup_on_exit EXIT SIGTERM SIGINT SIGHUP

# Stale PID file cleanup — handle crashed previous instance.
# If file holds a live PID, refuse to start. If dead, clear and continue.
if [ -f "$RALPH_PID_FILE" ]; then
  OLD_PID=$(cat "$RALPH_PID_FILE" 2>/dev/null | tr -d ' \t\n')
  if [ -n "$OLD_PID" ] && [ "$OLD_PID" -eq "$OLD_PID" ] 2>/dev/null; then
    if kill -0 "$OLD_PID" 2>/dev/null; then
      echo "[state] ABORT: another ralph instance already running (PID $OLD_PID)" >&2
      _log_event "ERROR" "ralph" "duplicate_instance" "{\"existing_pid\":$OLD_PID}"
      exit 1
    else
      echo "[state] Clearing stale PID file (PID $OLD_PID is dead)"
      _log_event "INFO" "ralph" "stale_pid_cleared" "{\"stale_pid\":$OLD_PID}"
      rm -f "$RALPH_PID_FILE"
    fi
  else
    # File present but unreadable / non-numeric — treat as stale
    echo "[state] Clearing unreadable PID file"
    _log_event "WARN" "ralph" "stale_pid_cleared" "{\"reason\":\"unreadable\"}"
    rm -f "$RALPH_PID_FILE"
  fi
fi

# Write PID file so overseer can detect orphans
echo $$ > "$RALPH_PID_FILE"

# Check if this is a fresh start or a recovery
if [ -f "$STATE_FILE" ]; then
  EXISTING_STATUS=$(jq -r '.session.status // "unknown"' "$STATE_FILE" 2>/dev/null || echo "unknown")
  if [ "$EXISTING_STATUS" = "running" ] || [ "$EXISTING_STATUS" = "recovering" ]; then
    echo "[state] Resuming existing session (status: $EXISTING_STATUS)"
    _log_event "INFO" "ralph" "session_resume" "{\"status\":\"$EXISTING_STATUS\",\"project\":\"$PROJECT_NAME\"}"
  else
    # Preserve phase context from previous phase before re-init
    PHASE_CONTEXT=$(jq '.phase // null' "$STATE_FILE" 2>/dev/null || echo "null")
    echo "[state] Previous session ended (status: $EXISTING_STATUS) — starting fresh"
    _log_event "INFO" "ralph" "session_init" "{\"status\":\"$EXISTING_STATUS\",\"project\":\"$PROJECT_NAME\",\"tool\":\"$TOOL\",\"max_iterations\":$MAX_ITERATIONS}"
    state_init "$STATE_FILE" "$PROJECT_NAME" "$PROJECT_DIR" "ralph-${PROJECT_NAME}" "$TOOL" "$MAX_ITERATIONS"
    # Restore phase context if it existed (multi-phase mode)
    if [ "$PHASE_CONTEXT" != "null" ] && [ -n "$PHASE_CONTEXT" ]; then
      _pc_num=$(echo "$PHASE_CONTEXT" | jq -r '.current // 0')
      _pc_total=$(echo "$PHASE_CONTEXT" | jq -r '.total // 0')
      _pc_title=$(echo "$PHASE_CONTEXT" | jq -r '.title // ""')
      _safe_state_op "set_phase" state_set_phase "$STATE_FILE" "$_pc_num" "$_pc_total" "$_pc_title" || true
      echo "[state] Phase context restored: $_pc_title"
    fi
  fi
else
  echo "[state] Initializing new session"
  _log_event "INFO" "ralph" "session_init" "{\"project\":\"$PROJECT_NAME\",\"tool\":\"$TOOL\",\"max_iterations\":$MAX_ITERATIONS}"
  state_init "$STATE_FILE" "$PROJECT_NAME" "$PROJECT_DIR" "ralph-${PROJECT_NAME}" "$TOOL" "$MAX_ITERATIONS"
fi

# Check for recovery timeout override
RECOVERY_FILE="$RALPH_RUNTIME_DIR/diagnostics/recovery-config.json"
if [ -f "$STATE_FILE" ] && [ -f "$RECOVERY_FILE" ]; then
  CURRENT_STORY_ID=$(jq -r '.currentStory.id // ""' "$STATE_FILE" 2>/dev/null || echo "")
  OVERRIDE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.storyTimeoutOverrides[$sid] // "0"' "$RECOVERY_FILE" 2>/dev/null || echo "0")
  if [ "$OVERRIDE" != "0" ] && [ -n "$OVERRIDE" ]; then
    CURRENT_TIMEOUT=$OVERRIDE
    echo "[state] Recovery timeout override: ${CURRENT_TIMEOUT}s for $CURRENT_STORY_ID"
  fi
fi

# --- Post-recovery progress verification (via Python IPC) ---
if [ -f "$STATE_FILE" ]; then
  POST_RECOVERY=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_check_post_recovery "$STATE_FILE" \
    --input "{\"prd_file\":\"$PRD_FILE\",\"max_failures\":${RALPH_POST_RECOVERY_MAX:-6}}" 2>/dev/null || echo '{"should_skip":false}')
  if echo "$POST_RECOVERY" | jq -e '.should_skip' > /dev/null 2>&1; then
    RECOVERY_STORY=$(echo "$POST_RECOVERY" | jq -r '.story_id // ""')
    RECOVERY_FAILURES=$(echo "$POST_RECOVERY" | jq -r '.failure_count // 0')
    echo "[post-recovery] Story $RECOVERY_STORY has $RECOVERY_FAILURES failures — forcing skip"
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" signal_skip_story "$STATE_FILE" \
      --input "{\"story_id\":\"$RECOVERY_STORY\",\"reason\":\"Post-recovery: too many failures\",\"prd_path\":\"$PRD_FILE\"}" \
      > /dev/null 2>&1 || echo "  [warn] post-recovery skip failed for $RECOVERY_STORY"
    echo "[post-recovery] Story $RECOVERY_STORY marked as skipped in prd.json"
  fi
  # Reset state to running so we don't re-enter recovery checks next restart
  PREV_STATUS=$(jq -r '.session.status // ""' "$STATE_FILE" 2>/dev/null || echo "")
  if [ "$PREV_STATUS" = "recovering" ]; then
    _safe_state_op "mark_session_status(running)" state_mark_session_status "$STATE_FILE" "running" || true
  fi
fi

# --- Heartbeat monitoring ---
# Write heartbeat every iteration; if file is older than 10min, previous run crashed
if [ -f "$HEARTBEAT_PERSISTENT" ]; then
  HEARTBEAT_AGE=$(( $(date +%s) - $(stat -f %m "$HEARTBEAT_PERSISTENT" 2>/dev/null || stat -c %Y "$HEARTBEAT_PERSISTENT" 2>/dev/null || echo "0") ))
  if [ "$HEARTBEAT_AGE" -gt 600 ]; then
    echo "WARNING: Heartbeat is ${HEARTBEAT_AGE}s old — previous run may have crashed"
    echo "  Last iteration state may be incomplete. Check progress.txt for details."
  fi
fi

# Archive previous run if branch changed (via Python IPC)
if [ -f "$PRD_FILE" ] && [ -f "$LAST_BRANCH_FILE" ]; then
  ARCHIVE_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_archive_branch_change /dev/null \
    --input "{\"prd_file\":\"$PRD_FILE\",\"last_branch_file\":\"$LAST_BRANCH_FILE\",\"archive_dir\":\"$ARCHIVE_DIR\"}" 2>/dev/null || echo '{"archived":false}')
  if echo "$ARCHIVE_RESULT" | jq -e '.archived' > /dev/null 2>&1; then
    OLD_BRANCH=$(echo "$ARCHIVE_RESULT" | jq -r '.old_branch // ""')
    NEW_BRANCH=$(echo "$ARCHIVE_RESULT" | jq -r '.new_branch // ""')
    ARCHIVE_FOLDER=$(echo "$ARCHIVE_RESULT" | jq -r '.archive_folder // ""')
    echo "Archiving previous run: $OLD_BRANCH"
    _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$ARCHIVE_FOLDER\",\"reason\":\"branch_change\",\"from_branch\":\"$OLD_BRANCH\",\"to_branch\":\"$NEW_BRANCH\"}"
    echo "   Archived to: $ARCHIVE_FOLDER"
    # Archive progress file alongside PRD, then create fresh file (append-only safe)
    if [ -f "$PROGRESS_FILE" ]; then
      mv "$PROGRESS_FILE" "$ARCHIVE_FOLDER/progress.txt" 2>/dev/null || true
    fi
    echo "# Ralph Progress Log" > "$PROGRESS_FILE"
    echo "Started: $(date)" >> "$PROGRESS_FILE"
    echo "---" >> "$PROGRESS_FILE"
  fi
fi

# Track current branch
if [ -f "$PRD_FILE" ]; then
  CURRENT_BRANCH=$(jq -r '.branchName // empty' "$PRD_FILE" 2>/dev/null || echo "")
  if [ -n "$CURRENT_BRANCH" ]; then
    echo "$CURRENT_BRANCH" > "$LAST_BRANCH_FILE"
  fi
fi

# Initialize progress file if it doesn't exist
if [ ! -f "$PROGRESS_FILE" ]; then
  echo "# Ralph Progress Log" > "$PROGRESS_FILE"
  echo "Started: $(date)" >> "$PROGRESS_FILE"
  echo "---" >> "$PROGRESS_FILE"
fi

# --- Auto-start dashboard ---
_dashboard_auto_start() {
  local project="$1"
  local port="${RALPH_DASHBOARD_PORT:-8080}"
  local host="${RALPH_DASHBOARD_HOST:-127.0.0.1}"
  local url="http://${host}:${port}"
  local pid_file="${RALPH_RUNTIME_DIR}/state/.dashboard.pid"
  local log_file="${RALPH_RUNTIME_DIR}/logs/dashboard.log"

  mkdir -p "$(dirname "$log_file")" "$(dirname "$pid_file")" 2>/dev/null || true

  # Kill only our own dashboard (via PID file), never user instances
  if [ -f "$pid_file" ]; then
    local old_pid
    old_pid=$(cat "$pid_file" 2>/dev/null || echo "")
    if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
      kill "$old_pid" 2>/dev/null || true
      local _t=0
      while kill -0 "$old_pid" 2>/dev/null && [ $_t -lt 6 ]; do
        sleep 0.5
        _t=$((_t + 1))
      done
      kill -9 "$old_pid" 2>/dev/null || true
    fi
    rm -f "$pid_file"
  fi

  # Health check via actual endpoint (avoids false positives from other services on :8080)
  local health_url="${url}/api/projects"
  if curl -sf "$health_url" > /dev/null 2>&1; then
    echo "  [dashboard] Already running at $url"
    if command -v open > /dev/null 2>&1; then
      open "$url" > /dev/null 2>&1 || true
    fi
    return
  fi

  # Dashboard dependencies available?
  if ! python3 -c "import fastapi, uvicorn" > /dev/null 2>&1; then
    if [ "${RALPH_VERBOSE:-}" = "1" ] || [ "${DEBUG:-}" = "1" ]; then
      echo "  [dashboard] fastapi/uvicorn not found — skipping auto-start"
      echo "    Install with: pip install harness[dashboard]"
    fi
    return
  fi

  # Start dashboard in background with logs preserved
  nohup python3 -m harness dashboard "$project" --host "$host" --port "$port" --no-open \
    --workspace "$WORKSPACE_ROOT" \
    >> "$log_file" 2>&1 &
  local pid=$!
  disown $pid 2>/dev/null || true
  echo "$pid" > "$pid_file"

  # Wait for dashboard to be ready (up to 10 seconds)
  local ready=false
  for _ in $(seq 1 20); do
    sleep 0.5
    if curl -sf "$health_url" > /dev/null 2>&1; then
      ready=true
      break
    fi
  done

  if [ "$ready" = "true" ]; then
    echo "  [dashboard] Started at $url"
    if command -v open > /dev/null 2>&1; then
      open "$url" > /dev/null 2>&1 || true
    fi
  else
    echo "  [dashboard] Failed to start (PID $pid). See: $log_file"
  fi
}

if [ -n "${PROJECT_NAME:-}" ] && [ "$NO_OVERSEER" != "true" ]; then
  _dashboard_auto_start "$PROJECT_NAME"
fi
echo ""

echo "Starting Ralph - Tool: $TOOL - Max iterations: $MAX_ITERATIONS"
echo "Date: $(date)"
echo "Working Directory: $(pwd)"
echo ""

# --- Pre-flight: verify there's actually work to do ---
# Read PRD pending count. A missing/invalid PRD must NOT silently equate to
# "0 pending" — that masked a bug where archive_on_branch_change moved the
# active prd.json mid-flight and Ralph then falsely declared the phase complete.
if [ ! -f "$PRD_FILE" ]; then
  echo "CRITICAL: $PRD_FILE missing — cannot compute pending work"
  _log_event "CRITICAL" "ralph" "prd_missing" "{\"prd_file\":\"$PRD_FILE\"}"
  rm -f "$HEARTBEAT_PERSISTENT"
  exit 2
fi
PENDING_CHECK=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null)
if [ -z "$PENDING_CHECK" ]; then
  echo "CRITICAL: failed to read userStories from $PRD_FILE — refusing to exit as 'done'"
  _log_event "CRITICAL" "ralph" "prd_unreadable" "{\"prd_file\":\"$PRD_FILE\"}"
  rm -f "$HEARTBEAT_PERSISTENT"
  exit 2
fi
if [ "$PENDING_CHECK" -eq 0 ]; then
  echo "All stories already complete — no work to do. Exiting."
  _log_event "INFO" "ralph" "session_complete" "{\"reason\":\"all_stories_done\"}"
  _safe_state_op "mark_session_status(complete)" state_mark_session_status "$STATE_FILE" "complete" || true

  # Generate wiki PRD source so /wiki-ingest can process it later
  _WIKI_ROOT="${PROJECT_DIR}"
  if [ -n "$_WIKI_ROOT" ] && [ -d "$_WIKI_ROOT/wiki" ] && [ -f "$PRD_FILE" ]; then
    python3 -m harness wiki prd-source "$PRD_FILE" \
      --project "$PROJECT_NAME" \
      --phase 1 \
      --workspace "$_WIKI_ROOT" \
      --mode single 2>/dev/null || true
  fi





  rm -f "$HEARTBEAT_PERSISTENT"
  exit 0
fi

# --- Story-level iteration budget ---
# Instead of sharing MAX_ITERATIONS across all stories, allocate a per-story budget.
# This prevents early stories from starving later ones.
TOTAL_STORIES=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "1")
if [ "$TOTAL_STORIES" -eq 0 ]; then TOTAL_STORIES=1; fi
# Budget multiplier allows env-var tuning; default 2x gives stories more room.
RALPH_BUDGET_MULTIPLIER="${RALPH_BUDGET_MULTIPLIER:-2}"
STORY_ITER_BUDGET=$(( (MAX_ITERATIONS * RALPH_BUDGET_MULTIPLIER) / TOTAL_STORIES ))
# Ensure minimum budget per story — raised from 3 to 5
RALPH_MIN_STORY_BUDGET="${RALPH_MIN_STORY_BUDGET:-5}"
[ "$STORY_ITER_BUDGET" -lt "$RALPH_MIN_STORY_BUDGET" ] && STORY_ITER_BUDGET=$RALPH_MIN_STORY_BUDGET
MAX_STORY_ATTEMPTS="${RALPH_MAX_STORY_ATTEMPTS:-5}"
echo "  Story budget: $STORY_ITER_BUDGET iterations per story ($TOTAL_STORIES pending stories, $MAX_ITERATIONS total)"
_log_event "INFO" "ralph" "story_budget" "{\"total_stories\":$TOTAL_STORIES,\"budget_per_story\":$STORY_ITER_BUDGET,\"max_iterations\":$MAX_ITERATIONS}"

# --- Opt C: Entropy-adjusted story budget ---
if [ "${RALPH_ENTROPY_CONDUCTION:-true}" = "true" ]; then
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" entropy_init "$RALPH_RUNTIME_DIR" > /dev/null 2>&1 || true
  _ENTROPY_BUDGET=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" entropy_adjusted_budget "$RALPH_RUNTIME_DIR" \
    --input "{\"max_iterations\":$STORY_ITER_BUDGET,\"pending_stories\":$TOTAL_STORIES}" 2>/dev/null || echo "{\"adjusted_budget\":$STORY_ITER_BUDGET}")
  _ADJUSTED_BUDGET=$(echo "$_ENTROPY_BUDGET" | jq -r '.adjusted_budget // empty')
  if [ -n "$_ADJUSTED_BUDGET" ] && [ "$_ADJUSTED_BUDGET" -lt "$STORY_ITER_BUDGET" ] 2>/dev/null; then
    echo "  [entropy] Story budget adjusted: $STORY_ITER_BUDGET -> $_ADJUSTED_BUDGET (project health degraded)"
    STORY_ITER_BUDGET=$_ADJUSTED_BUDGET
  fi
fi

# --- Opt D: Decay crystallized constraints ---
if [ "${RALPH_CONSTRAINT_DECAY:-true}" = "true" ]; then
  _DECAY_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" constraint_decay "$RALPH_TEMPLATES_DIR" 2>/dev/null || echo '{"decayed":0,"stale":0}')
  _DECAYED=$(echo "$_DECAY_RESULT" | jq -r '.decayed // 0')
  _STALE=$(echo "$_DECAY_RESULT" | jq -r '.stale // 0')
  if [ "$_DECAYED" -gt 0 ] || [ "$_STALE" -gt 0 ]; then
    echo "[decay] Constraint decay: $_DECAYED decayed, $_STALE stale"
  fi
fi

# Timeout compatibility (macOS lacks GNU timeout)
CUSTOM_TIMEOUT="/tmp/my-timeout.sh"
if command -v gtimeout &>/dev/null; then
  TIMEOUT_CMD="gtimeout"
elif command -v timeout &>/dev/null; then
  TIMEOUT_CMD="timeout"
elif [ -x "$CUSTOM_TIMEOUT" ]; then
  TIMEOUT_CMD="$CUSTOM_TIMEOUT"
  echo "Using custom timeout wrapper"
else
  echo "WARNING: 'timeout' not found. Install coreutils (brew install coreutils) for timeout support."
  TIMEOUT_CMD=""
fi

# Timeout configuration (seconds) — env-var tunable
DEFAULT_TIMEOUT="${RALPH_DEFAULT_TIMEOUT:-1200}"     # 20 minutes for normal stories
LONG_TIMEOUT="${RALPH_LONG_TIMEOUT:-1800}"           # 30 minutes for US-FINAL
CURRENT_TIMEOUT=$DEFAULT_TIMEOUT

# Counter state passed as JSON through iterations (Python IPC reads/writes this)
COUNTERS_JSON='{"consecutive_timeouts":0,"consecutive_idle":0,"consecutive_no_changes":0,"consecutive_identical_error":0,"pause_cycles":0}'
MAX_CONSECUTIVE_TIMEOUTS="${RALPH_MAX_CONSECUTIVE_TIMEOUTS:-5}"
MAX_CONSECUTIVE_IDLE="${RALPH_MAX_CONSECUTIVE_IDLE:-4}"
MAX_CONSECUTIVE_NO_CHANGES="${RALPH_MAX_CONSECUTIVE_NO_CHANGES:-7}"
MAX_CONSECUTIVE_IDENTICAL_ERROR="${RALPH_MAX_CONSECUTIVE_IDENTICAL_ERROR:-4}"
MAX_PAUSE_CYCLES=10
LAST_COMMIT_HASH="$RALPH_RUNTIME_DIR/diagnostics/.last-commit-hash"
LAST_ERROR_HASH_FILE="$RALPH_RUNTIME_DIR/diagnostics/.last-error-hash"

# --- Plugin pipeline init: discover extensions/, fire session_start ---
_PLUGINS_CTX_JSON=$(jq -nc \
  --arg pd "$PROJECT_DIR" \
  --arg rd "$RALPH_TEMPLATES_DIR" \
  '{project_dir:$pd, runtime_dir:$rd, story_id:"", iteration:0}' 2>/dev/null || echo '{}')
_PLUGINS_INIT_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" plugins_init "" \
  --input "$_PLUGINS_CTX_JSON" 2>/dev/null || echo '{"wrapper":[],"loaded":[],"sandbox":"noop"}')
RALPH_WRAPPER_CMD=$(echo "$_PLUGINS_INIT_RESULT" | jq -r '(.wrapper // []) | join(" ")' 2>/dev/null || echo "")
RALPH_PLUGIN_SANDBOX=$(echo "$_PLUGINS_INIT_RESULT" | jq -r '.sandbox // "noop"' 2>/dev/null || echo "noop")
_PLUGINS_LOADED_COUNT=$(echo "$_PLUGINS_INIT_RESULT" | jq -r '(.loaded // []) | length' 2>/dev/null || echo "0")
export RALPH_WRAPPER_CMD RALPH_PLUGIN_SANDBOX
if [ "$_PLUGINS_LOADED_COUNT" -gt 0 ] || [ "$RALPH_PLUGIN_SANDBOX" != "noop" ] || [ -n "$RALPH_WRAPPER_CMD" ]; then
  echo "[plugins] loaded=$_PLUGINS_LOADED_COUNT sandbox=$RALPH_PLUGIN_SANDBOX wrapper=[$RALPH_WRAPPER_CMD]"
fi
unset _PLUGINS_INIT_RESULT _PLUGINS_LOADED_COUNT

# --- Plugin lifecycle: call setup() on sandbox + directory providers ---
_SETUP_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" sandbox_setup "" \
  --input "$_PLUGINS_CTX_JSON" 2>/dev/null || echo '{"ok":false}')
_SETUP_OK=$(echo "$_SETUP_RESULT" | jq -r '.ok // false')
if [ "$_SETUP_OK" != "true" ]; then
  _SETUP_ERRORS=$(echo "$_SETUP_RESULT" | jq -r '.errors // [] | join(", ")')
  echo "[plugins] WARNING: setup had errors: $_SETUP_ERRORS"
fi
RALPH_WORKDIR=$(echo "$_SETUP_RESULT" | jq -r '.workdir // ""')
if [ -n "$RALPH_WORKDIR" ]; then
  export RALPH_WORKDIR
  echo "[plugins] workdir=$RALPH_WORKDIR"
fi
unset _PLUGINS_CTX_JSON _SETUP_RESULT _SETUP_OK

for i in $(seq 1 $MAX_ITERATIONS); do
  # --- Pause/resume check (via Python IPC) ---
  _PAUSE_MEM_MB=$(_get_free_memory_mb)
  _PAUSE_CYCLES=$(echo "$COUNTERS_JSON" | jq -r '.pause_cycles // 0')
  PAUSE_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_check_pause "$RALPH_RUNTIME_DIR" \
    --input "{\"free_mb\":$_PAUSE_MEM_MB,\"pause_cycles\":$_PAUSE_CYCLES,\"max_pause_cycles\":$MAX_PAUSE_CYCLES,\"resume_threshold_mb\":300}" 2>/dev/null || echo '{"should_pause":false,"should_halt":false}')
  _SHOULD_PAUSE=$(echo "$PAUSE_RESULT" | jq -r '.should_pause // false')
  _SHOULD_HALT=$(echo "$PAUSE_RESULT" | jq -r '.should_halt // false')
  _NEW_PAUSE_CYCLES=$(echo "$PAUSE_RESULT" | jq -r '.pause_cycles // 0')
  COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq --argjson pc "$_NEW_PAUSE_CYCLES" '.pause_cycles = $pc')

  if [ "$_SHOULD_HALT" = "true" ]; then
    echo ""
    echo "CRITICAL: $_NEW_PAUSE_CYCLES consecutive pauses ($((_NEW_PAUSE_CYCLES * 30))s of memory pressure) — halting"
    echo "  Recommendations:"
    echo "    1. Close other Claude/Amp processes:  pgrep -f claude  ;  pgrep -f amp"
    echo "    2. Free memory or close memory-heavy apps"
    echo "    3. Reduce MAX_ITERATIONS or split the PRD into smaller phases"
    _log_event "CRITICAL" "ralph" "memory_starvation" "{\"pause_cycles\":$_NEW_PAUSE_CYCLES,\"max\":$MAX_PAUSE_CYCLES,\"iteration\":$i,\"free_mb\":$_PAUSE_MEM_MB}"
    state_mark_session_status "$STATE_FILE" "stopped_memory_starvation"
    rm -f "$HEARTBEAT_PERSISTENT"
    exit 1
  fi

  if [ "$_SHOULD_PAUSE" = "true" ]; then
    PAUSE_REASON=$(echo "$PAUSE_RESULT" | jq -r '.reason // "unknown"')
    # Create .pause marker if not already present
    [ ! -f "$RALPH_RUNTIME_DIR/state/.pause" ] && echo "$PAUSE_REASON" > "$RALPH_RUNTIME_DIR/state/.pause"
    echo ""
    echo "PAUSED ($_NEW_PAUSE_CYCLES/$MAX_PAUSE_CYCLES): $PAUSE_REASON (currently ${_PAUSE_MEM_MB}MB free)"
    echo "  Close other applications, or remove $RALPH_RUNTIME_DIR/state/.pause manually to resume"
    _log_event "WARN" "ralph" "iteration_paused" "{\"reason\":\"$PAUSE_REASON\",\"iteration\":$i,\"pause_cycles\":$_NEW_PAUSE_CYCLES,\"free_mb\":$_PAUSE_MEM_MB}"
    sleep 30
    continue
  fi

  # If .pause was present but Python says no pause needed, clear it (memory recovered)
  if [ -f "$RALPH_RUNTIME_DIR/state/.pause" ]; then
    PAUSE_REASON=$(cat "$RALPH_RUNTIME_DIR/state/.pause" 2>/dev/null || echo "unknown")
    echo ""
    echo "RESUMED: memory recovered to ${_PAUSE_MEM_MB}MB free (was: $PAUSE_REASON) — clearing .pause"
    _log_event "INFO" "ralph" "iteration_resumed" "{\"free_mb\":$_PAUSE_MEM_MB,\"prior_reason\":\"$PAUSE_REASON\",\"pause_cycles\":$_PAUSE_CYCLES}"
    rm -f "$RALPH_RUNTIME_DIR/state/.pause"
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.pause_cycles = 0')
  fi

  # --- Self-healing: pre-iteration health check ---
  if [ -d "$RALPH_RUNTIME_DIR" ]; then
    SELF_HEAL_RESULT=$(state_self_heal "$RALPH_RUNTIME_DIR" 2>/dev/null || echo '{"healed":0,"findings":[]}')
    SELF_HEAL_COUNT=$(echo "$SELF_HEAL_RESULT" | jq -r '.healed // 0')
    if [ "$SELF_HEAL_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [self-heal] Repaired $SELF_HEAL_COUNT issue(s) before iteration $i"
      echo "$SELF_HEAL_RESULT" | jq -r '.findings[] | select(.repaired == true) | "    ✓ \(.action)"'
      _log_event "INFO" "ralph" "self_heal" "{\"iteration\":$i,\"healed\":$SELF_HEAL_COUNT,\"findings\":$SELF_HEAL_RESULT}"
    fi
  fi

  # --- Lifecycle command check (user-initiated control signals) ---
  LIFECYCLE=$(_ralph_read_signal "$RALPH_RUNTIME_DIR/state/.lifecycle" 2>/dev/null || echo "")
  if [ -n "$LIFECYCLE" ]; then
    LIFECYCLE_TYPE="${LIFECYCLE%%|*}"
    LIFECYCLE_ARGS="${LIFECYCLE#*|}"
    case "$LIFECYCLE_TYPE" in
      PAUSE_USER)    handle_lifecycle_pause_user "$LIFECYCLE_ARGS" ;;
      RESUME)        handle_lifecycle_resume ;;
      STOP_GRACEFUL) handle_lifecycle_stop_graceful "$LIFECYCLE_ARGS" ;;
      RETRY_STORY)   handle_lifecycle_retry_story "$LIFECYCLE_ARGS" ;;
      ROLLBACK_STORY) handle_lifecycle_rollback "$LIFECYCLE_ARGS" ;;
      RESET)         handle_lifecycle_reset "$LIFECYCLE_ARGS" ;;
    esac
  fi

  # Detect concurrent ralph-spawned claude processes — hard gate to prevent OOM.
  # Tight fingerprint (both flags) avoids matching interactive Claude Code sessions.
  # Fail-open: detector errors -> empty output -> 0 count -> gate falls through.
  CONCURRENCY_JSON=$(_check_concurrency)
  CONCURRENT_CLAUDE=$(echo "$CONCURRENCY_JSON" | jq -r '.count // 0' 2>/dev/null || echo 0)
  CONCURRENCY_THRESHOLD=$(echo "$CONCURRENCY_JSON" | jq -r '.threshold // 4' 2>/dev/null || echo 4)
  if [ "$CONCURRENT_CLAUDE" -ge "$CONCURRENCY_THRESHOLD" ] 2>/dev/null; then
    echo ""
    echo "ABORT: $CONCURRENT_CLAUDE ralph-claude processes detected (threshold: $CONCURRENCY_THRESHOLD)."
    echo "  High concurrency causes API errors and OOM kills."
    echo "  Close other ralph runners, or this iteration will retry after a delay."
    _log_event "WARN" "ralph" "high_concurrency_abort" "{\"claude_processes\":$CONCURRENT_CLAUDE,\"threshold\":$CONCURRENCY_THRESHOLD}"
    sleep 60
    # Re-check — if still too many, skip this iteration and retry next loop
    CONCURRENCY_JSON=$(_check_concurrency)
    CONCURRENT_CLAUDE=$(echo "$CONCURRENCY_JSON" | jq -r '.count // 0' 2>/dev/null || echo 0)
    if [ "$CONCURRENT_CLAUDE" -ge "$CONCURRENCY_THRESHOLD" ] 2>/dev/null; then
      echo "  Still $CONCURRENT_CLAUDE processes active — skipping iteration"
      _log_event "WARN" "ralph" "high_concurrency_skip" "{\"claude_processes\":$CONCURRENT_CLAUDE,\"threshold\":$CONCURRENCY_THRESHOLD}"
      continue
    fi
    echo "  Process count reduced to $CONCURRENT_CLAUDE — resuming"
  fi

  ITERATION_START=$(date +%s)
  CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")

  # Start iteration span (outer span for this iteration)
  _trace_span_start "$SESSION_ID" "iter-${i}" "" "iteration" "{\"iteration\":${i},\"story_id\":\"${CURRENT_STORY_ID}\",\"story_title\":\"${CURRENT_STORY_TITLE}\"}"

  # Remember which story this iteration started with (for post-iteration commit)
  ITERATION_STORY_ID="$CURRENT_STORY_ID"
  ITERATION_STORY_TITLE="$CURRENT_STORY_TITLE"

  # Increment per-story attempt counter (used by handle_story_budget)
  if [ -n "$CURRENT_STORY_ID" ]; then
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" increment_story_attempt "$STATE_FILE" \
      --input "{\"story_id\":\"$CURRENT_STORY_ID\"}" 2>/dev/null || true
  fi

  # --- Pre-story snapshot: capture clean state for retry/rollback ---
  if [ -n "$CURRENT_STORY_ID" ] && [ "$CURRENT_STORY_ID" != "${LAST_SNAPSHOTTED_STORY:-}" ]; then
    state_snapshot_pre_story "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$CURRENT_STORY_ID" 2>/dev/null || true
    LAST_SNAPSHOTTED_STORY="$CURRENT_STORY_ID"
  fi

  # Capture currently completed stories before iteration (for detecting newly completed ones)
  BEFORE_STORY_COMPLETED_JSON=$(jq -c '[.userStories[] | select(.passes == true) | .id]' "$PRD_FILE" 2>/dev/null || echo '[]')

  # Record HEAD hash before iteration so we can detect Claude's own commits
  ITERATION_START_HASH=""
  if [ -d "$PROJECT_DIR/.git" ]; then
    ITERATION_START_HASH=$(cd "$PROJECT_DIR" && git rev-parse HEAD 2>/dev/null || echo "")
  fi

  # --- Per-story timeout (via Python IPC) ---
  TIMEOUT_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_resolve_timeout "$PRD_FILE" \
    --input "{\"story_id\":\"$CURRENT_STORY_ID\",\"story_title\":\"$CURRENT_STORY_TITLE\",\"default_timeout\":$DEFAULT_TIMEOUT,\"long_timeout\":$LONG_TIMEOUT,\"runtime_dir\":\"$RALPH_RUNTIME_DIR\",\"counters\":$COUNTERS_JSON}" 2>/dev/null || echo "{\"timeout_seconds\":$DEFAULT_TIMEOUT,\"reason\":\"default\"}")
  CURRENT_TIMEOUT=$(echo "$TIMEOUT_RESULT" | jq -r '.timeout_seconds // 900')
  TIMEOUT_REASON=$(echo "$TIMEOUT_RESULT" | jq -r '.reason // "default"')
  if [ "$TIMEOUT_REASON" != "default" ]; then
    echo "[ralph] Timeout resolved: ${CURRENT_TIMEOUT}s (reason: $TIMEOUT_REASON)"
    _log_event "INFO" "ralph" "timeout_resolved" "{\"story_id\":\"$CURRENT_STORY_ID\",\"reason\":\"$TIMEOUT_REASON\",\"timeout\":$CURRENT_TIMEOUT}"
  fi

  # --- Workflow guard: verify we are on the correct story ---
  if [ -n "$CURRENT_STORY_ID" ]; then
    ORDER_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" workflow_validate_story_order "$PRD_FILE" \
      --input "{\"current_story_id\":\"$CURRENT_STORY_ID\"}" 2>/dev/null || echo '{"ok":true}')
    ORDER_OK=$(echo "$ORDER_CHECK" | jq -r '.ok // true')
    if [ "$ORDER_OK" != "true" ]; then
      ORDER_VIOLATION=$(echo "$ORDER_CHECK" | jq -r '.violation // "Unknown order violation"')
      echo ""
      echo "CRITICAL: Story order violation detected"
      echo "  → $ORDER_VIOLATION"
      _log_event "CRITICAL" "ralph" "story_order_violation" \
        "{\"iteration\":$i,\"violation\":\"$ORDER_VIOLATION\"}"
      state_mark_session_status "$STATE_FILE" "needs_review"
      exit 1
    fi
  fi

  # --- Opt E: Proactive story risk assessment ---
  if [ "${RALPH_PROACTIVE_PREDICTION:-true}" = "true" ] && [ -n "$CURRENT_STORY_ID" ]; then
    _RISK_HISTORY=$(cat "$RALPH_RUNTIME_DIR/diagnostics/context-history.jsonl" 2>/dev/null | tail -50 | jq -s '.' 2>/dev/null || echo '[]')
    _STORY_RISK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_predict_story_risk "$STATE_FILE" \
      --input "{\"context_history\":$_RISK_HISTORY,\"story_id\":\"$CURRENT_STORY_ID\"}" 2>/dev/null || echo '{"risk_level":"low","factors":[]}')
    _RISK_LEVEL=$(echo "$_STORY_RISK" | jq -r '.risk_level // "low"')
    if [ "$_RISK_LEVEL" = "high" ]; then
      _RISK_FACTORS=$(echo "$_STORY_RISK" | jq -r '.factors | join(", ")')
      echo "  [risk] HIGH risk story $CURRENT_STORY_ID: $_RISK_FACTORS"
      _log_event "WARN" "ralph" "high_risk_story" "{\"story_id\":\"$CURRENT_STORY_ID\",\"factors\":\"$_RISK_FACTORS\"}"
      CURRENT_TIMEOUT=$((CURRENT_TIMEOUT + CURRENT_TIMEOUT / 3))
      echo "  [risk] Timeout extended to ${CURRENT_TIMEOUT}s for high-risk story"
    fi
  fi

  # --- Viability gate: pre-execution feasibility check ---
  if [ -n "$CURRENT_STORY_ID" ]; then
    viability_gate
    gate_rc=$?
    if [ "$gate_rc" -eq 1 ]; then
      # abort — slept, continue loop
      continue
    elif [ "$gate_rc" -eq 2 ]; then
      # skip — story changed, continue loop
      continue
    fi
  fi

  # --- Story approval gate (optional, controlled by env var) ---
  if [ "${ENABLE_STORY_APPROVAL:-false}" = "true" ] && [ -n "$CURRENT_STORY_ID" ]; then
    request_story_approval "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE"
    if [ $? -ne 0 ]; then
      # Rejected — skip story
      python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" signal_skip_story "$STATE_FILE" \
        --input "{\"story_id\":\"$CURRENT_STORY_ID\",\"reason\":\"Human rejected story\",\"prd_path\":\"$PRD_FILE\"}" \
        > /dev/null 2>&1 || true
      COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0 | .consecutive_idle = 0 | .consecutive_no_changes = 0 | .consecutive_identical_error = 0')
      rm -f "$LAST_ERROR_HASH_FILE"
      continue
    fi
  fi

  # --- Pre-iteration: check for overseer skip signals (P1-4) ---
  # Reading the signal BEFORE running the tool ensures we don't waste a full
  # iteration on a story that the overseer has already flagged for skip.
  SIGNAL=$(_ralph_read_signal "$ACTION_SIGNAL" 2>/dev/null || echo "")
  if [ -n "$SIGNAL" ]; then
    SIGNAL_TYPE=$(echo "$SIGNAL" | cut -d'|' -f1)
    SIGNAL_STORY=$(echo "$SIGNAL" | cut -d'|' -f2)
    SIGNAL_DETAIL=$(echo "$SIGNAL" | cut -d'|' -f3-)

    case "$SIGNAL_TYPE" in
      SKIP_STORY)
        echo "  [overseer] Story $SIGNAL_STORY auto-skipped (pre-iteration): $SIGNAL_DETAIL"
        if [ -n "$SIGNAL_STORY" ]; then
          python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" signal_skip_story "$STATE_FILE" \
            --input "{\"story_id\":\"$SIGNAL_STORY\",\"reason\":\"$SIGNAL_DETAIL\",\"prd_path\":\"$PRD_FILE\"}" \
            > /dev/null 2>&1 || echo "  [warn] signal_skip_story failed for $SIGNAL_STORY"
          COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0 | .consecutive_idle = 0 | .consecutive_no_changes = 0 | .consecutive_identical_error = 0')
          rm -f "$LAST_ERROR_HASH_FILE"
          echo "  [overseer] Marked $SIGNAL_STORY as skipped in prd.json"
        fi
        _log_event "WARN" "ralph" "recovery_triggered" "{\"signal_type\":\"SKIP_STORY\",\"story_id\":\"$SIGNAL_STORY\",\"reason\":\"$SIGNAL_DETAIL\"}"
        # Update current story and skip this iteration — next loop picks up next story
        CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
        CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")
        if [ -z "$CURRENT_STORY_ID" ]; then
          echo "No more stories after skip — exiting"
          state_mark_session_status "$STATE_FILE" "complete"
          rm -f "$HEARTBEAT_FILE"
          exit 0
        fi
        echo "  → Next story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"
        continue
        ;;
      TIMEOUT_OVERRIDE)
        echo "  [overseer] Timeout override: $SIGNAL_STORY → ${SIGNAL_DETAIL}s"
        _log_event "INFO" "ralph" "recovery_triggered" "{\"signal_type\":\"TIMEOUT_OVERRIDE\",\"story_id\":\"$SIGNAL_STORY\",\"timeout\":${SIGNAL_DETAIL}}"
        ;;
      *)
        echo "  [overseer] Unknown signal: $SIGNAL"
        _log_event "WARN" "ralph" "recovery_triggered" "{\"signal_type\":\"UNKNOWN\",\"raw\":\"$SIGNAL\"}"
        ;;
    esac
  fi

  # --- Guard: if current story was skipped, advance immediately ---
  # This handles the case where a skip was processed in a previous iteration
  # but the story ID wasn't refreshed before the loop continued.
  if [ -n "$CURRENT_STORY_ID" ]; then
    _IS_SKIPPED=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .skipped // false' "$PRD_FILE" 2>/dev/null || echo "false")
    if [ "$_IS_SKIPPED" = "true" ]; then
      echo "  [skip-guard] Story $CURRENT_STORY_ID was skipped — advancing to next story"
      CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
      CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")
      if [ -z "$CURRENT_STORY_ID" ]; then
        echo "No more stories after skip — exiting"
        state_mark_session_status "$STATE_FILE" "complete"
        rm -f "$HEARTBEAT_FILE"
        exit 0
      fi
      echo "  → Next story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"
      continue
    fi
  fi

  echo ""
  echo "==============================================================="
  echo "  Ralph Iteration $i of $MAX_ITERATIONS ($TOOL)"
  echo "  Timeout: ${CURRENT_TIMEOUT}s | Started: $(date +%H:%M:%S)"
  echo "==============================================================="

  _log_event "INFO" "ralph" "iteration_start" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"story_title\":\"$CURRENT_STORY_TITLE\",\"timeout\":$CURRENT_TIMEOUT}"

  # Write heartbeat (single source: persistent state/.heartbeat)
  echo "$i|$(date +%s)" > "$HEARTBEAT_PERSISTENT"
  _log_event "DEBUG" "system" "heartbeat" "{\"iteration\":$i}"

  # --- Story-level iteration budget ---
  handle_story_budget "$i"

  # Fire before_iteration plugin hook
  _trace_span_start "$SESSION_ID" "iter-${i}-plugin-before" "iter-${i}" "plugin_before_iteration" "{\"story_id\":\"${CURRENT_STORY_ID}\"}"
  _plugins_event before_iteration "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$i"
  _trace_span_end "$SESSION_ID" "iter-${i}-plugin-before"

  # Refresh workdir from directory provider (worktree may change per story)
  if [ -n "${RALPH_WORKDIR:-}" ]; then
    _WD_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" plugins_workdir "" \
      --input "{\"project_dir\":\"$PROJECT_DIR\",\"runtime_dir\":\"$RALPH_TEMPLATES_DIR\",\"story_id\":\"$CURRENT_STORY_ID\",\"iteration\":$i}" 2>/dev/null || echo '{}')
    _NEW_WD=$(echo "$_WD_RESULT" | jq -r '.workdir // ""')
    if [ -n "$_NEW_WD" ]; then
      RALPH_WORKDIR="$_NEW_WD"
      export RALPH_WORKDIR
    fi
    unset _WD_RESULT _NEW_WD
  fi

  # Run the selected tool with the ralph prompt
  run_tool_iteration

  # --- Audit tool calls from model output ---
  # Partial Step 3-5: parse, validate, and log tool declarations
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" audit_tools "$RALPH_RUNTIME_DIR" \
    --input "{\"iteration\":$i,\"output\":$(printf '%s' "$OUTPUT" | jq -Rs .)}" \
    > /dev/null 2>&1 || true

  # --- Detect and apply agent handoff ---
  # Step 3: if the model requests a handoff, switch agent for next iteration
  CURRENT_AGENT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_current_agent "$STATE_FILE" 2>/dev/null || echo "coding")
  HANDOFF_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" detect_handoff "$STATE_FILE" \
    --input "{\"output\":$(printf '%s' "$OUTPUT" | jq -Rs .),\"current_agent\":\"$CURRENT_AGENT\"}" \
    2>/dev/null || echo '{"valid":false}')

  if echo "$HANDOFF_RESULT" | jq -e '.valid' > /dev/null 2>&1; then
    HANDOFF_TO=$(echo "$HANDOFF_RESULT" | jq -r '.handoff.to_agent')
    HANDOFF_REASON=$(echo "$HANDOFF_RESULT" | jq -r '.handoff.reason')
    echo "  [handoff] Agent switch requested: $HANDOFF_TO — $HANDOFF_REASON"
    _log_event "INFO" "ralph" "handoff" "{\"from\":\"$CURRENT_AGENT\",\"to\":\"$HANDOFF_TO\",\"reason\":\"$HANDOFF_REASON\"}"
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" apply_handoff "$STATE_FILE" \
      --input "{\"output\":$(printf '%s' "$OUTPUT" | jq -Rs .),\"current_agent\":\"$CURRENT_AGENT\"}" \
      > /dev/null 2>&1 || true
  fi

  # --- Active overseer checks per iteration (P1-4) ---
  # Run stuck_story, timeout_escalation, and memory_pressure detectors
  _trace_span_start "$SESSION_ID" "iter-${i}-overseer" "iter-${i}" "overseer_check" "{\"story_id\":\"${CURRENT_STORY_ID}\"}"
  OVERSEER_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_run_checks "$STATE_FILE" \
    --input "{\"prd_path\":\"$PRD_FILE\"}" 2>/dev/null || echo '{"alerts":[],"alert_count":0}')
  OVERSEER_ALERT_COUNT=$(echo "$OVERSEER_CHECK" | jq '.alert_count // 0')
  _trace_span_end "$SESSION_ID" "iter-${i}-overseer" "{\"alert_count\":${OVERSEER_ALERT_COUNT:-0}}"
  if [ "$OVERSEER_ALERT_COUNT" -gt 0 ] 2>/dev/null; then
    echo "$OVERSEER_CHECK" | jq -r '.alerts[] | "  [overseer] \(.type): \(.detail)"'
    # Persist alerts to .alerts log for post-mortem analysis
    echo "$OVERSEER_CHECK" | jq -r '.alerts[] | "\(.at // "")|\(.type)|\(.target)|\(.detail)"' \
      >> "$RALPH_RUNTIME_DIR/diagnostics/.alerts" 2>/dev/null || true
    # Also write to structured log
    echo "$OVERSEER_CHECK" | jq -c '.alerts[]' | while read -r alert; do
      alert_type=$(echo "$alert" | jq -r '.type')
      alert_target=$(echo "$alert" | jq -r '.target')
      alert_detail=$(echo "$alert" | jq -r '.detail')
      _log_event "WARN" "ralph" "overseer_alert" "{\"alert_type\":\"$alert_type\",\"target\":\"$alert_target\",\"detail\":\"$alert_detail\"}"
    done

    # --- Memory pressure: create pause marker for next iteration ---
    MEMORY_ALERT=$(echo "$OVERSEER_CHECK" | jq -r '.alerts[] | select(.type == "memory_pressure" or .type == "memory_danger") | .type' | head -1)
    if [ -n "$MEMORY_ALERT" ]; then
      echo "$MEMORY_ALERT — system memory critically low ($(echo "$OVERSEER_CHECK" | jq -r '.alerts[] | select(.type | startswith("memory_")) | .value')MB free)" > "$RALPH_RUNTIME_DIR/state/.pause"
      echo ""
      echo "  [overseer] $MEMORY_ALERT — next iteration will pause until memory is freed"
      _log_event "WARN" "ralph" "pause_marker_set" "{\"alert_type\":\"$MEMORY_ALERT\",\"story_id\":\"$CURRENT_STORY_ID\"}"
    fi
  fi

  ITERATION_END=$(date +%s)
  ITERATION_DURATION=$((ITERATION_END - ITERATION_START))
  echo ""
  echo "  Iteration $i completed in ${ITERATION_DURATION}s (exit code: $EXIT_CODE)"

  _log_event "INFO" "ralph" "iteration_end" "{\"iteration\":$i,\"exit_code\":$EXIT_CODE,\"duration_ms\":$((ITERATION_DURATION * 1000)),\"story_id\":\"$CURRENT_STORY_ID\"}"

  # Fire after_iteration plugin hook
  _trace_span_start "$SESSION_ID" "iter-${i}-plugin-after" "iter-${i}" "plugin_after_iteration" "{\"story_id\":\"${CURRENT_STORY_ID}\"}"
  _plugins_event after_iteration "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$i"
  _trace_span_end "$SESSION_ID" "iter-${i}-plugin-after"

  # End iteration span
  _trace_span_end "$SESSION_ID" "iter-${i}" "{\"duration_seconds\":${ITERATION_DURATION},\"exit_code\":${EXIT_CODE}}"

  # --- Idle iteration detection ---
  handle_idle_loop "$EXIT_CODE" "$ITERATION_DURATION" "$i"

  # --- Analyze exit reason ---

  # Case 1: Check completion + secondary LLM signal check
  check_completion "$i" "$ITERATION_DURATION"

  # Case 2: Timeout (exit code 124 from gtimeout/timeout)
  if [ "$EXIT_CODE" -eq 124 ]; then
    handle_timeout "$i" "$ITERATION_DURATION"
    _log_event "ERROR" "ralph" "failure_recorded" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"failure_type\":\"timeout\",\"duration_ms\":$((ITERATION_DURATION * 1000))}"
    _plugins_event story_failed "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$i"
  fi

  # Case 3: Crash (non-zero exit, not timeout)
  if [ "$EXIT_CODE" -ne 0 ] && [ "$EXIT_CODE" -ne 124 ]; then
    handle_crash "$EXIT_CODE" "$i" "$ITERATION_DURATION"
    _log_event "ERROR" "ralph" "failure_recorded" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"failure_type\":\"crash\",\"exit_code\":$EXIT_CODE}"
    _plugins_event story_failed "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$i"
  fi

  # Case 4: Success (exit code 0, no COMPLETE signal)
  if [ "$EXIT_CODE" -eq 0 ]; then
    # Reset counters on successful iteration (via Python IPC)
    COUNTERS_JSON=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_update_counter_success /dev/null \
      --input "{\"counters\":$COUNTERS_JSON}" 2>/dev/null || echo "$COUNTERS_JSON")
    rm -f "$LAST_ERROR_HASH_FILE"

    # Opt A: Record recovery outcome (success) if there was a prior recovery
    if [ "${RALPH_RECOVERY_TRACKING:-true}" = "true" ]; then
      _REC_FILE="$RALPH_RUNTIME_DIR/diagnostics/recovery-config.json"
      if [ -f "$_REC_FILE" ]; then
        _LAST_REC=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" recovery_get_last_info "$_REC_FILE" 2>/dev/null || echo '{"failure_type":"","action":""}')
        _LAST_REC_ACT=$(echo "$_LAST_REC" | jq -r '.action // ""')
        _LAST_REC_FT=$(echo "$_LAST_REC" | jq -r '.failure_type // ""')
        if [ -n "$_LAST_REC_ACT" ] && [ "$_LAST_REC_ACT" != "retry_as_is" ]; then
          python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" recovery_record_outcome "$_REC_FILE" \
            --input "{\"failure_type\":\"$_LAST_REC_FT\",\"action\":\"$_LAST_REC_ACT\",\"success\":true}" \
            > /dev/null 2>&1 || true
        fi
      fi
    fi
  fi

  echo "Iteration $i complete. Continuing..."

  # --- Read overseer action signals ---
  SIGNAL=$(_ralph_read_signal "$ACTION_SIGNAL" 2>/dev/null || echo "")
  if [ -n "$SIGNAL" ]; then
    SIGNAL_TYPE=$(echo "$SIGNAL" | cut -d'|' -f1)
    SIGNAL_STORY=$(echo "$SIGNAL" | cut -d'|' -f2)
    SIGNAL_DETAIL=$(echo "$SIGNAL" | cut -d'|' -f3-)

    case "$SIGNAL_TYPE" in
      TIMEOUT_OVERRIDE)
        echo "  [overseer] Timeout override: $SIGNAL_STORY → ${SIGNAL_DETAIL}s"
        _log_event "INFO" "ralph" "recovery_triggered" "{\"signal_type\":\"TIMEOUT_OVERRIDE\",\"story_id\":\"$SIGNAL_STORY\",\"timeout\":${SIGNAL_DETAIL}}"
        ;;
      SKIP_STORY)
        echo "  [overseer] Story $SIGNAL_STORY auto-skipped (post-iteration): $SIGNAL_DETAIL"
        # Delegate prd.json + session-state mutation to Python
        if [ -n "$SIGNAL_STORY" ]; then
          python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" signal_skip_story "$STATE_FILE" \
            --input "{\"story_id\":\"$SIGNAL_STORY\",\"reason\":\"$SIGNAL_DETAIL\",\"prd_path\":\"$PRD_FILE\"}" \
            > /dev/null 2>&1 || echo "  [warn] signal_skip_story failed for $SIGNAL_STORY"
          # Reset counters so next story starts fresh
          COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0 | .consecutive_idle = 0 | .consecutive_no_changes = 0 | .consecutive_identical_error = 0')
          rm -f "$LAST_ERROR_HASH_FILE"
          echo "  [overseer] Marked $SIGNAL_STORY as skipped in prd.json"
        fi
        _log_event "WARN" "ralph" "recovery_triggered" "{\"signal_type\":\"SKIP_STORY\",\"story_id\":\"$SIGNAL_STORY\",\"reason\":\"$SIGNAL_DETAIL\"}"
        # Update current story so state update reflects the next one
        CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
        CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")
        ;;
      *)
        echo "  [overseer] Unknown signal: $SIGNAL"
        _log_event "WARN" "ralph" "recovery_triggered" "{\"signal_type\":\"UNKNOWN\",\"raw\":\"$SIGNAL\"}"
        ;;
    esac
  fi

  # --- Workflow guard: verify PRD integrity after agent work ---
  POST_ITERATION_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" workflow_validate_prd "$PRD_FILE" 2>/dev/null || echo '{"ok":true}')
  POST_OK=$(echo "$POST_ITERATION_CHECK" | jq -r '.ok // true')
  if [ "$POST_OK" != "true" ]; then
    POST_VIOLATION=$(echo "$POST_ITERATION_CHECK" | jq -r '.violation // "Unknown PRD violation"')
    echo ""
    echo "CRITICAL: PRD story order violation detected after iteration $i"
    echo "  → $POST_VIOLATION"
    echo "  The agent may have incorrectly marked a story complete out of order."
    _log_event "CRITICAL" "ralph" "prd_order_violation_post_iteration" \
      "{\"iteration\":$i,\"violation\":\"$POST_VIOLATION\"}"
    state_mark_session_status "$STATE_FILE" "needs_review"
    exit 1
  fi

  # Write per-iteration state
  CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")
  PENDING_IDS=$(jq -c '[.userStories[] | select(.passes == false) | .id]' "$PRD_FILE" 2>/dev/null || echo "[]")

  # Check for timeout override from recovery
  STORY_TIMEOUT=$CURRENT_TIMEOUT
  if [ -f "$RECOVERY_FILE" ] && [ -n "$CURRENT_STORY_ID" ]; then
    OVERRIDE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.storyTimeoutOverrides[$sid] // "0"' "$RECOVERY_FILE" 2>/dev/null || echo "0")
    if [ "$OVERRIDE" != "0" ] && [ -n "$OVERRIDE" ]; then
      STORY_TIMEOUT=$OVERRIDE
    fi
  fi

  _trace_span_start "$SESSION_ID" "iter-${i}-state-update" "iter-${i}" "state_update" "{\"story_id\":\"${CURRENT_STORY_ID}\",\"iteration\":${i}}"
  _safe_state_op "update_iteration" state_update_iteration "$STATE_FILE" "$i" "$EXIT_CODE" "$ITERATION_DURATION" "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$PENDING_IDS" "ralph-${PROJECT_NAME}" "$STORY_TIMEOUT" || true
  _trace_span_end "$SESSION_ID" "iter-${i}-state-update"

  # --- Persist iteration context for cross-iteration continuity ---
  jq -n \
    --arg project_dir "$PROJECT_DIR" \
    --argjson iteration "$i" \
    --arg story_id "$CURRENT_STORY_ID" \
    --arg story_title "$CURRENT_STORY_TITLE" \
    --argjson exit_code "$EXIT_CODE" \
    --argjson duration_seconds "$ITERATION_DURATION" \
    '{project_dir: $project_dir, iteration: $iteration, story_id: $story_id, story_title: $story_title, exit_code: $exit_code, duration_seconds: $duration_seconds}' \
  | python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" append_context "$RALPH_RUNTIME_DIR" --input - > /dev/null 2>&1 || true

  # --- Opt C: Update cross-story entropy state ---
  if [ "${RALPH_ENTROPY_CONDUCTION:-true}" = "true" ]; then
    _ENTROPY_MEM=$(_get_free_memory_mb)
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" entropy_update "$RALPH_RUNTIME_DIR" \
      --input "{\"exit_code\":$EXIT_CODE,\"duration\":$ITERATION_DURATION,\"memory_mb\":${_ENTROPY_MEM:-0}}" \
      > /dev/null 2>&1 || true
  fi

  # --- Auto-commit newly completed stories (via Python IPC) ---
  if [ -f "$PRD_FILE" ] && [ -d "$PROJECT_DIR/.git" ]; then
    COMPLETION_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_detect_completions "$PRD_FILE" \
      --input "{\"before_completed_ids\":$BEFORE_STORY_COMPLETED_JSON}" 2>/dev/null || echo '{"has_new_completions":false,"newly_completed":[]}')

    if echo "$COMPLETION_RESULT" | jq -e '.has_new_completions' > /dev/null 2>&1; then
      NEWLY_COMPLETED=$(echo "$COMPLETION_RESULT" | jq -r '.newly_completed[]')
      for sid in $NEWLY_COMPLETED; do
        # Skip stories that were auto-skipped by overseer — they are NOT truly completed
        _IS_SKIPPED=$(jq -r --arg sid "$sid" '.userStories[] | select(.id == $sid) | .skipped // false' "$PRD_FILE" 2>/dev/null || echo "false")
        if [ "$_IS_SKIPPED" = "true" ]; then
          echo "  [git] Story $sid was skipped by overseer — skipping commit"
          _log_event "INFO" "ralph" "story_skipped_no_commit" "{\"story_id\":\"$sid\"}"
          continue
        fi

        title=$(jq -r --arg sid "$sid" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "$sid")

        echo "  [git] Story $sid ($title) completed — recording and committing"
        _log_event "INFO" "ralph" "story_completed" "{\"story_id\":\"$sid\",\"story_title\":\"$title\",\"exit_code\":$EXIT_CODE}"
        _plugins_event story_complete "$sid" "$title" "$i"

        # --- Quality gate: independent verification ---
        if [ "${RALPH_SKIP_QUALITY_GATE:-false}" != "true" ]; then
          QUALITY_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" quality_check /dev/null \
            --input "{\"project_dir\":\"$PROJECT_DIR\"}" 2>/dev/null || echo '{"passed":true}')
          QUALITY_PASSED=$(echo "$QUALITY_RESULT" | jq -r '.passed // true')
          if [ "$QUALITY_PASSED" != "true" ]; then
            QUALITY_SUMMARY=$(echo "$QUALITY_RESULT" | jq -r '.summary // "Quality check failed"')
            echo "  [quality-gate] BLOCKED: $QUALITY_SUMMARY"
            echo "$QUALITY_RESULT" | jq -r '.checks | to_entries[] | select(.value == false) | "    FAILED: \(.key)"'
            _log_event "WARN" "ralph" "quality_gate_blocked" "{\"story_id\":\"$sid\",\"summary\":\"$QUALITY_SUMMARY\"}"
            echo "$QUALITY_RESULT" | jq -r '.output | to_entries[] | select(.value | length > 0) | "QUALITY FAILURE in \(.key): \(.value)"' \
              > "$RALPH_RUNTIME_DIR/state/.gate-hints"
            state_prd_set_story_pass "$PRD_FILE" "$sid" false
            continue
          fi
        fi

        # --- Layer compliance check (before commit) ---
        LAYER_CHECK_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" layer_check /dev/null \
          --input "{\"project_dir\":\"$PROJECT_DIR\",\"changed_files\":$(cd "$PROJECT_DIR" && git diff --name-only HEAD 2>/dev/null | jq -R '.' | jq -s 'map(select(length > 0))' || echo '[]'),\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}" 2>/dev/null || echo '{"clean":true}')

        if echo "$LAYER_CHECK_RESULT" | jq -e '.clean' > /dev/null 2>&1; then
          : # clean, proceed to commit
        else
          LAYER_SUMMARY=$(echo "$LAYER_CHECK_RESULT" | jq -r '.summary // "Layer violations detected"')
          echo "  [layer-guard] BLOCKED: $LAYER_SUMMARY"
          echo "$LAYER_CHECK_RESULT" | jq -r '.violations[] | "    \(.file): \(.forbidden_import) -> \(.rule_description)"'
          _log_event "WARN" "ralph" "layer_violation_blocked" "{\"story_id\":\"$sid\",\"violations\":$(echo "$LAYER_CHECK_RESULT" | jq '.violations | length')}"

          echo "$LAYER_CHECK_RESULT" | jq -r '.violations[] | "LAYER VIOLATION in \(.file): do not import \(.forbidden_import) — \(.rule_description)"' \
            > "$RALPH_RUNTIME_DIR/state/.gate-hints"

          # Roll back: mark story as not complete
          state_prd_set_story_pass "$PRD_FILE" "$sid" false
          continue
        fi

        # --- Commit approval gate (optional, controlled by env var) ---
        if [ "${ENABLE_COMMIT_APPROVAL:-false}" = "true" ]; then
          request_commit_approval "$sid" "$title"
          if [ $? -ne 0 ]; then
            # Rejected — stash changes + rollback prd.json
            cd "$PROJECT_DIR" && git stash --quiet 2>/dev/null || true
            state_prd_set_story_pass "$PRD_FILE" "$sid" false
            echo "  [approval] Commit rejected — changes stashed, story $sid rolled back"
            _log_event "INFO" "ralph" "commit_rejected" "{\"story_id\":\"$sid\"}"
            continue
          fi
        fi

        # Auto-commit via Python IPC (pass prev hash to detect Claude's own commits)
        # expected_branch ensures commits land on the correct feature branch, not main
        CURRENT_BRANCH=$(jq -r '.branchName // empty' "$PRD_FILE" 2>/dev/null || echo "")
        COMMIT_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_auto_commit /dev/null \
          --input "{\"project_dir\":\"$PROJECT_DIR\",\"story_id\":\"$sid\",\"story_title\":\"$title\",\"prev_hash\":\"$ITERATION_START_HASH\",\"expected_branch\":\"$CURRENT_BRANCH\"}" 2>/dev/null || echo '{"committed":false,"branch_ok":true}')
        BRANCH_OK=$(echo "$COMMIT_RESULT" | jq -r '.branch_ok // true')
        if [ "$BRANCH_OK" != "true" ]; then
          BRANCH_ERR=$(echo "$COMMIT_RESULT" | jq -r '.branch_error // "unknown"')
          echo "  [git] BRANCH GUARD BLOCKED: $BRANCH_ERR"
          _log_event "WARN" "ralph" "commit_branch_guard" "{\"story_id\":\"$sid\",\"error\":\"$BRANCH_ERR\"}"
          continue
        fi
        if echo "$COMMIT_RESULT" | jq -e '.committed' > /dev/null 2>&1; then
          FILES_CHANGED=$(echo "$COMMIT_RESULT" | jq -r '.files_changed // 0')
          PRE_COMMITTED=$(echo "$COMMIT_RESULT" | jq -r '.pre_committed // false')
          _log_event "INFO" "ralph" "story_committed" "{\"story_id\":\"$sid\",\"files_changed\":$FILES_CHANGED,\"pre_committed\":$PRE_COMMITTED}"

          _safe_state_op "record_story_complete($sid)" state_record_story_complete "$STATE_FILE" "$sid" "$EXIT_CODE" "$ITERATION_DURATION" || true

          # Discard pre-story snapshot — story is complete, no rollback needed
          state_discard_pre_story_snapshot "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$sid" 2>/dev/null || true

          # --- Post-commit wiki health check (via .ralph/wiki-lint.sh) ---
          if [ -n "$WORKSPACE_ROOT" ] && [ -f "$RALPH_TEMPLATES_DIR/wiki-lint.sh" ]; then
            WIKI_OUTPUT=$(bash "$RALPH_TEMPLATES_DIR/wiki-lint.sh" "$WORKSPACE_ROOT" 2>/dev/null) || true
            WIKI_STATUS=$(echo "$WIKI_OUTPUT" | { grep "^WIKI_STATUS=" || true; } | cut -d= -f2)
            WIKI_ISSUES=$(echo "$WIKI_OUTPUT" | { grep "^WIKI_ISSUES=" || true; } | cut -d= -f2)
            if [ "$WIKI_STATUS" = "healthy" ]; then
              echo "  [wiki] Story $sid: healthy ($(echo "$WIKI_OUTPUT" | { grep "^WIKI_PAGES=" || true; } | cut -d= -f2) pages)"
            elif [ "$WIKI_STATUS" = "issues" ]; then
              echo "  [wiki] Story $sid: $WIKI_ISSUES issue(s) found"
              echo "$WIKI_OUTPUT" | grep "^WIKI_" | while IFS== read -r key val; do
                [ "$val" -gt 0 ] 2>/dev/null && echo "  [wiki]   $key=$val"
              done
            fi
          fi
        else
          echo "  [git] Story $sid completed but no code changes detected"
          _log_event "WARN" "ralph" "story_complete_no_changes" "{\"story_id\":\"$sid\"}"
          # Roll back: a story without code changes is NOT truly complete
          state_prd_set_story_pass "$PRD_FILE" "$sid" false
          echo "  [git] Story $sid rolled back to pending (no code changes)"
          _log_event "INFO" "ralph" "story_rolled_back" "{\"story_id\":\"$sid\",\"reason\":\"no_code_changes\"}"
        fi
      done
    fi
  fi

  # --- Git diff verification: did this iteration produce real changes? ---
  handle_no_changes

  # Snapshot working tree at end of each iteration — preserves uncommitted changes
  # for recovery if the next iteration fails (timeout/crash/idle-loop).
  _safe_state_op "snapshot_working_tree" state_snapshot_working_tree "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$CURRENT_STORY_ID" || true

  # --- Self-healing: verify .ralph/ state files survived the snapshot ---
  self_heal_state

  sleep 2
done

echo ""
echo "Ralph reached max iterations ($MAX_ITERATIONS) without completing all tasks."
echo "Check $PROGRESS_FILE for status."

PENDING_AT_END=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
_log_event "WARN" "ralph" "max_iterations_reached" "{\"max_iterations\":$MAX_ITERATIONS,\"pending_stories\":$PENDING_AT_END}"

# Archive the incomplete run so artifacts aren't lost (skip in multi-phase mode)
if [ -z "$MANIFEST_FILE" ] && [ -f "$PRD_FILE" ]; then
  ARCHIVE_END_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_archive_session /dev/null \
    --input "{\"prd_file\":\"$PRD_FILE\",\"progress_file\":\"$PROGRESS_FILE\",\"last_branch_file\":\"$LAST_BRANCH_FILE\",\"archive_dir\":\"$ARCHIVE_DIR\",\"reason\":\"max_iterations\"}" 2>/dev/null || echo '{"archived":false}')
  if echo "$ARCHIVE_END_RESULT" | jq -e '.archived' > /dev/null 2>&1; then
    ARCHIVE_FOLDER=$(echo "$ARCHIVE_END_RESULT" | jq -r '.archive_folder // ""')
    echo "Archiving incomplete run to: $ARCHIVE_FOLDER"
    _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$ARCHIVE_FOLDER\",\"reason\":\"max_iterations\"}"
  fi
fi

exit 1
