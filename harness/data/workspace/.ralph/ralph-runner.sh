#!/bin/bash
# ralph-runner.sh — Tool invocation for ralph.sh
# Sourced by ralph.sh. Provides run_tool_iteration().
#
# Inputs (env vars, set by caller):
#   TOOL                  — "amp" or "claude"
#   RALPH_TEMPLATES_DIR   — path to templates dir
#   PROJECT_DIR           — project working directory
#   RALPH_RUNTIME_DIR     — runtime state dir
#   WORKSPACE_ROOT        — workspace root
#   TIMEOUT_CMD           — timeout binary (or "")
#   CURRENT_TIMEOUT       — seconds
#
# Outputs (set in caller's env after return):
#   EXIT_CODE             — exit code of the tool
#   OUTPUT                — stdout+stderr of the tool

run_tool_iteration() {
  EXIT_CODE=0

  if [[ "$TOOL" == "amp" ]]; then
    OUTPUT=$(cat "$RALPH_TEMPLATES_DIR/prompt.md" | amp --dangerously-allow-all 2>&1) || EXIT_CODE=$?
    return
  fi

  # Claude: run from RALPH_WORKDIR (worktree) or PROJECT_DIR so file ops target the right place
  if [ -n "${RALPH_WORKDIR:-}" ]; then
    cd "$RALPH_WORKDIR"
    echo "  [ralph] Working directory (worktree): $(pwd)"
  elif [ -n "$PROJECT_DIR" ]; then
    cd "$PROJECT_DIR"
    echo "  [ralph] Working directory: $(pwd)"
  elif [ "$RALPH_RUNTIME_DIR" = "$RALPH_TEMPLATES_DIR" ]; then
    # Single-project layout: CWD is the workspace root
    cd "$WORKSPACE_ROOT"
  else
    cd "$WORKSPACE_ROOT/projects/$(basename "$RALPH_RUNTIME_DIR")"
  fi

  # --- Symlink runtime files into PROJECT_DIR ---
  # Runtime state (prd.json, progress.txt, session-state.json) lives in
  # RALPH_RUNTIME_DIR/state/ (workspace/.ralph/projects/<name>/state/).  Create symlinks
  # in PROJECT_DIR so Claude can access them with relative paths.
  # Create/update symlinks for runtime state files
  for _rt_file in prd.json progress.txt session-state.json; do
    _link="$PROJECT_DIR/$_rt_file"
    if [ -f "$RALPH_RUNTIME_DIR/state/$_rt_file" ]; then
      # Update existing symlink or create new; skip if it's a real file (user-created)
      if [ -L "$_link" ]; then
        ln -sf "$RALPH_RUNTIME_DIR/state/$_rt_file" "$_link"
      elif [ ! -e "$_link" ]; then
        ln -s "$RALPH_RUNTIME_DIR/state/$_rt_file" "$_link"
      fi
    elif [ -L "$_link" ]; then
      # Source file missing — remove broken symlink to prevent
      # Claude from encountering a dangling symlink
      rm -f "$_link"
    fi
  done

  local prompt_file
  prompt_file=$(mktemp /tmp/ralph-prompt.XXXXXX)
  # Ensure suffix for readability (mktemp template must end in X's)
  mv "$prompt_file" "${prompt_file}.md" 2>/dev/null || true
  prompt_file="${prompt_file}.md"

  # Read current agent from session state (handoff support)
  local current_agent
  current_agent=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_current_agent "$RALPH_RUNTIME_DIR/state/session-state.json" 2>/dev/null || echo "coding")

  # Assemble prompt via Python (Lost-in-the-Middle optimization + context history + wiki hint + agent-specific prompt)
  _trace_span_start "$SESSION_ID" "iter-${i}-prompt" "iter-${i}" "prompt_assembly" "{\"agent\":\"${current_agent}\"}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" assemble_prompt "$RALPH_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\",\"project_dir\":\"$PROJECT_DIR\",\"workspace_root\":\"$WORKSPACE_ROOT\",\"agent\":\"$current_agent\",\"story_id\":\"$CURRENT_STORY_ID\",\"prd_file\":\"$PRD_FILE\"}" \
    > "$prompt_file" 2>/dev/null || {
    # Fallback to manual assembly if Python fails
    {
      echo "# Project Context (auto-injected by ralph.sh)"
      echo ""
      echo "**PROJECT_NAME**: $(basename "$PROJECT_DIR" 2>/dev/null || echo 'unknown')"
      echo "**PROJECT_DIR**: $PROJECT_DIR"
      echo "**RALPH_RUNTIME_DIR**: $RALPH_RUNTIME_DIR"
      echo "**WORKSPACE_ROOT**: $WORKSPACE_ROOT"
      echo ""
      echo "---"
      echo ""
      cat "$RALPH_TEMPLATES_DIR/CLAUDE.md"
      echo ""
      echo "---"
      echo ""
      cat "$RALPH_TEMPLATES_DIR/prompt.md"
    } > "$prompt_file"
  }
  _trace_span_end "$SESSION_ID" "iter-${i}-prompt"

  local out_file
  out_file=$(mktemp /tmp/ralph-iter.XXXXXX)
  mv "$out_file" "${out_file}.out" 2>/dev/null || true
  out_file="${out_file}.out"

  # Plugin sandbox wrapper: empty for the default noop sandbox (no-op),
  # populated by docker-bridge / worktree plugins to prefix `claude` with
  # e.g. `oh shell <sandbox> --`. ralph.sh sets RALPH_WRAPPER_CMD during
  # plugin init.
  local -a _WRAPPER=()
  if [ -n "${RALPH_WRAPPER_CMD:-}" ]; then
    read -r -a _WRAPPER <<< "$RALPH_WRAPPER_CMD"
  fi

  # When both a sandbox wrapper (docker-bridge) and a workdir override
  # (worktree) are active, replace the -w flag in the wrapper with the
  # worktree path. This composes: docker exec -w /ws/.ralph-wt/US1 box claude ...
  if [ -n "${RALPH_WORKDIR:-}" ] && [ ${#_WRAPPER[@]} -gt 0 ]; then
    local _wi=0
    while [ $_wi -lt ${#_WRAPPER[@]} ]; do
      if [ "${_WRAPPER[$_wi]}" = "-w" ] && [ $((_wi + 1)) -lt ${#_WRAPPER[@]} ]; then
        _WRAPPER[$((_wi + 1))]="$RALPH_WORKDIR"
        break
      fi
      _wi=$((_wi + 1))
    done
  fi

  _trace_span_start "$SESSION_ID" "iter-${i}-tool" "iter-${i}" "tool_execution" "{\"tool\":\"${TOOL}\",\"timeout\":${CURRENT_TIMEOUT}}"
  if [ -n "$TIMEOUT_CMD" ]; then
    $TIMEOUT_CMD $CURRENT_TIMEOUT \
      "${_WRAPPER[@]}" claude --dangerously-skip-permissions --no-session-persistence \
      --print "$(< "$prompt_file")" > "$out_file" 2>&1 || EXIT_CODE=$?
  else
    "${_WRAPPER[@]}" claude --dangerously-skip-permissions --no-session-persistence \
      --print "$(< "$prompt_file")" > "$out_file" 2>&1 || EXIT_CODE=$?
  fi
  _trace_span_end "$SESSION_ID" "iter-${i}-tool" "{\"exit_code\":${EXIT_CODE:-0}}"

  OUTPUT=$(cat "$out_file" 2>/dev/null || echo "")
  rm -f "$prompt_file" "$out_file"
}
