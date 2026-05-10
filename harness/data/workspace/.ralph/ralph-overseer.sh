#!/bin/bash
# ralph-overseer.sh — Thin bash wrapper for monitoring daemon
# Delegates detection logic to Python overseer library
# Usage: bash ralph-overseer.sh [--project-name NAME] [--check-interval SECONDS] [--auto-heal]

set -eo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Directory resolution: find templates dir with both bash scripts and Python lib
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"
export RALPH_TEMPLATES_DIR

# Source signal utilities
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"

# Parse args
PROJECT_NAME=""
CHECK_INTERVAL=30
AUTO_HEAL=false
while [[ $# -gt 0 ]]; do
  case $1 in
    --project-name|--project-name=*) PROJECT_NAME="${1#*=}"; [ "$PROJECT_NAME" = "$1" ] && { PROJECT_NAME="$2"; shift; }; shift ;;
    --check-interval|--check-interval=*) CHECK_INTERVAL="${1#*=}"; [ "$CHECK_INTERVAL" = "$1" ] && { CHECK_INTERVAL="$2"; shift; }; shift ;;
    --auto-heal) AUTO_HEAL=true; shift ;;
    *) shift ;;
  esac
done

# Auto-detect project
if [ -z "$PROJECT_NAME" ]; then
  TMUX_SESSION="${TMUX:-}"
  [ -n "$TMUX_SESSION" ] && PROJECT_NAME="${TMUX_SESSION##*ralph-}"
fi
[ -z "$PROJECT_NAME" ] && { echo "[overseer] ERROR: Cannot detect project. Use --project-name NAME."; exit 1; }

# Detect project dir
WORKSPACE_ROOT="$(dirname "$RALPH_TEMPLATES_DIR")"
if [ -n "$PROJECT_NAME" ] && [ -d "$WORKSPACE_ROOT/projects/$PROJECT_NAME" ]; then
  PROJECT_DIR="$WORKSPACE_ROOT/projects/$PROJECT_NAME"
elif [ -f "$RALPH_TEMPLATES_DIR/state/session-state.json" ]; then
  # Single-project layout: project IS the workspace
  PROJECT_DIR="$WORKSPACE_ROOT"
else
  PROJECT_DIR="$WORKSPACE_ROOT/projects/$PROJECT_NAME"
  [ -d "$PROJECT_DIR" ] || PROJECT_DIR="$WORKSPACE_ROOT"
fi

# Runtime state dir: prefer RALPH_RUNTIME_DIR, then multi-project, then single-project
if [ -n "${RALPH_RUNTIME_DIR:-}" ]; then
  RALPH_DIR="$RALPH_RUNTIME_DIR"
elif [ -d "$RALPH_TEMPLATES_DIR/projects/$PROJECT_NAME" ]; then
  RALPH_DIR="$RALPH_TEMPLATES_DIR/projects/$PROJECT_NAME"
elif [ -f "$RALPH_TEMPLATES_DIR/state/session-state.json" ]; then
  # Single-project layout: state lives directly in workspace/.ralph/
  RALPH_DIR="$RALPH_TEMPLATES_DIR"
else
  RALPH_DIR="$RALPH_TEMPLATES_DIR/projects/$PROJECT_NAME"
fi
mkdir -p "$RALPH_DIR"
STATE_FILE="$RALPH_DIR/state/session-state.json"
PRD_FILE="$RALPH_DIR/state/prd.json"
PROGRESS_FILE="$RALPH_DIR/state/progress.txt"
OVERSEER_STATUS="$RALPH_DIR/diagnostics/overseer-status.json"
OVERSEER_LOG="$RALPH_DIR/diagnostics/overseer.log"
ACTION_SIGNAL="$RALPH_DIR/state/.overseer-action"

echo "[overseer] Watching project: $PROJECT_NAME"
echo "[overseer] Check interval: ${CHECK_INTERVAL}s, auto-heal: $AUTO_HEAL"

# --- Structured logging helper ---
_log_event() {
  local level="$1" scope="$2" event="$3" event_data="${4:-null}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" log_event "" \
    --input "{\"level\":\"$level\",\"scope\":\"$scope\",\"event\":\"$event\",\"session_id\":\"overseer-${PROJECT_NAME}\",\"data\":$event_data}" \
    > /dev/null 2>&1 || true
}

log() { echo "[$(date +%H:%M:%S)] $1" | tee -a "$OVERSEER_LOG"; }

_log_event "INFO" "overseer" "overseer_start" "{\"project\":\"$PROJECT_NAME\",\"check_interval\":$CHECK_INTERVAL,\"auto_heal\":$AUTO_HEAL}"

# Init overseer status
python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_init_status "$OVERSEER_STATUS" --input \
  "{\"project\":\"$PROJECT_NAME\",\"auto_heal\":$AUTO_HEAL}" >/dev/null 2>&1

OVERSEER_START=$(date +%s)
OVERSEER_MAX_SECONDS=14400
CHECK_COUNT=0
PREV_PENDING_COUNT=0
SPIN_COUNT=0
_OVERSEER_LAST_HASH=""
MEMORY_LOW_COUNT=0
MEMORY_LOW_THRESHOLD=3  # consecutive checks below 200MB before writing .pause
MEMORY_READINGS_JSON="[]"  # Opt E: memory trend prediction

while true; do
  NOW=$(date +%s)
  ELAPSED=$((NOW - OVERSEER_START))
  if [ "$ELAPSED" -ge "$OVERSEER_MAX_SECONDS" ]; then
    log "Overseer reached max lifetime (${ELAPSED}s) — exiting"
    _log_event "INFO" "overseer" "overseer_exit" "{\"reason\":\"max_lifetime\",\"elapsed_seconds\":$ELAPSED}"
    rm -f "$ACTION_SIGNAL"; exit 0
  fi

  # --- Ralph process detection: tmux first, heartbeat fallback ---
  RALPH_ALIVE=false
  if tmux has-session -t "ralph-${PROJECT_NAME}" 2>/dev/null; then
    RALPH_ALIVE=true
  else
    # Fallback: check heartbeat file freshness (supports harness run without tmux)
    HEARTBEAT_FILE="$RALPH_DIR/state/.heartbeat"
    if [ -f "$HEARTBEAT_FILE" ]; then
      HEARTBEAT_TS=$(cat "$HEARTBEAT_FILE" | cut -d'|' -f2 2>/dev/null || echo "0")
      if [ -n "$HEARTBEAT_TS" ] && [ "$HEARTBEAT_TS" -gt 0 ] 2>/dev/null; then
        HEARTBEAT_AGE=$((NOW - HEARTBEAT_TS))
        if [ "$HEARTBEAT_AGE" -lt 300 ]; then
          RALPH_ALIVE=true
        fi
      fi
    fi
  fi

  if [ "$RALPH_ALIVE" = false ]; then
    log "Ralph session not found — waiting 60s"
    _log_event "WARN" "overseer" "ralph_session_missing" "{\"project\":\"$PROJECT_NAME\"}"
    sleep 60
    # Re-check after wait
    RALPH_ALIVE=false
    if tmux has-session -t "ralph-${PROJECT_NAME}" 2>/dev/null; then
      RALPH_ALIVE=true
    elif [ -f "$RALPH_DIR/state/.heartbeat" ]; then
      HEARTBEAT_TS=$(cat "$RALPH_DIR/state/.heartbeat" | cut -d'|' -f2 2>/dev/null || echo "0")
      if [ -n "$HEARTBEAT_TS" ] && [ "$HEARTBEAT_TS" -gt 0 ] 2>/dev/null; then
        NOW2=$(date +%s)
        HEARTBEAT_AGE=$((NOW2 - HEARTBEAT_TS))
        [ "$HEARTBEAT_AGE" -lt 300 ] && RALPH_ALIVE=true
      fi
    fi
    if [ "$RALPH_ALIVE" = false ]; then
      log "Ralph session gone — correcting state and cleaning up"
      _log_event "WARN" "overseer" "ralph_session_gone" "{\"project\":\"$PROJECT_NAME\"}"

      # --- State correction: mark session-state as crashed ---
      if [ -f "$STATE_FILE" ]; then
        state_mark_session_status "$STATE_FILE" "crashed"
        log "  State corrected: status → crashed"
        _log_event "INFO" "overseer" "state_corrected" "{\"project\":\"$PROJECT_NAME\",\"new_status\":\"crashed\"}"
      fi

      # --- Kill orphan processes ---
      if [ -f "$RALPH_DIR/state/.ralph-shell.pid" ]; then
        ORPHAN_SHELL=$(cat "$RALPH_DIR/state/.ralph-shell.pid" 2>/dev/null || echo "")
        if [ -n "$ORPHAN_SHELL" ] && kill -0 "$ORPHAN_SHELL" 2>/dev/null; then
          log "  Killing orphan shell (PID: $ORPHAN_SHELL) and its children"
          pkill -P "$ORPHAN_SHELL" 2>/dev/null || true
          kill "$ORPHAN_SHELL" 2>/dev/null || true
          _log_event "INFO" "overseer" "orphan_killed" "{\"shell_pid\":$ORPHAN_SHELL}"
        fi
        rm -f "$RALPH_DIR/state/.ralph-shell.pid"
      fi

      rm -f "$ACTION_SIGNAL"
      exit 0
    fi
    log "Ralph session restored"
    _log_event "INFO" "overseer" "ralph_session_restored" "{\"project\":\"$PROJECT_NAME\"}"
  fi

  if [ ! -f "$STATE_FILE" ]; then sleep "$CHECK_INTERVAL"; continue; fi

  # --- Run detectors via Python ---

  ITERATION_ALERTS=0

  # Stuck story
  alert=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_detect_stuck_story "$STATE_FILE" \
    --input "{\"prd_path\":\"$PRD_FILE\"}" 2>/dev/null)
  if [ "$alert" != "null" ] && [ -n "$alert" ]; then
    log "  ALERT: $alert"
    alert_type=$(echo "$alert" | python3 -c "import sys,json; print(json.load(sys.stdin).get('type','unknown'))" 2>/dev/null || echo "unknown")
    alert_target=$(echo "$alert" | python3 -c "import sys,json; print(json.load(sys.stdin).get('target',''))" 2>/dev/null || echo "")
    _log_event "WARN" "overseer" "stuck_story_alert" "{\"alert_type\":\"$alert_type\",\"target\":\"$alert_target\"}"
    ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
  fi

  # Spinning
  _OVERSEER_CUR_HASH=""
  if [ -d "$PROJECT_DIR/.git" ]; then
    _OVERSEER_CUR_HASH=$(cd "$PROJECT_DIR" && git rev-parse HEAD 2>/dev/null || echo "")
  fi
  spin_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_detect_spinning "$STATE_FILE" \
    --input "{\"prev_pending_count\":$PREV_PENDING_COUNT,\"spin_count\":$SPIN_COUNT,\"prev_head_hash\":\"$_OVERSEER_LAST_HASH\",\"current_head_hash\":\"$_OVERSEER_CUR_HASH\"}" 2>/dev/null)
  _OVERSEER_LAST_HASH="$_OVERSEER_CUR_HASH"
  if [ -n "$spin_result" ]; then
    SPIN_COUNT=$(echo "$spin_result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('spin_count',0))" 2>/dev/null || echo "$SPIN_COUNT")
    spin_alert=$(echo "$spin_result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('alert'))" 2>/dev/null || echo "null")
    if [ "$spin_alert" != "null" ] && [ -n "$spin_alert" ]; then
      log "  ALERT: Spinning detected (count: $SPIN_COUNT)"
      _log_event "WARN" "overseer" "spinning_alert" "{\"spin_count\":$SPIN_COUNT}"
      ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
      # Auto-heal: if spinning persists, skip the current story
      # Dynamic threshold: scale to iteration timeout so normal long-running
      # iterations aren't misclassified as spinning. Default: timeout * 1.5 / interval
      _SPIN_BASE="${RALPH_OVERSEER_SPIN_SKIP:-0}"
      if [ "$_SPIN_BASE" -eq 0 ] 2>/dev/null; then
        _CUR_TIMEOUT=$(jq -r '.currentStory.timeoutSeconds // 1200' "$STATE_FILE" 2>/dev/null || echo 1200)
        _SPIN_BASE=$(( (_CUR_TIMEOUT * 3 / 2) / CHECK_INTERVAL))
        [ "$_SPIN_BASE" -lt 40 ] && _SPIN_BASE=40
      fi
      if [ "$AUTO_HEAL" = true ] && [ "$SPIN_COUNT" -ge "$_SPIN_BASE" ] 2>/dev/null; then
        spin_story_id=$(jq -r '.currentStory.id // ""' "$STATE_FILE" 2>/dev/null || echo "")
        if [ -n "$spin_story_id" ]; then
          _ralph_write_signal "$ACTION_SIGNAL" "SKIP_STORY|$spin_story_id|Spinning detected ($SPIN_COUNT consecutive checks)"
          log "  AUTO: Story $spin_story_id spinning for $SPIN_COUNT checks → recommending skip"
          _log_event "WARN" "overseer" "auto_heal_spinning_skip" "{\"story_id\":\"$spin_story_id\",\"spin_count\":$SPIN_COUNT}"
          ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
        fi
      fi
    fi
  fi

  # Timeout escalation / skip
  alert=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_detect_timeout_escalation "$STATE_FILE" 2>/dev/null)
  if [ "$alert" != "null" ] && [ -n "$alert" ] && [ "$AUTO_HEAL" = true ]; then
    alert_type=$(echo "$alert" | python3 -c "import sys,json; print(json.load(sys.stdin).get('type',''))" 2>/dev/null || echo "")
    story_id=$(echo "$alert" | python3 -c "import sys,json; print(json.load(sys.stdin).get('target',''))" 2>/dev/null)

    if [ "$alert_type" = "timeout_skip" ] && [ -n "$story_id" ]; then
      # 2nd+ timeout on same story — skip it instead of extending timeout again
      _ralph_write_signal "$ACTION_SIGNAL" "SKIP_STORY|$story_id|Timed out multiple times"
      log "  AUTO: Story $story_id timed out repeatedly → recommending skip"
      _log_event "WARN" "overseer" "auto_heal_timeout_skip" "{\"story_id\":\"$story_id\",\"action\":\"skip\"}"
      ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
    elif [ -n "$story_id" ]; then
      # 1st timeout — extend timeout by 50%
      new_timeout=$(echo "$alert" | python3 -c "import sys,json; print(json.load(sys.stdin).get('value','900'))" 2>/dev/null)
      if [ -n "$new_timeout" ]; then
        _ralph_write_signal "$ACTION_SIGNAL" "TIMEOUT_OVERRIDE|$story_id|$new_timeout"
        log "  AUTO: Timeout override for $story_id → ${new_timeout}s"
        _log_event "INFO" "overseer" "auto_heal_timeout" "{\"story_id\":\"$story_id\",\"new_timeout\":$new_timeout}"
        ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
      fi
    fi
  fi

  # Memory pressure
  mem_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_detect_memory_pressure 2>/dev/null || echo '{"free_mb":-1}')
  FREE_MB=$(echo "$mem_result" | python3 -c "import sys,json; print(json.load(sys.stdin).get('free_mb',-1))" 2>/dev/null || echo "-1")

  # --- Opt E: Proactive memory trend prediction ---
  if [ "${RALPH_PROACTIVE_PREDICTION:-true}" = "true" ] && [ "$FREE_MB" != "-1" ] && [ -n "$FREE_MB" ]; then
    _NOW_ISO=$(date -u +%Y-%m-%dT%H:%M:%S)
    MEMORY_READINGS_JSON=$(echo "$MEMORY_READINGS_JSON" | jq --arg ts "$_NOW_ISO" --argjson mb "$FREE_MB" '. + [{"ts": $ts, "free_mb": $mb}] | .[-10:]')

    if [ "$((CHECK_COUNT % 5))" -eq 0 ]; then
      _MEM_PREDICT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_predict_memory /dev/null \
        --input "{\"readings\":$MEMORY_READINGS_JSON}" 2>/dev/null || echo '{"trend":"stable","minutes_to_threshold":9999}')
      _MEM_TREND=$(echo "$_MEM_PREDICT" | jq -r '.trend // "stable"')
      _MEM_TTT=$(echo "$_MEM_PREDICT" | jq -r '.minutes_to_threshold // 9999')
      if [ "$_MEM_TREND" = "falling" ] && [ "$_MEM_TTT" != "null" ]; then
        _MEM_TTT_INT=$(echo "$_MEM_TTT" | awk '{printf "%d", $1}')
        if [ "$_MEM_TTT_INT" -lt 5 ] 2>/dev/null && [ "$AUTO_HEAL" = true ]; then
          log "  PREDICT: Memory exhaustion in ~${_MEM_TTT_INT}min — proactive cleanup"
          _log_event "WARN" "overseer" "proactive_memory_cleanup" "{\"minutes_to_threshold\":$_MEM_TTT_INT,\"free_mb\":$FREE_MB}"
          rm -rf "$PROJECT_DIR/backend/dist" "$PROJECT_DIR/frontend/.vite" "$PROJECT_DIR/frontend/dist" 2>/dev/null || true
          MEMORY_READINGS_JSON="[]"
        fi
      fi
    fi
  fi

  if [ "$FREE_MB" != "-1" ] && [ -n "$FREE_MB" ] && [ "$AUTO_HEAL" = true ]; then
    if [ "$FREE_MB" -lt 100 ] 2>/dev/null; then
      log "  AUTO: Emergency memory cleanup (${FREE_MB}MB free)"
      _log_event "WARN" "overseer" "auto_heal_memory" "{\"free_mb\":$FREE_MB,\"action\":\"emergency_cleanup\"}"
      rm -rf "$PROJECT_DIR/backend/dist" "$PROJECT_DIR/frontend/.vite" "$PROJECT_DIR/frontend/dist" 2>/dev/null || true
      MEMORY_LOW_COUNT=$((MEMORY_LOW_COUNT + 1))
      ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
    elif [ "$FREE_MB" -lt 200 ] 2>/dev/null; then
      log "  WARN: Memory critically low: ${FREE_MB}MB"
      _log_event "WARN" "overseer" "memory_low" "{\"free_mb\":$FREE_MB}"
      rm -rf "$PROJECT_DIR/backend/dist" "$PROJECT_DIR/frontend/.vite" 2>/dev/null || true
      MEMORY_LOW_COUNT=$((MEMORY_LOW_COUNT + 1))
      ITERATION_ALERTS=$((ITERATION_ALERTS + 1))
    else
      MEMORY_LOW_COUNT=0
    fi

    # Sustained memory pressure: write .pause after threshold consecutive low checks
    if [ "$MEMORY_LOW_COUNT" -ge "$MEMORY_LOW_THRESHOLD" ] 2>/dev/null; then
      if [ ! -f "$RALPH_DIR/state/.pause" ]; then
        echo "memory_pressure — system memory critically low (${FREE_MB}MB free, sustained ${MEMORY_LOW_COUNT} checks)" > "$RALPH_DIR/state/.pause"
        log "  AUTO: Wrote .pause marker (sustained low memory)"
        _log_event "WARN" "overseer" "pause_marker_set" "{\"reason\":\"sustained_memory_pressure\",\"free_mb\":$FREE_MB,\"consecutive_checks\":$MEMORY_LOW_COUNT}"
      fi
    fi
  fi

  # Update pending count for next spin check
  PREV_PENDING_COUNT=$(jq '.pendingStories | length' "$STATE_FILE" 2>/dev/null || echo "0")

  # Periodic status dump
  CHECK_COUNT=$((CHECK_COUNT + 1))
  if [ "$((CHECK_COUNT % 5))" -eq 0 ]; then
    status=$(jq -r '.session.status // "?"' "$STATE_FILE" 2>/dev/null)
    iter=$(jq -r '.session.currentIteration // 0' "$STATE_FILE" 2>/dev/null)
    story=$(jq -r '.currentStory.id // "none"' "$STATE_FILE" 2>/dev/null)
    log "Status: $status | Iteration: $iter | Story: $story | Mem: ${FREE_MB}MB"
    _log_event "DEBUG" "overseer" "status_dump" "{\"status\":\"$status\",\"iteration\":$iter,\"story\":\"$story\",\"free_mb\":$FREE_MB,\"check_count\":$CHECK_COUNT}"
  fi

  # Refresh overseer-status.json so external monitors see live health
  _free_arg="null"; [ "$FREE_MB" != "-1" ] && [ -n "$FREE_MB" ] && _free_arg="$FREE_MB"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_update_status "$OVERSEER_STATUS" --input \
    "{\"spin_count\":$SPIN_COUNT,\"memory_free_mb\":$_free_arg,\"alert_count\":$ITERATION_ALERTS,\"check_count\":$CHECK_COUNT}" \
    > /dev/null 2>&1 || true

  sleep "$CHECK_INTERVAL"
done
