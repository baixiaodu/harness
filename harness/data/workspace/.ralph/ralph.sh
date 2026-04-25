#!/bin/bash
# Ralph Wiggum - Long-running AI agent loop
# Usage: ./ralph.sh [--tool amp|claude] [max_iterations]

set -eo pipefail

# Parse arguments
TOOL="claude"  # Default to claude (amp is deprecated)
MAX_ITERATIONS=10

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
# Runtime state (prd.json, progress.txt, session-state.json) lives in project/.ralph/
source "$SCRIPT_DIR/lib/resolve.sh" || { echo "ERROR: resolve.sh missing"; exit 1; }
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

# Step 2: Runtime directory = wherever prd.json lives (project-specific .ralph/)
# Respect RALPH_RUNTIME_DIR if already provided by the orchestrator (e.g. harness CLI).
# Otherwise, if this script was invoked from a project's .ralph/, use that.
# Fallback to SCRIPT_DIR (single-project layout).
if [ -n "${RALPH_RUNTIME_DIR:-}" ]; then
  : # keep orchestrator-provided value
elif [ -f "$SCRIPT_DIR/prd.json" ] && [ "$SCRIPT_DIR" != "$RALPH_TEMPLATES_DIR" ]; then
  RALPH_RUNTIME_DIR="$SCRIPT_DIR"
else
  RALPH_RUNTIME_DIR="$SCRIPT_DIR"
fi

export RALPH_TEMPLATES_DIR RALPH_RUNTIME_DIR

# Source state management library from templates
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"
source "$RALPH_TEMPLATES_DIR/ralph-runner.sh"
source "$RALPH_TEMPLATES_DIR/ralph-loop-handlers.sh"

PRD_FILE="$RALPH_RUNTIME_DIR/prd.json"
PROGRESS_FILE="$RALPH_RUNTIME_DIR/progress.txt"
ARCHIVE_DIR="$RALPH_RUNTIME_DIR/archives"
LAST_BRANCH_FILE="$RALPH_RUNTIME_DIR/.last-branch"
STATE_FILE="$RALPH_RUNTIME_DIR/session-state.json"
ACTION_SIGNAL="$RALPH_RUNTIME_DIR/.overseer-action"  # signals from overseer daemon

# --- Memory detection helper ---
# Get available memory including purgeable + inactive pages (Mac caches heavily)
# free + purgeable + ~80% of inactive = realistic available memory for new processes
_get_free_memory_mb() {
  vm_stat 2>/dev/null | awk '
    /page size of/ { page_size = $8 }
    /Pages free:/ { free_pages = $3 + 0 }
    /Pages purgeable:/ { purgeable_pages = $3 + 0 }
    /Pages inactive:/ { inactive_pages = $3 + 0 }
    END {
      if (page_size == "") page_size = 4096  # fallback to 4KB
      # Inactive is mostly reclaimable — use 80% as conservative estimate
      total_available = free_pages + purgeable_pages + int(inactive_pages * 0.8)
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

# --- Pre-flight checks ---
echo "=== Pre-flight checks ==="

# Clean up stale temp files from crashed runs
rm -f /tmp/ralph-prompt-*.md /tmp/ralph-iter-*.out "$RALPH_RUNTIME_DIR"/*.tmp 2>/dev/null || true

# Detect project directory
# .ralph can be at projects/.ralph/ (multi-project) or projects/<name>/.ralph/ (single-project)
# Respect PROJECT_DIR if already provided by the orchestrator (e.g. harness CLI).
PROJECT_DIR="${PROJECT_DIR:-}"
RALPH_PARENT="$(dirname "$RALPH_RUNTIME_DIR")"

# Only auto-detect if PROJECT_DIR is not already set
if [ -z "$PROJECT_DIR" ]; then
  # Check if parent dir is the project itself (single-project layout)
  # Check .git/ FIRST — empty projects (scaffolding phase) won't have code yet
  if [ -d "$RALPH_PARENT/.git" ] || [ -f "$RALPH_PARENT/package.json" ] || [ -d "$RALPH_PARENT/backend" ]; then
    PROJECT_DIR="$RALPH_PARENT"
  elif [ -d "$RALPH_PARENT" ]; then
    # .ralph is at projects/.ralph/, need to find the right project
    # Strategy 1: Derive from tmux session name (ralph-<project-name>)
    TMUX_SESSION="${TMUX:-}"
    if [ -n "$TMUX_SESSION" ]; then
      # Extract project name from "ralph-<name>" or use env var
      SESSION_NAME="${TMUX_SESSION##*ralph-}"
      if [ -n "$SESSION_NAME" ] && [ "$SESSION_NAME" != "$TMUX_SESSION" ]; then
        CANDIDATE="$RALPH_PARENT/$SESSION_NAME"
        if [ -d "$CANDIDATE/.git" ] || [ -f "$CANDIDATE/package.json" ] || [ -d "$CANDIDATE/backend" ] || [ -d "$CANDIDATE/frontend" ]; then
          PROJECT_DIR="$CANDIDATE"
        fi
      fi
    fi
    # Strategy 2: Fall back to scanning subdirectories (with nullglob safety)
    if [ -z "$PROJECT_DIR" ]; then
      shopt -s nullglob 2>/dev/null || true
      for candidate in "$RALPH_PARENT"/*/; do
        if [ -d "$candidate/.git" ] || [ -f "$candidate/package.json" ] || [ -d "$candidate/backend" ] || [ -d "$candidate/frontend" ]; then
          PROJECT_DIR="$candidate"
          break
        fi
      done
      shopt -u nullglob 2>/dev/null || true
    fi
  fi
fi

if [ -z "$PROJECT_DIR" ]; then
  echo "WARNING: Could not detect project directory. Ralph will work from $RALPH_RUNTIME_DIR"
  echo "  Fix: Ensure project directory exists as sibling of .ralph/"
else
  echo "  Project directory: $PROJECT_DIR"
  # Verify project has node_modules (dependencies installed)
  if [ -d "$PROJECT_DIR/backend" ] && [ ! -d "$PROJECT_DIR/backend/node_modules" ]; then
    if [ "${RALPH_AUTO_INSTALL:-}" = "1" ]; then
      echo "  Backend node_modules missing — running npm install..."
      cd "$PROJECT_DIR/backend" && npm install 2>&1 | tail -5
      echo "  Backend install done"
    else
      echo "  WARNING: Backend node_modules missing. Set RALPH_AUTO_INSTALL=1 to auto-install."
    fi
  fi
  if [ -d "$PROJECT_DIR/frontend" ] && [ ! -d "$PROJECT_DIR/frontend/node_modules" ]; then
    if [ "${RALPH_AUTO_INSTALL:-}" = "1" ]; then
      echo "  Frontend node_modules missing — running npm install..."
      cd "$PROJECT_DIR/frontend" && npm install 2>&1 | tail -5
      echo "  Frontend install done"
    else
      echo "  WARNING: Frontend node_modules missing. Set RALPH_AUTO_INSTALL=1 to auto-install."
    fi
  fi
fi

# Export PROJECT_DIR so Claude Code knows where to work
export PROJECT_DIR

# Ensure .gitignore exists and excludes .ralph/ (prevents runtime state from being committed)
if [ -d "$PROJECT_DIR/.git" ]; then
  if [ -f "$PROJECT_DIR/.gitignore" ]; then
    grep -qE '^\.?ralph/?$|^\.?ralph/\*$' "$PROJECT_DIR/.gitignore" 2>/dev/null || {
      echo ".ralph/" >> "$PROJECT_DIR/.gitignore"
      echo "  Added .ralph/ to .gitignore"
    }
  else
    echo ".ralph/" > "$PROJECT_DIR/.gitignore"
    echo "  Created .gitignore with .ralph/ exclusion"
  fi
fi

# Export workspace root so Ralph agent can resolve absolute paths to skill scripts
WORKSPACE_ROOT="$(dirname "$(dirname "$RALPH_RUNTIME_DIR")")"
export WORKSPACE_ROOT

# --- Pre-flight checks (continued) ---

# Check disk space (need at least 500MB free)
DISK_FREE=$(df -m "$RALPH_RUNTIME_DIR" | awk 'NR==2 {print $4}')
if [ "$DISK_FREE" -lt 500 ] 2>/dev/null; then
  echo "FAIL: Only ${DISK_FREE}MB disk free. Need at least 500MB."
  exit 1
fi
echo "  Disk space: ${DISK_FREE}MB free — OK"
_log_event "INFO" "system" "resource_check" "{\"disk_free_mb\":$DISK_FREE,\"mem_free_mb\":\"${MEM_FREE_MB}\"}"

# Check memory (need at least 500MB free)
if command -v vm_stat &>/dev/null; then
  # macOS: page size varies by architecture (Intel=4KB, Apple Silicon=16KB)
  MEM_PAGE_SIZE=$(vm_stat | head -1 | sed 's/.*page size of \([0-9]*\) bytes.*/\1/')
  MEM_FREE_PAGES=$(vm_stat | awk '/Pages free:/ {print $3}' | tr -d '.')
  # Also count purgeable, speculative, and inactive pages (available on demand on macOS)
  MEM_PURGEABLE=$(vm_stat | awk '/Pages purgeable:/ {print $3}' | tr -d '.' || echo 0)
  MEM_SPECULATIVE=$(vm_stat | awk '/Pages speculative:/ {print $3}' | tr -d '.' || echo 0)
  MEM_INACTIVE=$(vm_stat | awk '/Pages inactive:/ {print $3}' | tr -d '.' || echo 0)
  MEM_FREE_MB=$(( (MEM_FREE_PAGES + MEM_PURGEABLE + MEM_SPECULATIVE + MEM_INACTIVE) * MEM_PAGE_SIZE / 1024 / 1024 ))
else
  MEM_FREE_MB=$(free -m 2>/dev/null | awk '/^Mem:/ {print $7}' || echo "unknown")
fi

# Memory thresholds
MEM_WARN_THRESHOLD=500    # Warning below 500MB
MEM_FAIL_THRESHOLD=100    # Fatal below 100MB

if [ "$MEM_FREE_MB" != "unknown" ] && [ "$MEM_FREE_MB" -lt "$MEM_FAIL_THRESHOLD" ] 2>/dev/null; then
  echo "FAIL: Only ${MEM_FREE_MB}MB memory free. Need at least ${MEM_FAIL_THRESHOLD}MB."
  echo "  Close other applications or increase system memory before running Ralph."
  exit 1
fi
if [ "$MEM_FREE_MB" != "unknown" ] && [ "$MEM_FREE_MB" -lt "$MEM_WARN_THRESHOLD" ] 2>/dev/null; then
  echo "WARNING: Only ${MEM_FREE_MB}MB memory free (below ${MEM_WARN_THRESHOLD}MB threshold)."
  echo "  Claude Code may be slow or get OOM-killed. Consider closing other apps."
else
  echo "  Memory free: ${MEM_FREE_MB}MB — OK"
fi
_log_event "INFO" "system" "resource_check" "{\"disk_free_mb\":$DISK_FREE,\"mem_free_mb\":\"${MEM_FREE_MB}\"}"

# Verify prd.json exists and is valid JSON
# CRITICAL: Check manifest FIRST — if multi-phase mode, delegate to ralph-phases.sh
# even if a stale prd.json exists from a previous phase.
if [ -n "$MANIFEST_FILE" ] && [ -f "$MANIFEST_FILE" ]; then
  # Multi-phase mode: delegate to ralph-phases.sh
  echo "  Multi-phase mode detected: $MANIFEST_FILE"
  # NOTE: Do NOT export MANIFEST_FILE — passing as --manifest arg is sufficient.
  # Exporting it would cause nested ralph.sh invocations to re-enter multi-phase mode.
  exec bash "$RALPH_TEMPLATES_DIR/ralph-phases.sh" --manifest "$MANIFEST_FILE" --tool "$TOOL" "$MAX_ITERATIONS"
  exit $?
elif [ -f "$PRD_FILE" ]; then
  if ! jq empty "$PRD_FILE" 2>/dev/null; then
    echo "FAIL: prd.json is not valid JSON"
    exit 1
  fi
else
  echo "FAIL: prd.json not found in $RALPH_RUNTIME_DIR"
  exit 1
fi

# Auto-populate empty descriptions from acceptance criteria (safety net)
STORIES_WITHOUT_DESC=$(jq '[.userStories[] | select(.description == "" or .description == null)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
if [ "$STORIES_WITHOUT_DESC" -gt 0 ] 2>/dev/null; then
  echo "  [auto-fix] $STORIES_WITHOUT_DESC stories have empty descriptions — populating from acceptance criteria"
  (
    _flock_x 200
    TMP_PRD="${PRD_FILE}.tmp"
    jq '
      .userStories |= map(
        if (.description == "" or .description == null) and (.acceptanceCriteria | length > 0) then
          .description = "Acceptance criteria:\n" + (.acceptanceCriteria | map("  - " + .) | join("\n"))
        else . end
      )
    ' "$PRD_FILE" > "$TMP_PRD" && mv "$TMP_PRD" "$PRD_FILE"
  ) 200>"${PRD_FILE}.lock"
fi

# Count pending stories
TOTAL_STORIES=$(jq '.userStories | length' "$PRD_FILE" 2>/dev/null || echo "0")
PENDING_STORIES=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
COMPLETED_STORIES=$((TOTAL_STORIES - PENDING_STORIES))
echo "  Stories: $COMPLETED_STORIES/$TOTAL_STORIES completed, $PENDING_STORIES pending"
echo ""

# --- Workflow guard: validate PRD story order at startup ---
PRD_VALIDATION=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" workflow_validate_prd "$PRD_FILE" 2>/dev/null || echo '{"ok":true}')
PRD_OK=$(echo "$PRD_VALIDATION" | jq -r '.ok // true')
if [ "$PRD_OK" != "true" ]; then
  PRD_VIOLATION=$(echo "$PRD_VALIDATION" | jq -r '.violation // "Unknown PRD violation"')
  echo "CRITICAL: PRD story order violation detected at startup"
  echo "  → $PRD_VIOLATION"
  _log_event "CRITICAL" "ralph" "prd_order_violation_startup" "{\"violation\":\"$PRD_VIOLATION\"}"
  exit 1
fi

# --- Session state initialization ---

PROJECT_NAME=$(basename "$PROJECT_DIR" 2>/dev/null || echo "unknown")
HEARTBEAT_FILE="/tmp/ralph-heartbeat-${PROJECT_NAME}"
HEARTBEAT_PERSISTENT="$RALPH_RUNTIME_DIR/.heartbeat"

# Generate a stable session ID for this run
SESSION_ID="ralph-${PROJECT_NAME}-$(date +%Y%m%d-%H%M%S)"
RALPH_PID_FILE="$RALPH_RUNTIME_DIR/.ralph-shell.pid"

# --- Process lifecycle: PID file + child cleanup + signal traps ---
_cleanup_children() {
  # Kill all child processes (gtimeout, claude, etc.) to prevent orphans
  pkill -P $$ 2>/dev/null || true
}

cleanup_on_exit() {
  local exit_code=$?
  _cleanup_children
  if [ -f "$STATE_FILE" ]; then
    # Only update if still "running" — don't overwrite explicit terminal states
    CURRENT_STATUS=$(jq -r '.session.status // "running"' "$STATE_FILE" 2>/dev/null || echo "running")
    if [ "$CURRENT_STATUS" = "running" ]; then
      local tmp="${STATE_FILE}.tmp"
      local status_label="crashed"
      if [ "$exit_code" -eq 0 ]; then
        status_label="complete"
      elif [ "$exit_code" -eq 124 ]; then
        status_label="timed_out"
      elif [ "$exit_code" -eq 1 ]; then
        status_label="stopped"
      fi
      (
        _flock_x 200
        jq --arg st "$status_label" --arg now "$(date -u +%Y-%m-%dT%H:%M:%S+08:00)" \
          '.session.status = $st | .session.lastIterationEnd = $now' \
          "$STATE_FILE" > "$tmp" 2>/dev/null && mv "$tmp" "$STATE_FILE"
      ) 200>"${STATE_FILE}.lock"
    fi
  fi
  rm -f "$HEARTBEAT_FILE" "$RALPH_PID_FILE"
}
trap cleanup_on_exit EXIT SIGTERM SIGINT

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
      TMP_STATE="${STATE_FILE}.tmp"
      (
        _flock_x 200
        jq --argjson phase "$PHASE_CONTEXT" '.phase = $phase' "$STATE_FILE" > "$TMP_STATE" && mv "$TMP_STATE" "$STATE_FILE"
      ) 200>"${STATE_FILE}.lock"
      echo "[state] Phase context restored: $(echo "$PHASE_CONTEXT" | jq -r '.title // "unknown"')"
    fi
  fi
else
  echo "[state] Initializing new session"
  _log_event "INFO" "ralph" "session_init" "{\"project\":\"$PROJECT_NAME\",\"tool\":\"$TOOL\",\"max_iterations\":$MAX_ITERATIONS}"
  state_init "$STATE_FILE" "$PROJECT_NAME" "$PROJECT_DIR" "ralph-${PROJECT_NAME}" "$TOOL" "$MAX_ITERATIONS"
fi

# Check for recovery timeout override
RECOVERY_FILE="$RALPH_RUNTIME_DIR/recovery-config.json"
if [ -f "$STATE_FILE" ] && [ -f "$RECOVERY_FILE" ]; then
  CURRENT_STORY_ID=$(jq -r '.currentStory.id // ""' "$STATE_FILE" 2>/dev/null || echo "")
  OVERRIDE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.storyTimeoutOverrides[$sid] // "0"' "$RECOVERY_FILE" 2>/dev/null || echo "0")
  if [ "$OVERRIDE" != "0" ] && [ -n "$OVERRIDE" ]; then
    CURRENT_TIMEOUT=$OVERRIDE
    echo "[state] Recovery timeout override: ${CURRENT_TIMEOUT}s for $CURRENT_STORY_ID"
  fi
fi

# --- Post-recovery progress verification ---
# If starting from a recovering session, check if the last story kept failing
if [ -f "$STATE_FILE" ]; then
  PREV_STATUS=$(jq -r '.session.status // ""' "$STATE_FILE" 2>/dev/null || echo "")
  if [ "$PREV_STATUS" = "recovering" ]; then
    echo "[post-recovery] Verifying recovery effectiveness..."
    PREV_STORY=$(jq -r '.currentStory.id // ""' "$STATE_FILE" 2>/dev/null || echo "")
    FAILURE_COUNT=$(jq --arg sid "$PREV_STORY" \
      '[.failureHistory[] | select(.storyId == $sid)] | length' "$STATE_FILE" 2>/dev/null || echo "0")

    if [ -n "$PREV_STORY" ] && [ "$PREV_STORY" != "" ] && [ "$FAILURE_COUNT" -ge 4 ]; then
      echo "[post-recovery] Story $PREV_STORY has $FAILURE_COUNT failures — forcing skip"
      (
        _flock_x 200
        TMP_SKIP="${PRD_FILE}.tmp"
        jq --arg sid "$PREV_STORY" '
          .userStories |= map(if .id == $sid then . + {skipped: true, skipReason: "Post-recovery: too many failures", passes: true} else . end)
        ' "$PRD_FILE" > "$TMP_SKIP" 2>/dev/null && mv "$TMP_SKIP" "$PRD_FILE"
      ) 200>"${PRD_FILE}.lock"
      echo "[post-recovery] Story $PREV_STORY marked as skipped in prd.json"
    else
      echo "[post-recovery] Recovery looks viable (failures: $FAILURE_COUNT) — continuing"
    fi
    # Reset state to running so we don't re-enter recovery checks next restart
    STATE_TMP="${STATE_FILE}.tmp"
    (
      _flock_x 200
      jq '.session.status = "running"' "$STATE_FILE" > "$STATE_TMP" 2>/dev/null && mv "$STATE_TMP" "$STATE_FILE"
    ) 200>"${STATE_FILE}.lock"
  fi
fi

# --- Heartbeat monitoring ---
# Write heartbeat every iteration; if file is older than 10min, previous run crashed
if [ -f "$HEARTBEAT_FILE" ]; then
  HEARTBEAT_AGE=$(( $(date +%s) - $(stat -f %m "$HEARTBEAT_FILE" 2>/dev/null || stat -c %Y "$HEARTBEAT_FILE" 2>/dev/null || echo "0") ))
  if [ "$HEARTBEAT_AGE" -gt 600 ]; then
    echo "WARNING: Heartbeat is ${HEARTBEAT_AGE}s old — previous run may have crashed"
    echo "  Last iteration state may be incomplete. Check progress.txt for details."
  fi
fi

# Archive previous run if branch changed
if [ -f "$PRD_FILE" ] && [ -f "$LAST_BRANCH_FILE" ]; then
  CURRENT_BRANCH=$(jq -r '.branchName // empty' "$PRD_FILE" 2>/dev/null || echo "")
  LAST_BRANCH=$(cat "$LAST_BRANCH_FILE" 2>/dev/null || echo "")

  if [ -n "$CURRENT_BRANCH" ] && [ -n "$LAST_BRANCH" ] && [ "$CURRENT_BRANCH" != "$LAST_BRANCH" ]; then
    # Archive the previous run
    DATE=$(date +%Y-%m-%d)
    # Strip branch prefix for archive folder name
    FOLDER_NAME=$(echo "$LAST_BRANCH" | sed 's|^feat/[0-9]*-||; s|^ralph/||; s|^agent/||')
    ARCHIVE_FOLDER="$ARCHIVE_DIR/$DATE/$FOLDER_NAME"

    echo "Archiving previous run: $LAST_BRANCH"
    _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$ARCHIVE_FOLDER\",\"reason\":\"branch_change\",\"from_branch\":\"$LAST_BRANCH\",\"to_branch\":\"$CURRENT_BRANCH\"}"
    mkdir -p "$ARCHIVE_FOLDER"
    [ -f "$PRD_FILE" ] && mv "$PRD_FILE" "$ARCHIVE_FOLDER/"
    [ -f "$PROGRESS_FILE" ] && mv "$PROGRESS_FILE" "$ARCHIVE_FOLDER/"
    [ -f "$LAST_BRANCH_FILE" ] && mv "$LAST_BRANCH_FILE" "$ARCHIVE_FOLDER/"
    echo "   Archived to: $ARCHIVE_FOLDER"

    # Reset progress file for new run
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

echo "Starting Ralph - Tool: $TOOL - Max iterations: $MAX_ITERATIONS"
echo "Date: $(date)"
echo "Working Directory: $(pwd)"
echo ""

# --- Pre-flight: verify there's actually work to do ---
PENDING_CHECK=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
if [ "$PENDING_CHECK" -eq 0 ]; then
  echo "All stories already complete — no work to do. Exiting."
  _log_event "INFO" "ralph" "session_complete" "{\"reason\":\"all_stories_done\"}"
  state_mark_session_status "$STATE_FILE" "complete" 2>/dev/null || true
  rm -f "$HEARTBEAT_FILE"
  exit 0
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

# Timeout configuration (seconds)
# Per-story timeout is read from prd.json each iteration (default below).
# US-FINAL always gets LONG_TIMEOUT. Complex stories can set .timeout field.
DEFAULT_TIMEOUT=900      # 15 minutes for normal stories
LONG_TIMEOUT=1200        # 20 minutes for US-FINAL
CURRENT_TIMEOUT=$DEFAULT_TIMEOUT

CONSECUTIVE_TIMEOUTS=0
MAX_CONSECUTIVE_TIMEOUTS=3
CONSECUTIVE_IDLE=0         # Track iterations that completed too quickly (<60s)
MAX_CONSECUTIVE_IDLE=3     # 3 quick iterations = agent is spinning
CONSECUTIVE_NO_CHANGES=0   # Track iterations with zero git changes
MAX_CONSECUTIVE_NO_CHANGES=5  # 5 zero-change iterations = confirmed empty run
CONSECUTIVE_IDENTICAL_ERROR=0   # Track iterations crashing with the same error signature
MAX_CONSECUTIVE_IDENTICAL_ERROR=3  # 3 identical crashes = confirmed death-loop, halt
PAUSE_CYCLES=0             # Track consecutive 30s pause-and-recheck loops on memory pressure
MAX_PAUSE_CYCLES=10        # 10 × 30s = 5min of sustained pressure → halt with fallback hint
LAST_COMMIT_HASH="$RALPH_RUNTIME_DIR/.last-commit-hash"
LAST_ERROR_HASH_FILE="$RALPH_RUNTIME_DIR/.last-error-hash"

for i in $(seq 1 $MAX_ITERATIONS); do
  # --- Check for pause marker (memory pressure) ---
  # Auto-resume when free memory recovers above 300MB (100MB hysteresis above the 200MB pause line)
  # to avoid flapping. Halt after MAX_PAUSE_CYCLES of sustained pressure so we never hang forever.
  if [ -f "$RALPH_RUNTIME_DIR/.pause" ]; then
    PAUSE_REASON=$(cat "$RALPH_RUNTIME_DIR/.pause" 2>/dev/null || echo "unknown")
    PAUSE_MEM_MB=$(_get_free_memory_mb)
    if [ "$PAUSE_MEM_MB" -ge 300 ] 2>/dev/null; then
      echo ""
      echo "RESUMED: memory recovered to ${PAUSE_MEM_MB}MB free (was: $PAUSE_REASON) — clearing .pause"
      _log_event "INFO" "ralph" "iteration_resumed" "{\"free_mb\":$PAUSE_MEM_MB,\"prior_reason\":\"$PAUSE_REASON\",\"pause_cycles\":$PAUSE_CYCLES}"
      rm -f "$RALPH_RUNTIME_DIR/.pause"
      PAUSE_CYCLES=0
      # fall through to the normal iteration body
    else
      PAUSE_CYCLES=$((PAUSE_CYCLES + 1))
      echo ""
      echo "PAUSED ($PAUSE_CYCLES/$MAX_PAUSE_CYCLES): $PAUSE_REASON (currently ${PAUSE_MEM_MB}MB free)"
      echo "  Close other applications, or remove $RALPH_RUNTIME_DIR/.pause manually to resume"
      _log_event "WARN" "ralph" "iteration_paused" "{\"reason\":\"$PAUSE_REASON\",\"iteration\":$i,\"pause_cycles\":$PAUSE_CYCLES,\"free_mb\":$PAUSE_MEM_MB}"

      if [ "$PAUSE_CYCLES" -ge "$MAX_PAUSE_CYCLES" ]; then
        echo ""
        echo "CRITICAL: $PAUSE_CYCLES consecutive pauses ($((PAUSE_CYCLES * 30))s of memory pressure) — halting"
        echo "  Recommendations:"
        echo "    1. Close other Claude/Amp processes:  pgrep -f claude  ;  pgrep -f amp"
        echo "    2. Free memory or close memory-heavy apps"
        echo "    3. Reduce MAX_ITERATIONS or split the PRD into smaller phases"
        _log_event "CRITICAL" "ralph" "memory_starvation" "{\"pause_cycles\":$PAUSE_CYCLES,\"max\":$MAX_PAUSE_CYCLES,\"iteration\":$i,\"free_mb\":$PAUSE_MEM_MB}"
        state_mark_session_status "$STATE_FILE" "stopped_memory_starvation"
        rm -f "$HEARTBEAT_FILE"
        exit 1
      fi

      sleep 30
      continue
    fi
  fi

  # --- Runtime resource checks ---
  MEM_FREE_MB=$(_get_free_memory_mb)
  # Skip pause-spiral on hosts where vm_stat is unavailable (returns 0); only pause when we have a real measurement.
  if [ "$MEM_FREE_MB" -gt 0 ] 2>/dev/null && [ "$MEM_FREE_MB" -lt 200 ] 2>/dev/null; then
    echo ""
    echo "WARNING: Only ${MEM_FREE_MB}MB memory free (below 200MB threshold)."
    echo "  Pausing iteration to prevent OOM. Will auto-resume when free memory exceeds 300MB."
    echo "memory_pressure — system memory critically low (${MEM_FREE_MB}MB free)" > "$RALPH_RUNTIME_DIR/.pause"
    _log_event "WARN" "ralph" "iteration_paused" "{\"reason\":\"memory_pressure\",\"free_mb\":$MEM_FREE_MB}"
    sleep 30
    continue
  fi

  # Detect concurrent claude processes (warn if ≥3)
  CONCURRENT_CLAUDE=$(pgrep -f "claude --dangerously" 2>/dev/null | wc -l | tr -d ' ')
  if [ "$CONCURRENT_CLAUDE" -ge 4 ] 2>/dev/null; then
    echo ""
    echo "WARNING: $CONCURRENT_CLAUDE claude processes detected."
    echo "  High concurrency may cause OOM. Consider closing other sessions."
    _log_event "WARN" "ralph" "high_concurrency" "{\"claude_processes\":$CONCURRENT_CLAUDE}"
  fi

  ITERATION_START=$(date +%s)
  CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")

  # Remember which story this iteration started with (for post-iteration commit)
  ITERATION_STORY_ID="$CURRENT_STORY_ID"
  ITERATION_STORY_TITLE="$CURRENT_STORY_TITLE"

  # Capture currently completed stories before iteration (for detecting newly completed ones)
  BEFORE_STORY_COMPLETED_IDS=$(jq -r '.userStories[] | select(.passes == true) | .id' "$PRD_FILE" 2>/dev/null | tr '\n' ' ')

  # --- Per-story timeout: read from prd.json or use default ---
  CURRENT_TIMEOUT=$DEFAULT_TIMEOUT
  if [ -n "$CURRENT_STORY_ID" ] && [ -f "$PRD_FILE" ]; then
    STORY_TIMEOUT_VAL=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | (.timeout // 0)' "$PRD_FILE" 2>/dev/null || echo "0")
    if [ -n "$STORY_TIMEOUT_VAL" ] && [ "$STORY_TIMEOUT_VAL" -gt 0 ] 2>/dev/null; then
      CURRENT_TIMEOUT=$STORY_TIMEOUT_VAL
    fi
  fi
  # Auto-detect scaffold/init stories and extend default timeout
  if [ "$CURRENT_TIMEOUT" -le 900 ] && [ -n "$CURRENT_STORY_TITLE" ]; then
    if echo "$CURRENT_STORY_TITLE" | grep -qiE "初始化|init|scaffold|骨架|npm install|migrate|migration|prisma|nestjs|vue|vite|webpack|esbuild|eslint|prettier"; then
      CURRENT_TIMEOUT=1800
      echo "[ralph] Detected scaffold/init story — timeout extended to ${CURRENT_TIMEOUT}s"
      _log_event "INFO" "ralph" "timeout_auto_extended" "{\"story_id\":\"$CURRENT_STORY_ID\",\"reason\":\"scaffold_detected\",\"timeout\":$CURRENT_TIMEOUT}"
    fi
  fi

  # US-FINAL always gets extended timeout
  if [ -n "$CURRENT_STORY_ID" ] && echo "$CURRENT_STORY_ID" | grep -qE '^US-FINAL'; then
    CURRENT_TIMEOUT=$LONG_TIMEOUT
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

  echo ""
  echo "==============================================================="
  echo "  Ralph Iteration $i of $MAX_ITERATIONS ($TOOL)"
  echo "  Timeout: ${CURRENT_TIMEOUT}s | Started: $(date +%H:%M:%S)"
  echo "==============================================================="

  _log_event "INFO" "ralph" "iteration_start" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"story_title\":\"$CURRENT_STORY_TITLE\",\"timeout\":$CURRENT_TIMEOUT}"

  # Write heartbeat (dual-write: fast tmp + persistent)
  echo "$i" > "$HEARTBEAT_FILE"
  echo "$i|$(date +%s)" > "$HEARTBEAT_PERSISTENT"
  _log_event "DEBUG" "system" "heartbeat" "{\"iteration\":$i}"

  # --- Story-level iteration budget ---
  handle_story_budget "$i"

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
  OVERSEER_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_run_checks "$STATE_FILE" \
    --input "{\"prd_path\":\"$PRD_FILE\"}" 2>/dev/null || echo '{"alerts":[],"alert_count":0}')
  OVERSEER_ALERT_COUNT=$(echo "$OVERSEER_CHECK" | jq '.alert_count // 0')
  if [ "$OVERSEER_ALERT_COUNT" -gt 0 ] 2>/dev/null; then
    echo "$OVERSEER_CHECK" | jq -r '.alerts[] | "  [overseer] \(.type): \(.detail)"'
    # Persist alerts to .alerts log for post-mortem analysis
    echo "$OVERSEER_CHECK" | jq -r '.alerts[] | "\(.at // "")|\(.type)|\(.target)|\(.detail)"' \
      >> "$RALPH_RUNTIME_DIR/.alerts" 2>/dev/null || true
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
      echo "$MEMORY_ALERT — system memory critically low ($(echo "$OVERSEER_CHECK" | jq -r '.alerts[] | select(.type | startswith("memory_")) | .value')MB free)" > "$RALPH_RUNTIME_DIR/.pause"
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

  # --- Idle iteration detection ---
  handle_idle_loop "$EXIT_CODE" "$ITERATION_DURATION" "$i"

  # --- Analyze exit reason ---

  # Case 1: Check completion + secondary LLM signal check
  check_completion "$i" "$ITERATION_DURATION"

  # Case 2: Timeout (exit code 124 from gtimeout/timeout)
  if [ "$EXIT_CODE" -eq 124 ]; then
    handle_timeout "$i" "$ITERATION_DURATION"
    _log_event "ERROR" "ralph" "failure_recorded" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"failure_type\":\"timeout\",\"duration_ms\":$((ITERATION_DURATION * 1000))}"
  fi

  # Case 3: Crash (non-zero exit, not timeout)
  if [ "$EXIT_CODE" -ne 0 ] && [ "$EXIT_CODE" -ne 124 ]; then
    handle_crash "$EXIT_CODE" "$i" "$ITERATION_DURATION"
    _log_event "ERROR" "ralph" "failure_recorded" "{\"iteration\":$i,\"story_id\":\"$CURRENT_STORY_ID\",\"failure_type\":\"crash\",\"exit_code\":$EXIT_CODE}"
  fi

  # Case 4: Success (exit code 0, no COMPLETE signal)
  if [ "$EXIT_CODE" -eq 0 ]; then
    # Reset counters on successful iteration
    CONSECUTIVE_TIMEOUTS=0
    CONSECUTIVE_IDENTICAL_ERROR=0
    rm -f "$LAST_ERROR_HASH_FILE"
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
        echo "  [overseer] Story $SIGNAL_STORY auto-skipped: $SIGNAL_DETAIL"
        echo "  [overseer] See .alerts log and prd.json for details"
        _log_event "WARN" "ralph" "recovery_triggered" "{\"signal_type\":\"SKIP_STORY\",\"story_id\":\"$SIGNAL_STORY\",\"reason\":\"$SIGNAL_DETAIL\"}"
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

  state_update_iteration "$STATE_FILE" "$i" "$EXIT_CODE" "$ITERATION_DURATION" "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$PENDING_IDS" "ralph-${PROJECT_NAME}" "$STORY_TIMEOUT"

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

  # --- Auto-commit newly completed stories (any exit code) ---
  if [ -f "$PRD_FILE" ] && [ -d "$PROJECT_DIR/.git" ]; then
    AFTER_STORY_COMPLETED_IDS=$(jq -r '.userStories[] | select(.passes == true) | .id' "$PRD_FILE" 2>/dev/null | tr '\n' ' ')

    for sid in $AFTER_STORY_COMPLETED_IDS; do
      # Check if this story was already completed before the iteration
      if ! echo " $BEFORE_STORY_COMPLETED_IDS " | grep -q " $sid "; then
        # Newly completed story — record in session state
        title=$(jq -r --arg sid "$sid" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "$sid")

        echo "  [git] Story $sid ($title) completed — recording and committing"
        _log_event "INFO" "ralph" "story_completed" "{\"story_id\":\"$sid\",\"story_title\":\"$title\",\"exit_code\":$EXIT_CODE}"

        state_record_story_complete "$STATE_FILE" "$sid" "$EXIT_CODE" "$ITERATION_DURATION"

        cd "$PROJECT_DIR" 2>/dev/null || true
        changed_files=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
        if [ "$changed_files" -gt 0 ]; then
          git add -A 2>/dev/null
          git commit -m "feat(${sid}): ${title}" 2>/dev/null || true
          _log_event "INFO" "ralph" "story_committed" "{\"story_id\":\"$sid\",\"files_changed\":$changed_files}"

          # --- Post-commit wiki health check (via .ralph/wiki-lint.sh) ---
          if [ -n "$WORKSPACE_ROOT" ] && [ -f "$RALPH_TEMPLATES_DIR/wiki-lint.sh" ]; then
            WIKI_OUTPUT=$(bash "$RALPH_TEMPLATES_DIR/wiki-lint.sh" "$WORKSPACE_ROOT" 2>/dev/null) || true
            WIKI_STATUS=$(echo "$WIKI_OUTPUT" | grep "^WIKI_STATUS=" | cut -d= -f2)
            WIKI_ISSUES=$(echo "$WIKI_OUTPUT" | grep "^WIKI_ISSUES=" | cut -d= -f2)
            if [ "$WIKI_STATUS" = "healthy" ]; then
              echo "  [wiki] Story $sid: healthy ($(echo "$WIKI_OUTPUT" | grep "^WIKI_PAGES=" | cut -d= -f2) pages)"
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
        fi
      fi
    done
  fi

  # --- Git diff verification: did this iteration produce real changes? ---
  handle_no_changes

  # Snapshot working tree at end of each iteration — preserves uncommitted changes
  # for recovery if the next iteration fails (timeout/crash/idle-loop).
  state_snapshot_working_tree "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$CURRENT_STORY_ID" 2>/dev/null || true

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
  CURRENT_BRANCH=$(jq -r '.branchName // empty' "$PRD_FILE" 2>/dev/null || echo "")
  if [ -n "$CURRENT_BRANCH" ]; then
    DATE=$(date +%Y-%m-%d)
    FOLDER_NAME=$(echo "$CURRENT_BRANCH" | sed 's|^feat/[0-9]*-||; s|^ralph/||')
    ARCHIVE_FOLDER="$ARCHIVE_DIR/$DATE/$FOLDER_NAME"
    if [ ! -f "$ARCHIVE_FOLDER/prd.json" ]; then
      echo "Archiving incomplete run to: $ARCHIVE_FOLDER"
      _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$ARCHIVE_FOLDER\",\"reason\":\"max_iterations\"}"
      mkdir -p "$ARCHIVE_FOLDER"
      mv "$PRD_FILE" "$ARCHIVE_FOLDER/"
      [ -f "$PROGRESS_FILE" ] && mv "$PROGRESS_FILE" "$ARCHIVE_FOLDER/"
      [ -f "$LAST_BRANCH_FILE" ] && mv "$LAST_BRANCH_FILE" "$ARCHIVE_FOLDER/"
    fi
  fi
fi

exit 1
