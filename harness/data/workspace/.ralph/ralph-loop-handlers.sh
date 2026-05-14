#!/bin/bash
# ralph-loop-handlers.sh — Failure handlers for ralph.sh main loop
# Sourced by ralph.sh. Requires: ralph-state.sh already sourced.
#
# Env vars consumed (set by ralph.sh):
#   RALPH_RUNTIME_DIR, RALPH_TEMPLATES_DIR, PROJECT_DIR
#   PRD_FILE, PROGRESS_FILE, STATE_FILE, HEARTBEAT_FILE
#   CURRENT_STORY_ID, CURRENT_STORY_TITLE
#   MAX_CONSECUTIVE_IDLE, MAX_CONSECUTIVE_TIMEOUTS, MAX_CONSECUTIVE_NO_CHANGES
#   MAX_CONSECUTIVE_IDENTICAL_ERROR, COUNTERS_JSON (JSON counter state)
#
# Vars mutated:
#   COUNTERS_JSON, CONSECUTIVE_TIMEOUTS, CONSECUTIVE_NO_CHANGES, CURRENT_STORY_ID, CURRENT_STORY_TITLE

# ---------------------------------------------------------------------------
# _write_diagnostic_dump — rich post-mortem capture for timeouts and crashes
# Why: $OUTPUT alone is unreliable. timeout(SIGTERM) leaves stdout buffer
# unflushed; crashes often only emit a stderr line. We need tmux pane +
# progress.txt + failureHistory + pstree + memory to reconstruct context.
# Args: $1=dump_file $2=event_type (timeout|crash) $3=iteration $4=exit_code
# ---------------------------------------------------------------------------
_write_diagnostic_dump() {
  local dump_file="$1" event_type="$2" iter="$3" exit_code="$4"
  local session_name="ralph-${PROJECT_NAME:-unknown}"

  {
    echo "=== HEADER ==="
    echo "event:        $event_type"
    echo "iteration:    $iter"
    echo "exit_code:    $exit_code"
    echo "story_id:     ${CURRENT_STORY_ID:-unknown}"
    echo "story_title:  ${CURRENT_STORY_TITLE:-unknown}"
    echo "timeout:      ${CURRENT_TIMEOUT:-?}s"
    echo "captured_at:  $(date -u +%Y-%m-%dT%H:%M:%S+08:00)"
    echo

    echo "=== TMUX PANE (last 2000 lines of ralph window) ==="
    if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$session_name" 2>/dev/null; then
      tmux capture-pane -p -t "$session_name" -S -2000 2>/dev/null \
        || echo "(capture-pane failed)"
    else
      echo "(no tmux session: $session_name)"
    fi
    echo

    echo "=== CLAUDE OUTPUT (\$OUTPUT — may be empty if SIGTERM'd before stdout flush) ==="
    if [ -n "$OUTPUT" ]; then
      printf '%s\n' "$OUTPUT"
    else
      echo "(empty — process likely killed before stdout buffer flushed)"
    fi
    echo

    echo "=== PROGRESS TAIL (last 50 lines of progress.txt) ==="
    if [ -f "$PROGRESS_FILE" ]; then
      tail -50 "$PROGRESS_FILE" 2>/dev/null || echo "(read failed)"
    else
      echo "(no progress file)"
    fi
    echo

    echo "=== SESSION STATE (last 5 failureHistory entries) ==="
    if [ -f "$STATE_FILE" ]; then
      jq '.failureHistory[-5:] // []' "$STATE_FILE" 2>/dev/null \
        || echo "(jq failed)"
    else
      echo "(no state file)"
    fi
    echo

    echo "=== PROCESS TREE (claude/ralph/tmux) ==="
    ps -ef 2>/dev/null | grep -iE 'claude|ralph|tmux' | grep -v grep \
      | head -30 || echo "(ps failed)"
    echo

    echo "=== MEMORY ==="
    if command -v vm_stat >/dev/null 2>&1; then
      vm_stat 2>/dev/null | head -10
    elif [ -r /proc/meminfo ]; then
      head -5 /proc/meminfo 2>/dev/null
    else
      echo "(no memory tool available)"
    fi
    echo

    echo "=== DISK (project dir) ==="
    df -h "${PROJECT_DIR:-.}" 2>/dev/null | head -2 || echo "(df failed)"
  } > "$dump_file" 2>&1
}

# ---------------------------------------------------------------------------
# handle_idle_loop — called each iteration to track and respond to idle spins
# Args: $1=EXIT_CODE $2=ITERATION_DURATION $3=ITERATION_NUM
# Returns: 0 normally; exits 0 if no more stories after recovery
# ---------------------------------------------------------------------------
handle_idle_loop() {
  local exit_code="$1" duration="$2" iter="$3"
  local idle_threshold=60

  # Delegate counter update to Python IPC
  local idle_result
  idle_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_update_counter_idle /dev/null \
    --input "{\"counters\":$COUNTERS_JSON,\"exit_code\":$exit_code,\"duration\":$duration,\"idle_threshold\":$idle_threshold,\"max_consecutive\":$MAX_CONSECUTIVE_IDLE}" 2>/dev/null || echo "$COUNTERS_JSON")
  COUNTERS_JSON=$(echo "$idle_result" | jq 'del(.should_recover)')

  local should_recover
  should_recover=$(echo "$idle_result" | jq -r '.should_recover // false')
  [ "$should_recover" != "true" ] && return 0

  echo ""
  echo "WARNING: $MAX_CONSECUTIVE_IDLE consecutive idle iterations (<${idle_threshold}s each)"
  echo "  → Auto-recovery: snapshot + restart with simplified approach"
  _log_event "WARN" "ralph" "idle_loop_detected" "{\"consecutive_idle\":$MAX_CONSECUTIVE_IDLE,\"threshold\":$idle_threshold,\"story_id\":\"$CURRENT_STORY_ID\"}"

  # --- Self-healing: repair state before idle-loop recovery ---
  if [ -d "$RALPH_RUNTIME_DIR" ]; then
    SELF_HEAL_RESULT=$(state_self_heal "$RALPH_RUNTIME_DIR" 2>/dev/null || echo '{"healed":0,"findings":[]}')
    SELF_HEAL_COUNT=$(echo "$SELF_HEAL_RESULT" | jq -r '.healed // 0')
    if [ "$SELF_HEAL_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [self-heal] Repaired $SELF_HEAL_COUNT issue(s) before idle recovery"
      _log_event "INFO" "ralph" "self_heal_idle" "{\"healed\":$SELF_HEAL_COUNT,\"consecutive_idle\":$MAX_CONSECUTIVE_IDLE}" 2>/dev/null || true
    fi
  fi

  state_snapshot_working_tree "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$CURRENT_STORY_ID" 2>/dev/null || true

  state_record_failure "$RALPH_RUNTIME_DIR/diagnostics/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" 0 0 "$duration" "$OUTPUT" "$PROGRESS_FILE" "idle_loop"

  if [ -d "$PROJECT_DIR" ]; then
    cd "$PROJECT_DIR" 2>/dev/null || true
    local changed
    changed=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
    if [ "$changed" -gt 0 ]; then
      echo "  [idle-loop] Force committing $changed changed files to preserve work"
      git add -A 2>/dev/null
      git commit -m "task: $CURRENT_STORY_ID partial progress — idle loop recovery, $(date +%Y-%m-%d)" 2>/dev/null || true
    fi
  fi

  bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$RALPH_RUNTIME_DIR" "$PROJECT_DIR"
  COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_idle = 0')
  echo "  [idle-loop] Recovery applied — next iteration will use simplified approach"
}

# ---------------------------------------------------------------------------
# handle_timeout — called when EXIT_CODE=124
# Args: $1=ITERATION_NUM $2=ITERATION_DURATION
# Returns: skips stuck story (instead of exiting) when consecutive limit reached
# ---------------------------------------------------------------------------
handle_timeout() {
  local iter="$1" duration="$2"

  # Delegate counter update to Python IPC
  local timeout_result
  timeout_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_update_counter_timeout /dev/null \
    --input "{\"counters\":$COUNTERS_JSON,\"max_consecutive\":$MAX_CONSECUTIVE_TIMEOUTS,\"duration\":${2:-0}}" 2>/dev/null || echo "$COUNTERS_JSON")
  COUNTERS_JSON=$(echo "$timeout_result" | jq 'del(.should_halt)')
  CONSECUTIVE_TIMEOUTS=$(echo "$COUNTERS_JSON" | jq -r '.consecutive_timeouts // 0')

  echo ""
  echo "WARNING: Iteration $iter TIMED OUT after ${CURRENT_TIMEOUT}s (consecutive: $CONSECUTIVE_TIMEOUTS)"
  _log_event "WARN" "ralph" "timeout_detected" "{\"iteration\":$iter,\"timeout\":$CURRENT_TIMEOUT,\"consecutive_timeouts\":$CONSECUTIVE_TIMEOUTS,\"story_id\":\"$CURRENT_STORY_ID\"}"

  # --- Self-healing: repair state before recovery ---
  if [ -d "$RALPH_RUNTIME_DIR" ]; then
    SELF_HEAL_RESULT=$(state_self_heal "$RALPH_RUNTIME_DIR" 2>/dev/null || echo '{"healed":0,"findings":[]}')
    SELF_HEAL_COUNT=$(echo "$SELF_HEAL_RESULT" | jq -r '.healed // 0')
    if [ "$SELF_HEAL_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [self-heal] Repaired $SELF_HEAL_COUNT issue(s) after timeout"
      _log_event "INFO" "ralph" "self_heal_timeout" "{\"healed\":$SELF_HEAL_COUNT,\"iteration\":$iter}" 2>/dev/null || true
    fi
  fi

  # --- Adaptive timeout: double on repeat timeouts (cap at 4x original) ---
  local original_timeout="${STORY_TIMEOUT:-900}"
  if [ "$CONSECUTIVE_TIMEOUTS" -ge 2 ]; then
    local new_timeout=$((CURRENT_TIMEOUT * 2))
    local max_timeout=$((original_timeout * 4))
    if [ "$new_timeout" -gt "$max_timeout" ]; then
      new_timeout=$max_timeout
    fi
    if [ "$new_timeout" -gt "$CURRENT_TIMEOUT" ]; then
      echo "  [adaptive] Timeout doubled: ${CURRENT_TIMEOUT}s → ${new_timeout}s (consecutive: $CONSECUTIVE_TIMEOUTS)"
      CURRENT_TIMEOUT=$new_timeout
      set_timeout_override "$RALPH_RUNTIME_DIR/diagnostics/recovery-config.json" "$CURRENT_STORY_ID" "$new_timeout"
      _log_event "INFO" "ralph" "timeout_adapted" "{\"old\":$((CURRENT_TIMEOUT / 2)),\"new\":$CURRENT_TIMEOUT,\"consecutive\":$CONSECUTIVE_TIMEOUTS,\"story_id\":\"$CURRENT_STORY_ID\"}" 2>/dev/null || true
    fi
  fi

  local should_halt
  should_halt=$(echo "$timeout_result" | jq -r '.should_halt // false')
  # Use MAX_STORY_ATTEMPTS (per-story) if set, otherwise fall back to MAX_CONSECUTIVE_TIMEOUTS
  local max_attempts="${MAX_STORY_ATTEMPTS:-$MAX_CONSECUTIVE_TIMEOUTS}"
  if [ "$should_halt" = "true" ]; then
    # SKIP the stuck story instead of killing the entire process.
    # The story is clearly too large or broken — retrying wastes time.
    # Other stories in this phase may still be completable.
    echo "WARNING: $max_attempts consecutive timeouts on story $CURRENT_STORY_ID"
    echo "  → Skipping stuck story and advancing to next one"
    _log_event "WARN" "ralph" "story_skipped_timeout" "{\"consecutive_timeouts\":$CONSECUTIVE_TIMEOUTS,\"max_allowed\":$max_attempts,\"story_id\":\"$CURRENT_STORY_ID\"}"

    # Mark story as skipped in prd.json (delegated to Python)
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" signal_skip_story "$STATE_FILE" \
      --input "{\"story_id\":\"$CURRENT_STORY_ID\",\"reason\":\"Timed out $CONSECUTIVE_TIMEOUTS consecutive times\",\"prd_path\":\"$PRD_FILE\"}" \
      > /dev/null 2>&1 || echo "  [warn] signal_skip_story failed for $CURRENT_STORY_ID"

    # Reset counters so the next story starts fresh
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0 | .consecutive_idle = 0 | .consecutive_no_changes = 0 | .consecutive_identical_error = 0')
    rm -f "$LAST_ERROR_HASH_FILE"

    # Run recovery to clean up any partial state
    bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" 2>/dev/null || true

    # Pick up next pending story
    CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
    CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title // ""' "$PRD_FILE" 2>/dev/null || echo "")

    if [ -z "$CURRENT_STORY_ID" ]; then
      echo "No more stories after skip — exiting"
      state_mark_session_status "$STATE_FILE" "complete"
      rm -f "$HEARTBEAT_FILE"
      exit 0
    fi

    echo "  → Next story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"
    return 0
  fi

  local dump_dir="$RALPH_RUNTIME_DIR/diagnostics/timeout-dumps"
  mkdir -p "$dump_dir"
  local dump_file="$dump_dir/iteration-${iter}-$(date +%Y%m%d-%H%M%S).log"
  _write_diagnostic_dump "$dump_file" "timeout" "$iter" 124
  local dump_size
  dump_size=$(wc -c < "$dump_file" 2>/dev/null | tr -d ' ' || echo "?")
  echo "  [timeout] Diagnostic dump → $dump_file (${dump_size} bytes)"

  {
    echo "  ⏱ TIMEOUT — iteration $iter exceeded ${CURRENT_TIMEOUT}s limit"
    echo "  Consecutive timeouts: $CONSECUTIVE_TIMEOUTS/$MAX_CONSECUTIVE_TIMEOUTS"
    echo "  Last progress context:"
    grep -v "^#\|^---\|^$" "$PROGRESS_FILE" 2>/dev/null | tail -3 || echo "(no prior progress)"
    echo "---"
  } >> "$PROGRESS_FILE"

  CURRENT_STORY_ID=$(jq -r '[.userStories[] | select(.passes == false)] | first | .id // ""' "$PRD_FILE" 2>/dev/null || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '[.userStories[] | select(.id == $sid)] | first | .title // ""' "$PRD_FILE" 2>/dev/null || echo "")

  state_record_failure "$RALPH_RUNTIME_DIR/diagnostics/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" 124 "$CURRENT_TIMEOUT" "$duration" "$OUTPUT" "$PROGRESS_FILE"
  echo "  [timeout] Story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"
}

# ---------------------------------------------------------------------------
# handle_crash — called when EXIT_CODE != 0 and != 124
# Args: $1=EXIT_CODE $2=ITERATION_NUM $3=ITERATION_DURATION
# ---------------------------------------------------------------------------
handle_crash() {
  local exit_code="$1" iter="$2" duration="$3"

  # --- API Error backoff: detect transient server errors ---
  local is_api_error=false
  if echo "$OUTPUT" | grep -qiE 'API Error.*server had an error|overloaded.*please retry|529|503.*overloaded'; then
    is_api_error=true
    local api_err_count
    api_err_count=$(echo "$COUNTERS_JSON" | jq -r '.consecutive_api_errors // 0')
    api_err_count=$((api_err_count + 1))
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq --arg c "$api_err_count" '.consecutive_api_errors = ($c | tonumber)')

    echo ""
    echo "WARNING: API server error detected (consecutive: $api_err_count)"
    _log_event "WARN" "ralph" "api_error" "{\"iteration\":$iter,\"consecutive\":$api_err_count}"

    if [ "$api_err_count" -ge 3 ]; then
      echo "  → 3+ consecutive API errors — sleeping 120s before retry"
      _log_event "INFO" "ralph" "api_error_backoff" "{\"sleep_seconds\":120}"
      sleep 120
      COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_api_errors = 0')
      return 0
    elif [ "$api_err_count" -ge 2 ]; then
      echo "  → 2 consecutive API errors — sleeping 60s"
      _log_event "INFO" "ralph" "api_error_backoff" "{\"sleep_seconds\":60}"
      sleep 60
      return 0
    fi
    echo "  → First API error — retrying immediately"
    return 0
  fi

  echo ""
  echo "CRITICAL: Iteration $iter crashed with exit code $exit_code"
  _log_event "ERROR" "ralph" "crash_detected" "{\"iteration\":$iter,\"exit_code\":$exit_code,\"story_id\":\"$CURRENT_STORY_ID\",\"duration\":$duration}"
  echo "Last 20 lines of output:"
  echo "$OUTPUT" | tail -20
  echo "Possible causes: OOM kill, network error, permission denied, missing binary"

  # --- Self-healing: repair state after crash ---
  if [ -d "$RALPH_RUNTIME_DIR" ]; then
    SELF_HEAL_RESULT=$(state_self_heal "$RALPH_RUNTIME_DIR" 2>/dev/null || echo '{"healed":0,"findings":[]}')
    SELF_HEAL_COUNT=$(echo "$SELF_HEAL_RESULT" | jq -r '.healed // 0')
    if [ "$SELF_HEAL_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [self-heal] Repaired $SELF_HEAL_COUNT issue(s) after crash"
      _log_event "INFO" "ralph" "self_heal_crash" "{\"healed\":$SELF_HEAL_COUNT,\"iteration\":$iter,\"exit_code\":$exit_code}" 2>/dev/null || true
    fi
  fi

  local dump_dir="$RALPH_RUNTIME_DIR/diagnostics/crash-dumps"
  mkdir -p "$dump_dir"
  local dump_file="$dump_dir/iteration-${iter}-$(date +%Y%m%d-%H%M%S).log"
  _write_diagnostic_dump "$dump_file" "crash" "$iter" "$exit_code"
  local dump_size
  dump_size=$(wc -c < "$dump_file" 2>/dev/null | tr -d ' ' || echo "?")
  echo "  [crash] Diagnostic dump → $dump_file (${dump_size} bytes)"

  {
    echo "  💥 CRASH — iteration $iter exited with code $exit_code"
    echo "  Last output lines:"
    echo "$OUTPUT" | tail -10
    echo "---"
  } >> "$PROGRESS_FILE"

  CURRENT_STORY_ID=$(jq -r '[.userStories[] | select(.passes == false)] | first | .id // ""' "$PRD_FILE" 2>/dev/null || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '[.userStories[] | select(.id == $sid)] | first | .title // ""' "$PRD_FILE" 2>/dev/null || echo "")

  state_record_failure "$RALPH_RUNTIME_DIR/diagnostics/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" "$exit_code" "$CURRENT_TIMEOUT" "$duration" "$OUTPUT" "$PROGRESS_FILE"
  echo "  [crash] Story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"

  # Delegate counter update to Python IPC (reset timeout counter)
  COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0')

  # --- Death-loop detection (via Python IPC) ---
  local death_loop_result
  death_loop_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" iteration_check_death_loop /dev/null \
    --input "{\"exit_code\":$exit_code,\"output\":$(printf '%s' "$OUTPUT" | jq -Rs .),\"last_error_hash_file\":\"$LAST_ERROR_HASH_FILE\",\"max_consecutive\":$MAX_CONSECUTIVE_IDENTICAL_ERROR}" 2>/dev/null || echo '{"is_death_loop":false,"consecutive_identical":1,"error_signature":""}')
  local is_death_loop consecutive_identical error_sig
  is_death_loop=$(echo "$death_loop_result" | jq -r '.is_death_loop // false')
  consecutive_identical=$(echo "$death_loop_result" | jq -r '.consecutive_identical // 1')
  error_sig=$(echo "$death_loop_result" | jq -r '.error_signature // ""')

  # Update counter in COUNTERS_JSON: increment when signatures match, reset otherwise
  if [ "$is_death_loop" = "true" ] || [ "$consecutive_identical" -gt 1 ]; then
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_identical_error = (.consecutive_identical_error // 0) + 1')
  else
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_identical_error = 1')
  fi

  CONSECUTIVE_IDENTICAL_ERROR=$(echo "$COUNTERS_JSON" | jq -r '.consecutive_identical_error // 0')
  if [ "$CONSECUTIVE_IDENTICAL_ERROR" -ge "$MAX_CONSECUTIVE_IDENTICAL_ERROR" ]; then
    echo ""
    echo "CRITICAL: $CONSECUTIVE_IDENTICAL_ERROR iterations crashed with identical error signature — death-loop detected"
    echo "  Error signature: $error_sig"
    echo "  Last 3 non-empty output lines:"
    echo "$OUTPUT" | grep -v '^$' | tail -3 | sed 's/^/    /'
    echo "  This is the failure mode that consumed 12+ iterations in real runs (e.g., git from wrong cwd)."
    echo "  Halting before more iterations are wasted. Inspect crash dumps in $RALPH_RUNTIME_DIR/diagnostics/crash-dumps/"
    _log_event "CRITICAL" "ralph" "death_loop_detected" \
      "{\"consecutive_identical\":$CONSECUTIVE_IDENTICAL_ERROR,\"max_allowed\":$MAX_CONSECUTIVE_IDENTICAL_ERROR,\"error_sig\":\"$error_sig\",\"exit_code\":$exit_code,\"story_id\":\"$CURRENT_STORY_ID\"}"
    state_mark_session_status "$STATE_FILE" "stopped_death_loop"
    rm -f "$HEARTBEAT_FILE"
    exit 1
  fi

  # --- Error experience crystallization (auto-learn from repeated failures) ---
  if [ "$CONSECUTIVE_IDENTICAL_ERROR" -ge 2 ]; then
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" crystallize_experience /dev/null \
      --input "{\"state_dir\":\"$RALPH_RUNTIME_DIR\",\"error_signature\":\"$error_sig\",\"failure_type\":\"crash\",\"story_context\":\"$CURRENT_STORY_ID: $CURRENT_STORY_TITLE\",\"wiki_dir\":\"${PROJECT_DIR:+$PROJECT_DIR/wiki}\"}" \
      > /dev/null 2>&1 || true
  fi

  # --- Opt A: Record recovery outcome (wasted) on crash after recovery ---
  if [ "${RALPH_RECOVERY_TRACKING:-true}" = "true" ]; then
    _REC_FILE="$RALPH_RUNTIME_DIR/diagnostics/recovery-config.json"
    if [ -f "$_REC_FILE" ]; then
      _LAST_REC=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" recovery_get_last_info "$_REC_FILE" 2>/dev/null || echo '{"failure_type":"","action":""}')
      _LAST_REC_ACT=$(echo "$_LAST_REC" | jq -r '.action // ""')
      _LAST_REC_FT=$(echo "$_LAST_REC" | jq -r '.failure_type // ""')
      if [ -n "$_LAST_REC_ACT" ] && [ "$_LAST_REC_ACT" != "retry_as_is" ]; then
        python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" recovery_record_outcome "$_REC_FILE" \
          --input "{\"failure_type\":\"$_LAST_REC_FT\",\"action\":\"$_LAST_REC_ACT\",\"success\":false}" \
          > /dev/null 2>&1 || true
      fi
    fi
  fi

  if echo "$OUTPUT" | grep -qi "command not found\|no such file\|cannot find module"; then
    echo "RECOVERABLE: Missing command or module — agent may self-correct next iteration."
  fi
}

# ---------------------------------------------------------------------------
# check_completion — check prd.json for all-done; exits 0 if complete
# Args: $1=ITERATION_NUM $2=ITERATION_DURATION
# Env: PRD_FILE, STATE_FILE, HEARTBEAT_FILE, ARCHIVE_DIR, LAST_BRANCH_FILE,
#      PROGRESS_FILE, MANIFEST_FILE, TOTAL_STORIES, OUTPUT
# ---------------------------------------------------------------------------
check_completion() {
  local iter="$1" duration="$2"

  local pending
  pending=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "")
  # Fallback: if PRD_FILE was archived by US-FINAL, read from session state
  if [ -z "$pending" ]; then
    pending=$(jq '.pendingStories | length' "$STATE_FILE" 2>/dev/null || echo "0")
  fi

  [ "$pending" -ne 0 ] 2>/dev/null && {
    # Secondary: LLM signaled COMPLETE but prd.json disagrees
    if echo "$OUTPUT" | grep -q "<promise>COMPLETE</promise>"; then
      echo ""
      echo "Note: LLM signaled COMPLETE but prd.json shows $pending pending stories"
      echo "Continuing to next iteration to verify completion..."
    fi
    return 0
  }

  echo ""
  echo "Ralph completed all tasks!"
  echo "Completed at iteration $iter of $MAX_ITERATIONS"

  local skipped
  skipped=$(jq '[.userStories[] | select(.skipped == true)] | length' "$PRD_FILE" 2>/dev/null || echo "0")

  if [ "$skipped" -eq "$TOTAL_STORIES" ]; then
    echo "CRITICAL: All $TOTAL_STORIES stories were skipped — false complete"
    _log_event "CRITICAL" "ralph" "false_complete" "{\"skipped\":$skipped,\"total\":$TOTAL_STORIES,\"reason\":\"all_stories_skipped\"}"
    state_mark_session_status "$STATE_FILE" "stopped_all_skipped"
    echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|false_complete|all_stories_skipped|$skipped/$TOTAL_STORIES skipped|$(date +%s)" >> "$RALPH_RUNTIME_DIR/diagnostics/.alerts"
    rm -f "$HEARTBEAT_FILE"
    exit 1
  elif [ "$skipped" -gt 0 ]; then
    echo "WARNING: $skipped/$TOTAL_STORIES stories skipped. Only $((TOTAL_STORIES - skipped)) completed with real work."
    _log_event "WARN" "ralph" "session_complete" "{\"skipped\":$skipped,\"total\":$TOTAL_STORIES,\"completed\":$((TOTAL_STORIES - skipped))}"
  else
    _log_event "INFO" "ralph" "session_complete" "{\"iteration\":$iter,\"total_stories\":$TOTAL_STORIES}"
  fi

  state_mark_session_status "$STATE_FILE" "complete"

  for sid in $(jq -r '.userStories[] | select(.passes == true) | .id' "$PRD_FILE" 2>/dev/null); do
    state_record_story_complete "$STATE_FILE" "$sid" 0 "$duration"
  done

  if [ -z "$MANIFEST_FILE" ] && [ -f "$PRD_FILE" ]; then
    local archive_result
    archive_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_archive_session /dev/null \
      --input "{\"prd_file\":\"$PRD_FILE\",\"progress_file\":\"$PROGRESS_FILE\",\"last_branch_file\":\"$LAST_BRANCH_FILE\",\"archive_dir\":\"$ARCHIVE_DIR\",\"reason\":\"session_complete\"}" 2>/dev/null || echo '{"archived":false}')
    if echo "$archive_result" | jq -e '.archived' > /dev/null 2>&1; then
      local folder
      folder=$(echo "$archive_result" | jq -r '.archive_folder // ""')
      _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$folder\",\"reason\":\"session_complete\"}"
    fi
  fi

  rm -f "$HEARTBEAT_FILE"
  exit 0
}

# ---------------------------------------------------------------------------
# handle_no_changes — track iterations with zero git changes; exits 1 if stuck
# Args: none (uses CONSECUTIVE_NO_CHANGES, LAST_COMMIT_HASH, PROJECT_DIR)
# ---------------------------------------------------------------------------
handle_no_changes() {
  [ -d "$PROJECT_DIR/.git" ] || return 0

  # Delegate no-changes detection to Python IPC
  local no_changes_result
  no_changes_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_check_no_changes /dev/null \
    --input "{\"project_dir\":\"$PROJECT_DIR\",\"last_commit_hash_file\":\"$LAST_COMMIT_HASH\"}" 2>/dev/null || echo '{"has_changes":true,"consecutive_no_changes_delta":0}')

  local has_changes delta
  has_changes=$(echo "$no_changes_result" | jq -r '.has_changes // true')
  delta=$(echo "$no_changes_result" | jq -r '.consecutive_no_changes_delta // 0')

  if [ "$has_changes" = "true" ]; then
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_no_changes = 0')
  else
    local current_no_changes
    current_no_changes=$(echo "$COUNTERS_JSON" | jq -r '.consecutive_no_changes // 0')
    COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq --argjson cnc $((current_no_changes + delta)) '.consecutive_no_changes = $cnc')
  fi

  CONSECUTIVE_NO_CHANGES=$(echo "$COUNTERS_JSON" | jq -r '.consecutive_no_changes // 0')
  if [ "$CONSECUTIVE_NO_CHANGES" -ge "$MAX_CONSECUTIVE_NO_CHANGES" ]; then
    echo ""
    echo "CRITICAL: $CONSECUTIVE_NO_CHANGES iterations with zero code changes — confirmed empty run"
    _log_event "CRITICAL" "ralph" "empty_run_detected" "{\"consecutive_no_changes\":$CONSECUTIVE_NO_CHANGES,\"max_allowed\":$MAX_CONSECUTIVE_NO_CHANGES,\"story_id\":\"$CURRENT_STORY_ID\"}"
    state_mark_session_status "$STATE_FILE" "stopped_empty_run"
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# viability_gate — pre-execution feasibility check before each iteration
# Returns: 0=proceed, 1=abort (sleep+continue), 2=skip (move to next story)
# Sets GATE_HINTS_FILE content on adapt verdict
# ---------------------------------------------------------------------------
viability_gate() {
  [ -z "$CURRENT_STORY_ID" ] && return 0

  local constraints_file=""
  if [ -f "$RALPH_TEMPLATES_DIR/constraints.yaml" ]; then
    constraints_file="$RALPH_TEMPLATES_DIR/constraints.yaml"
  fi

  local concurrent_claude
  # Use shared helper (defined in ralph.sh) for tight-pattern detector; fail-open to 0.
  concurrent_claude=$(_check_concurrency 2>/dev/null | jq -r '.count // 0' 2>/dev/null || echo 0)
  [ -z "$concurrent_claude" ] && concurrent_claude=0

  local free_mb
  free_mb=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_memory_free_mb /dev/null 2>/dev/null || echo "4096")

  local gate_result
  gate_result=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" viability_check "$STATE_FILE" \
    --input "{\"story_id\":\"$CURRENT_STORY_ID\",\"story_title\":\"$CURRENT_STORY_TITLE\",\"iteration\":$i,\"project_dir\":\"$PROJECT_DIR\",\"prd_file\":\"$PRD_FILE\",\"state_file\":\"$STATE_FILE\",\"constraints_file\":\"$constraints_file\",\"concurrent_claude\":$concurrent_claude,\"free_mb\":$free_mb,\"counters\":$COUNTERS_JSON,\"prev_hash\":\"$ITERATION_START_HASH\"}" 2>/dev/null || echo '{"verdict":"proceed","gate":"error"}' )

  local verdict gate reason retry_after hints timeout_override
  verdict=$(echo "$gate_result" | jq -r '.verdict // "proceed"')
  gate=$(echo "$gate_result" | jq -r '.gate // "unknown"')
  reason=$(echo "$gate_result" | jq -r '.reason // ""')

  case "$verdict" in
    proceed)
      return 0
      ;;
    abort)
      retry_after=$(echo "$gate_result" | jq -r '.retry_after // 60')
      echo ""
      echo "[gate:$gate] ABORT: $reason — sleeping ${retry_after}s"
      _log_event "WARN" "ralph" "viability_abort" "{\"gate\":\"$gate\",\"reason\":\"$reason\",\"retry_after\":$retry_after}"
      sleep "$retry_after"
      return 1
      ;;
    skip)
      echo ""
      echo "[gate:$gate] SKIP: $reason"
      _log_event "WARN" "ralph" "viability_skip" "{\"gate\":\"$gate\",\"reason\":\"$reason\",\"story_id\":\"$CURRENT_STORY_ID\"}"

      state_record_failure "$RALPH_RUNTIME_DIR/diagnostics/failure-snapshot.json" "$STATE_FILE" \
        "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$i" 1 0 0 "" "$PROGRESS_FILE" "budget_exhausted"

      # Move to next story
      CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
      CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")
      if [ -z "$CURRENT_STORY_ID" ]; then
        echo "No more stories after gate skip — exiting"
        state_mark_session_status "$STATE_FILE" "complete"
        rm -f "$HEARTBEAT_FILE"
        exit 0
      fi
      return 2
      ;;
    adapt)
      hints=$(echo "$gate_result" | jq -r '.hints // [] | .[]')
      timeout_override=$(echo "$gate_result" | jq -r '.timeout_override // 0')
      echo "[gate:$gate] ADAPT: $reason"
      _log_event "INFO" "ralph" "viability_adapt" "{\"gate\":\"$gate\",\"reason\":\"$reason\"}"

      # Write hints to file for prompt injection
      local gate_hints_file="$RALPH_RUNTIME_DIR/state/.gate-hints"
      echo "$hints" > "$gate_hints_file"

      if [ "$timeout_override" -gt 0 ] 2>/dev/null; then
        CURRENT_TIMEOUT=$timeout_override
        echo "  Timeout override: ${CURRENT_TIMEOUT}s"
      fi
      return 0
      ;;
    *)
      return 0
      ;;
  esac
}

# ---------------------------------------------------------------------------
# handle_story_budget — skip story if it consumed its per-story iteration budget
# Uses STORY_ITER_BUDGET (computed per-story from MAX_ITERATIONS / total_stories)
# instead of sharing the global iteration pool. This prevents early stories from
# starving later ones.
# Args: $1=ITERATION_NUM
# Mutates: CURRENT_STORY_ID, CURRENT_STORY_TITLE, CONSECUTIVE_*
# Exits 0 if no more stories remain after skip
# ---------------------------------------------------------------------------
handle_story_budget() {
  local iter="$1"
  [ -z "$CURRENT_STORY_ID" ] && return 0

  # Use per-story budget (set in ralph.sh) instead of shared pool
  local story_max_iter="${STORY_ITER_BUDGET:-$(( (MAX_ITERATIONS * 4 + 9) / 10 ))}"
  local story_iter_count
  story_iter_count=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_story_attempt_count "$STATE_FILE" \
    --input "{\"story_id\":\"$CURRENT_STORY_ID\"}" 2>/dev/null | jq -r '.count // 0' || echo "0")

  [ "$story_iter_count" -lt "$story_max_iter" ] && return 0

  echo ""
  echo "WARNING: Story $CURRENT_STORY_ID consumed $story_iter_count iterations (budget: $story_max_iter)"
  echo "  → Marking as skipped and moving to next story"
  _log_event "WARN" "ralph" "story_budget_exhausted" "{\"story_id\":\"$CURRENT_STORY_ID\",\"iterations\":$story_iter_count,\"budget\":$story_max_iter}"

  state_record_failure "$RALPH_RUNTIME_DIR/diagnostics/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" 1 0 0 "" "$PROGRESS_FILE" "budget_exhausted"

  bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" 2>/dev/null || true
  COUNTERS_JSON=$(echo "$COUNTERS_JSON" | jq '.consecutive_timeouts = 0 | .consecutive_idle = 0 | .consecutive_no_changes = 0 | .consecutive_identical_error = 0')
  rm -f "$LAST_ERROR_HASH_FILE"

  CURRENT_STORY_ID=$(jq -r '.userStories[] | select(.passes == false) | .id' "$PRD_FILE" 2>/dev/null | head -1 || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '.userStories[] | select(.id == $sid) | .title' "$PRD_FILE" 2>/dev/null || echo "")

  if [ -z "$CURRENT_STORY_ID" ]; then
    echo "No more stories after skip — exiting"
    state_mark_session_status "$STATE_FILE" "complete"
    rm -f "$HEARTBEAT_FILE"
    exit 0
  fi
}

# ---------------------------------------------------------------------------
# self_heal_state — restore session-state.json if lost after git stash
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# request_story_approval — request human approval before starting a story
# Args: $1=story_id $2=story_title
# Returns: 0=approved, 1=rejected
# Env: RALPH_RUNTIME_DIR, PRD_FILE, APPROVAL_TIMEOUT
# ---------------------------------------------------------------------------
request_story_approval() {
  local story_id="$1" story_title="$2"
  local marker="$RALPH_RUNTIME_DIR/state/.story-approval"

  local criteria_json
  criteria_json=$(jq -r --arg sid "$story_id" '.userStories[] | select(.id == $sid) | .acceptanceCriteria // []' "$PRD_FILE" 2>/dev/null || echo '[]')

  jq -n \
    --arg type "story_approval" \
    --arg sid "$story_id" \
    --arg title "$story_title" \
    --argjson criteria "$criteria_json" \
    --arg now "$(date -u +%Y-%m-%dT%H:%M:%S+08:00)" \
    '{type: $type, story_id: $sid, title: $title, acceptance_criteria: $criteria, requested_at: $now, status: "pending"}' \
    > "$marker"

  echo "[approval] Story approval requested: $story_id ($story_title)"
  _log_event "INFO" "ralph" "approval_requested" "{\"type\":\"story\",\"story_id\":\"$story_id\"}"

  local timeout="${APPROVAL_TIMEOUT:-0}"
  local waited=0
  local interval=3

  while true; do
    if [ -f "$marker" ]; then
      local status
      status=$(jq -r '.status // "pending"' "$marker" 2>/dev/null || echo "pending")
      if [ "$status" = "approved" ]; then
        echo "[approval] Story $story_id APPROVED"
        _log_event "INFO" "ralph" "approval_decision" "{\"type\":\"story\",\"story_id\":\"$story_id\",\"decision\":\"approved\"}"
        rm -f "$marker"
        return 0
      elif [ "$status" = "rejected" ]; then
        local reason
        reason=$(jq -r '.reason // "No reason provided"' "$marker" 2>/dev/null || echo "No reason provided")
        echo "[approval] Story $story_id REJECTED: $reason"
        _log_event "WARN" "ralph" "approval_decision" "{\"type\":\"story\",\"story_id\":\"$story_id\",\"decision\":\"rejected\",\"reason\":\"$reason\"}"
        rm -f "$marker"
        return 1
      fi
    else
      echo "[approval] Story $story_id marker removed — treating as rejected"
      return 1
    fi

    if [ "$timeout" -gt 0 ] && [ "$waited" -ge "$timeout" ]; then
      echo "[approval] Approval timeout (${timeout}s) — auto-approving"
      _log_event "WARN" "ralph" "approval_timeout" "{\"type\":\"story\",\"story_id\":\"$story_id\",\"timeout\":$timeout}"
      rm -f "$marker"
      return 0
    fi

    sleep "$interval"
    waited=$((waited + interval))
  done
}

# ---------------------------------------------------------------------------
# request_commit_approval — request human approval before committing
# Args: $1=story_id $2=story_title
# Returns: 0=approved, 1=rejected
# Env: RALPH_RUNTIME_DIR, PROJECT_DIR, APPROVAL_TIMEOUT
# ---------------------------------------------------------------------------
request_commit_approval() {
  local story_id="$1" story_title="$2"
  local marker="$RALPH_RUNTIME_DIR/state/.commit-approval"

  local diff_stat="" changed_files_json="[]"
  if [ -d "$PROJECT_DIR/.git" ]; then
    diff_stat=$(cd "$PROJECT_DIR" && git diff --stat HEAD 2>/dev/null || echo "")
    changed_files_json=$(cd "$PROJECT_DIR" && git diff --name-only HEAD 2>/dev/null | jq -R '.' | jq -s 'map(select(length > 0))' || echo '[]')
  fi

  jq -n \
    --arg type "commit_approval" \
    --arg sid "$story_id" \
    --arg title "$story_title" \
    --arg diff_stat "$diff_stat" \
    --argjson files "$changed_files_json" \
    --arg now "$(date -u +%Y-%m-%dT%H:%M:%S+08:00)" \
    '{type: $type, story_id: $sid, title: $title, diff_stat: $diff_stat, changed_files: $files, requested_at: $now, status: "pending"}' \
    > "$marker"

  echo "[approval] Commit approval requested: $story_id ($story_title)"
  _log_event "INFO" "ralph" "approval_requested" "{\"type\":\"commit\",\"story_id\":\"$story_id\"}"

  local timeout="${APPROVAL_TIMEOUT:-0}"
  local waited=0
  local interval=3

  while true; do
    if [ -f "$marker" ]; then
      local status
      status=$(jq -r '.status // "pending"' "$marker" 2>/dev/null || echo "pending")
      if [ "$status" = "approved" ]; then
        echo "[approval] Commit for $story_id APPROVED"
        _log_event "INFO" "ralph" "approval_decision" "{\"type\":\"commit\",\"story_id\":\"$story_id\",\"decision\":\"approved\"}"
        rm -f "$marker"
        return 0
      elif [ "$status" = "rejected" ]; then
        local reason
        reason=$(jq -r '.reason // "No reason provided"' "$marker" 2>/dev/null || echo "No reason provided")
        echo "[approval] Commit for $story_id REJECTED: $reason"
        _log_event "WARN" "ralph" "approval_decision" "{\"type\":\"commit\",\"story_id\":\"$story_id\",\"decision\":\"rejected\",\"reason\":\"$reason\"}"
        rm -f "$marker"
        return 1
      fi
    else
      echo "[approval] Commit marker removed — treating as rejected"
      return 1
    fi

    if [ "$timeout" -gt 0 ] && [ "$waited" -ge "$timeout" ]; then
      echo "[approval] Commit approval timeout (${timeout}s) — auto-approving"
      _log_event "WARN" "ralph" "approval_timeout" "{\"type\":\"commit\",\"story_id\":\"$story_id\",\"timeout\":$timeout}"
      rm -f "$marker"
      return 0
    fi

    sleep "$interval"
    waited=$((waited + interval))
  done
}

# ---------------------------------------------------------------------------
# self_heal_state — restore session-state.json if lost after git stash
# ---------------------------------------------------------------------------
self_heal_state() {
  [ -f "$STATE_FILE" ] && return 0

  echo "[self-heal] session-state.json missing after snapshot — attempting restore"

  if git -C "$PROJECT_DIR" stash list --format='%H %s' 2>/dev/null | grep -q "ralph-snapshot-${CURRENT_STORY_ID}"; then
    git -C "$PROJECT_DIR" stash pop --quiet 2>/dev/null || true
    echo "[self-heal] Restored from stash"
  fi

  # Ensure .gitignore via Python IPC
  if [ -d "$PROJECT_DIR/.git" ]; then
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_ensure_gitignore /dev/null \
      --input "{\"project_dir\":\"$PROJECT_DIR\"}" > /dev/null 2>&1 || true
  fi

  if [ ! -f "$STATE_FILE" ]; then
    echo "[self-heal] Reinitializing session state from prd.json"
    state_init "$STATE_FILE" "$PROJECT_NAME" "$PROJECT_DIR" "ralph-${PROJECT_NAME}" "$TOOL" "$MAX_ITERATIONS"
  fi
}
