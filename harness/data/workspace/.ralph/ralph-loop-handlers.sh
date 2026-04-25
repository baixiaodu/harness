#!/bin/bash
# ralph-loop-handlers.sh — Failure handlers for ralph.sh main loop
# Sourced by ralph.sh. Requires: ralph-state.sh already sourced.
#
# Env vars consumed (set by ralph.sh):
#   RALPH_RUNTIME_DIR, RALPH_TEMPLATES_DIR, PROJECT_DIR
#   PRD_FILE, PROGRESS_FILE, STATE_FILE, HEARTBEAT_FILE
#   CURRENT_STORY_ID, CURRENT_STORY_TITLE
#   MAX_CONSECUTIVE_IDLE, MAX_CONSECUTIVE_TIMEOUTS
#
# Vars mutated:
#   CONSECUTIVE_IDLE, CONSECUTIVE_TIMEOUTS, CURRENT_STORY_ID, CURRENT_STORY_TITLE

# ---------------------------------------------------------------------------
# handle_idle_loop — called each iteration to track and respond to idle spins
# Args: $1=EXIT_CODE $2=ITERATION_DURATION $3=ITERATION_NUM
# Returns: 0 normally; exits 0 if no more stories after recovery
# ---------------------------------------------------------------------------
handle_idle_loop() {
  local exit_code="$1" duration="$2" iter="$3"
  local idle_threshold=60

  if [ "$exit_code" -eq 0 ] && [ "$duration" -lt "$idle_threshold" ]; then
    CONSECUTIVE_IDLE=$((CONSECUTIVE_IDLE + 1))
  else
    CONSECUTIVE_IDLE=0
    return 0
  fi

  [ "$CONSECUTIVE_IDLE" -lt "$MAX_CONSECUTIVE_IDLE" ] && return 0

  echo ""
  echo "WARNING: $MAX_CONSECUTIVE_IDLE consecutive idle iterations (<${idle_threshold}s each)"
  echo "  → Auto-recovery: snapshot + restart with simplified approach"
  _log_event "WARN" "ralph" "idle_loop_detected" "{\"consecutive_idle\":$MAX_CONSECUTIVE_IDLE,\"threshold\":$idle_threshold,\"story_id\":\"$CURRENT_STORY_ID\"}"

  state_snapshot_working_tree "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" "$CURRENT_STORY_ID" 2>/dev/null || true

  state_record_failure "$RALPH_RUNTIME_DIR/failure-snapshot.json" "$STATE_FILE" \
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
  CONSECUTIVE_IDLE=0
  echo "  [idle-loop] Recovery applied — next iteration will use simplified approach"
}

# ---------------------------------------------------------------------------
# handle_timeout — called when EXIT_CODE=124
# Args: $1=ITERATION_NUM $2=ITERATION_DURATION
# Returns: exits 1 if consecutive timeout limit reached
# ---------------------------------------------------------------------------
handle_timeout() {
  local iter="$1" duration="$2"

  CONSECUTIVE_TIMEOUTS=$((CONSECUTIVE_TIMEOUTS + 1))
  echo ""
  echo "WARNING: Iteration $iter TIMED OUT after ${CURRENT_TIMEOUT}s (consecutive: $CONSECUTIVE_TIMEOUTS)"
  _log_event "WARN" "ralph" "timeout_detected" "{\"iteration\":$iter,\"timeout\":$CURRENT_TIMEOUT,\"consecutive_timeouts\":$CONSECUTIVE_TIMEOUTS,\"story_id\":\"$CURRENT_STORY_ID\"}"

  if [ "$CONSECUTIVE_TIMEOUTS" -ge "$MAX_CONSECUTIVE_TIMEOUTS" ]; then
    echo "CRITICAL: $MAX_CONSECUTIVE_TIMEOUTS consecutive timeouts — stopping"
    _log_event "CRITICAL" "ralph" "max_timeouts_reached" "{\"consecutive_timeouts\":$CONSECUTIVE_TIMEOUTS,\"max_allowed\":$MAX_CONSECUTIVE_TIMEOUTS,\"story_id\":\"$CURRENT_STORY_ID\"}"
    rm -f "$HEARTBEAT_FILE"
    exit 1
  fi

  local dump_dir="$RALPH_RUNTIME_DIR/timeout-dumps"
  mkdir -p "$dump_dir"
  local dump_file="$dump_dir/iteration-${iter}-$(date +%Y%m%d-%H%M%S).log"
  echo "$OUTPUT" > "$dump_file"
  echo "  [timeout] Output captured: $(echo "$OUTPUT" | wc -l | tr -d ' ') lines → $dump_file"

  {
    echo "  ⏱ TIMEOUT — iteration $iter exceeded ${CURRENT_TIMEOUT}s limit"
    echo "  Consecutive timeouts: $CONSECUTIVE_TIMEOUTS/$MAX_CONSECUTIVE_TIMEOUTS"
    echo "  Last progress context:"
    grep -v "^#\|^---\|^$" "$PROGRESS_FILE" 2>/dev/null | tail -3 || echo "(no prior progress)"
    echo "---"
  } >> "$PROGRESS_FILE"

  CURRENT_STORY_ID=$(jq -r '[.userStories[] | select(.passes == false)] | first | .id // ""' "$PRD_FILE" 2>/dev/null || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '[.userStories[] | select(.id == $sid)] | first | .title // ""' "$PRD_FILE" 2>/dev/null || echo "")

  state_record_failure "$RALPH_RUNTIME_DIR/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" 124 "$CURRENT_TIMEOUT" "$duration" "$OUTPUT" "$PROGRESS_FILE"
  echo "  [timeout] Story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"
}

# ---------------------------------------------------------------------------
# handle_crash — called when EXIT_CODE != 0 and != 124
# Args: $1=EXIT_CODE $2=ITERATION_NUM $3=ITERATION_DURATION
# ---------------------------------------------------------------------------
handle_crash() {
  local exit_code="$1" iter="$2" duration="$3"

  echo ""
  echo "CRITICAL: Iteration $iter crashed with exit code $exit_code"
  _log_event "ERROR" "ralph" "crash_detected" "{\"iteration\":$iter,\"exit_code\":$exit_code,\"story_id\":\"$CURRENT_STORY_ID\",\"duration\":$duration}"
  echo "Last 20 lines of output:"
  echo "$OUTPUT" | tail -20
  echo "Possible causes: OOM kill, network error, permission denied, missing binary"

  local dump_dir="$RALPH_RUNTIME_DIR/crash-dumps"
  mkdir -p "$dump_dir"
  local dump_file="$dump_dir/iteration-${iter}-$(date +%Y%m%d-%H%M%S).log"
  echo "$OUTPUT" > "$dump_file"
  echo "  [crash] Full output saved to: $dump_file"

  {
    echo "  💥 CRASH — iteration $iter exited with code $exit_code"
    echo "  Last output lines:"
    echo "$OUTPUT" | tail -10
    echo "---"
  } >> "$PROGRESS_FILE"

  CURRENT_STORY_ID=$(jq -r '[.userStories[] | select(.passes == false)] | first | .id // ""' "$PRD_FILE" 2>/dev/null || echo "")
  CURRENT_STORY_TITLE=$(jq -r --arg sid "$CURRENT_STORY_ID" '[.userStories[] | select(.id == $sid)] | first | .title // ""' "$PRD_FILE" 2>/dev/null || echo "")

  state_record_failure "$RALPH_RUNTIME_DIR/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" "$exit_code" "$CURRENT_TIMEOUT" "$duration" "$OUTPUT" "$PROGRESS_FILE"
  echo "  [crash] Story: $CURRENT_STORY_ID ($CURRENT_STORY_TITLE)"

  CONSECUTIVE_TIMEOUTS=0

  # --- Death-loop detection ---
  # Hash exit_code + last 3 non-empty output lines into a stable error signature.
  # MAX_CONSECUTIVE_IDENTICAL_ERROR identical signatures in a row = retry death-loop
  # (e.g., `git branch -m main` from workspace root failing the same way every iteration).
  # Halts before more iterations are wasted; LAST_ERROR_HASH_FILE persists across iterations,
  # CONSECUTIVE_IDENTICAL_ERROR is reset to 0 on any successful iteration in ralph.sh.
  local error_sig prev_sig=""
  error_sig=$( { printf "%d|" "$exit_code"; echo "$OUTPUT" | grep -v '^$' | tail -3; } | cksum | awk '{print $1}')
  [ -f "$LAST_ERROR_HASH_FILE" ] && prev_sig=$(cat "$LAST_ERROR_HASH_FILE" 2>/dev/null || echo "")

  if [ -n "$prev_sig" ] && [ "$error_sig" = "$prev_sig" ]; then
    CONSECUTIVE_IDENTICAL_ERROR=$((CONSECUTIVE_IDENTICAL_ERROR + 1))
  else
    CONSECUTIVE_IDENTICAL_ERROR=1
  fi
  echo "$error_sig" > "$LAST_ERROR_HASH_FILE"

  if [ "$CONSECUTIVE_IDENTICAL_ERROR" -ge "$MAX_CONSECUTIVE_IDENTICAL_ERROR" ]; then
    echo ""
    echo "CRITICAL: $CONSECUTIVE_IDENTICAL_ERROR iterations crashed with identical error signature — death-loop detected"
    echo "  Error signature (cksum): $error_sig"
    echo "  Last 3 non-empty output lines:"
    echo "$OUTPUT" | grep -v '^$' | tail -3 | sed 's/^/    /'
    echo "  This is the failure mode that consumed 12+ iterations in real runs (e.g., git from wrong cwd)."
    echo "  Halting before more iterations are wasted. Inspect crash dumps in $RALPH_RUNTIME_DIR/crash-dumps/"
    _log_event "CRITICAL" "ralph" "death_loop_detected" \
      "{\"consecutive_identical\":$CONSECUTIVE_IDENTICAL_ERROR,\"max_allowed\":$MAX_CONSECUTIVE_IDENTICAL_ERROR,\"error_sig\":\"$error_sig\",\"exit_code\":$exit_code,\"story_id\":\"$CURRENT_STORY_ID\"}"
    state_mark_session_status "$STATE_FILE" "stopped_death_loop"
    rm -f "$HEARTBEAT_FILE"
    exit 1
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
    echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|false_complete|all_stories_skipped|$skipped/$TOTAL_STORIES skipped|$(date +%s)" >> "$RALPH_RUNTIME_DIR/.alerts"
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
    local branch
    branch=$(jq -r '.branchName // empty' "$PRD_FILE" 2>/dev/null || echo "")
    if [ -n "$branch" ]; then
      local folder="$ARCHIVE_DIR/$(date +%Y-%m-%d)/$(echo "$branch" | sed 's|^feat/[0-9]*-||; s|^ralph/||')"
      if [ ! -f "$folder/prd.json" ]; then
        mkdir -p "$folder"
        mv "$PRD_FILE" "$folder/"
        [ -f "$PROGRESS_FILE" ] && mv "$PROGRESS_FILE" "$folder/"
        [ -f "$LAST_BRANCH_FILE" ] && mv "$LAST_BRANCH_FILE" "$folder/"
        _log_event "INFO" "ralph" "archive_created" "{\"archive_folder\":\"$folder\",\"reason\":\"session_complete\",\"branch\":\"$branch\"}"
      fi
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

  local curr_hash
  curr_hash=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")

  if [ -f "$LAST_COMMIT_HASH" ]; then
    local prev_hash
    prev_hash=$(cat "$LAST_COMMIT_HASH")
    if [ "$prev_hash" != "$curr_hash" ] && [ -n "$curr_hash" ]; then
      CONSECUTIVE_NO_CHANGES=0
    else
      local uncommitted
      uncommitted=$(git -C "$PROJECT_DIR" diff --stat HEAD -- . 2>/dev/null | tail -1 | grep -cE '[0-9]+ insertion|[0-9]+ deletion' || true)
      if [ "$uncommitted" -gt 0 ]; then
        CONSECUTIVE_NO_CHANGES=0
      else
        CONSECUTIVE_NO_CHANGES=$((CONSECUTIVE_NO_CHANGES + 1))
      fi
    fi
  fi
  echo "$curr_hash" > "$LAST_COMMIT_HASH"

  if [ "$CONSECUTIVE_NO_CHANGES" -ge "$MAX_CONSECUTIVE_NO_CHANGES" ]; then
    echo ""
    echo "CRITICAL: $CONSECUTIVE_NO_CHANGES iterations with zero code changes — confirmed empty run"
    _log_event "CRITICAL" "ralph" "empty_run_detected" "{\"consecutive_no_changes\":$CONSECUTIVE_NO_CHANGES,\"max_allowed\":$MAX_CONSECUTIVE_NO_CHANGES,\"story_id\":\"$CURRENT_STORY_ID\"}"
    state_mark_session_status "$STATE_FILE" "stopped_empty_run"
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# handle_story_budget — skip story if it consumed too many iterations
# Args: $1=ITERATION_NUM
# Mutates: CURRENT_STORY_ID, CURRENT_STORY_TITLE, CONSECUTIVE_*
# Exits 0 if no more stories remain after skip
# ---------------------------------------------------------------------------
handle_story_budget() {
  local iter="$1"
  [ -z "$CURRENT_STORY_ID" ] && return 0

  local story_max_iter=$(( (MAX_ITERATIONS * 4 + 9) / 10 ))
  local story_iter_count
  story_iter_count=$(jq --arg sid "$CURRENT_STORY_ID" \
    '[.failureHistory[] | select(.storyId == $sid)] | length' "$STATE_FILE" 2>/dev/null || echo "0")

  [ "$story_iter_count" -lt "$story_max_iter" ] && return 0

  echo ""
  echo "WARNING: Story $CURRENT_STORY_ID consumed $story_iter_count iterations (limit: $story_max_iter)"
  echo "  → Marking as skipped and moving to next story"
  _log_event "WARN" "ralph" "story_budget_exhausted" "{\"story_id\":\"$CURRENT_STORY_ID\",\"iterations\":$story_iter_count,\"limit\":$story_max_iter}"

  state_record_failure "$RALPH_RUNTIME_DIR/failure-snapshot.json" "$STATE_FILE" \
    "$CURRENT_STORY_ID" "$CURRENT_STORY_TITLE" "$iter" 1 0 0 "" "$PROGRESS_FILE" "budget_exhausted"

  bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$RALPH_RUNTIME_DIR" "$PROJECT_DIR" 2>/dev/null || true
  CONSECUTIVE_TIMEOUTS=0
  CONSECUTIVE_IDLE=0
  CONSECUTIVE_NO_CHANGES=0
  CONSECUTIVE_IDENTICAL_ERROR=0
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
self_heal_state() {
  [ -f "$STATE_FILE" ] && return 0

  echo "[self-heal] session-state.json missing after snapshot — attempting restore"

  if git -C "$PROJECT_DIR" stash list --format='%H %s' 2>/dev/null | grep -q "ralph-snapshot-${CURRENT_STORY_ID}"; then
    git -C "$PROJECT_DIR" stash pop --quiet 2>/dev/null || true
    echo "[self-heal] Restored from stash"
  fi

  if [ -f "$PROJECT_DIR/.gitignore" ]; then
    grep -qE '^\.?ralph/?$|^\.?ralph/\*$' "$PROJECT_DIR/.gitignore" 2>/dev/null || {
      echo ".ralph/" >> "$PROJECT_DIR/.gitignore"
      echo "[self-heal] Added .ralph/ to .gitignore"
    }
  else
    echo ".ralph/" > "$PROJECT_DIR/.gitignore"
    echo "[self-heal] Created .gitignore with .ralph/ exclusion"
  fi

  if [ ! -f "$STATE_FILE" ]; then
    echo "[self-heal] Reinitializing session state from prd.json"
    state_init "$STATE_FILE" "$PROJECT_NAME" "$PROJECT_DIR" "ralph-${PROJECT_NAME}" "$TOOL" "$MAX_ITERATIONS"
  fi
}
