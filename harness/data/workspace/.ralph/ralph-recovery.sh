#!/bin/bash
# ralph-recovery.sh — Thin wrapper delegating to Python recovery engine
# Usage: bash ralph-recovery.sh "$SCRIPT_DIR" "$PROJECT_DIR"

set -e

SCRIPT_DIR="${1:?Usage: ralph-recovery.sh <runtime_dir> <project_dir>}"
PROJECT_DIR="${2:?Usage: ralph-recovery.sh <runtime_dir> <project_dir>}"

# --- Directory resolution: find templates dir with both bash scripts and Python lib ---
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"
export RALPH_TEMPLATES_DIR

# --- Logging helper ---
_log_event() {
  local level="$1" scope="$2" event="$3" event_data="${4:-null}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" log_event "" \
    --input "{\"level\":\"$level\",\"scope\":\"$scope\",\"event\":\"$event\",\"session_id\":\"${SESSION_ID:-recovery}\",\"data\":$event_data}" \
    > /dev/null 2>&1 || true
}

FAILURE_FILE="$SCRIPT_DIR/diagnostics/failure-snapshot.json"
STATE_FILE="$SCRIPT_DIR/state/session-state.json"

# Pre-flight
if [ ! -f "$FAILURE_FILE" ]; then
  echo "[recovery] No diagnostics/failure-snapshot.json — nothing to recover"; echo "no_failure"; exit 0
fi
if [ ! -f "$STATE_FILE" ]; then
  echo "[recovery] No state/session-state.json — cannot recover"
  _log_event "ERROR" "ralph" "recovery_failed" "{\"reason\":\"no_session_state\"}"
  exit 1
fi

# Read attempt number for logging
STORY_ID=$(jq -r '.storyId // ""' "$FAILURE_FILE")
ATTEMPT=$(jq -r '.attemptNumber // 1' "$FAILURE_FILE")
FAILURE_TYPE=$(jq -r '.failureType // "unknown"' "$FAILURE_FILE")
echo "[recovery] Diagnosing: $FAILURE_TYPE (story $STORY_ID, attempt $ATTEMPT)"
_log_event "INFO" "ralph" "recovery_start" "{\"story_id\":\"$STORY_ID\",\"attempt\":$ATTEMPT,\"failure_type\":\"$FAILURE_TYPE\"}"

# Delegate to Python
result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" handle_recovery "$FAILURE_FILE" --input \
  "{\"state_path\":\"$STATE_FILE\",\"project_dir\":\"$PROJECT_DIR\",\"ralph_dir\":\"$SCRIPT_DIR\",\"progress_path\":\"$SCRIPT_DIR/state/progress.txt\"}")

_log_event "INFO" "ralph" "recovery_end" "{\"story_id\":\"$STORY_ID\",\"result\":$(echo "$result" | jq -Rs .)}"

echo "$result"
exit 0
