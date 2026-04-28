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

  # Claude: run from PROJECT_DIR so file ops target the right place
  if [ -n "$PROJECT_DIR" ]; then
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
  # Remove any project-level .ralph/ directory first (legacy migration).
  if [ -d "$PROJECT_DIR/.ralph" ]; then
    # Only remove if it contains copied templates (not user code)
    # Keep the directory if it has ONLY runtime state files
    _has_template_files=false
    for _f in lib ralph.sh ralph-state.sh ralph-phases.sh ralph-runner.sh \
              ralph-loop-handlers.sh ralph-overseer.sh ralph-resume.sh \
              ralph-watchdog.sh ralph-recovery.sh wiki-lint.sh AGENTS.md \
              CLAUDE.md prompt.md constraints.yaml; do
      [ -e "$PROJECT_DIR/.ralph/$_f" ] && { _has_template_files=true; break; }
    done
    if [[ "$_has_template_files" == "true" ]]; then
      echo "  [ralph] Removing stale project-level .ralph/ (templates should be in workspace .ralph/)"
      rm -rf "$PROJECT_DIR/.ralph"
    fi
  fi
  # Create/update symlinks for runtime state files
  for _rt_file in prd.json progress.txt session-state.json; do
    if [ -f "$RALPH_RUNTIME_DIR/state/$_rt_file" ]; then
      _link="$PROJECT_DIR/$_rt_file"
      # Update existing symlink or create new; skip if it's a real file (user-created)
      if [ -L "$_link" ]; then
        ln -sf "$RALPH_RUNTIME_DIR/state/$_rt_file" "$_link"
      elif [ ! -e "$_link" ]; then
        ln -s "$RALPH_RUNTIME_DIR/state/$_rt_file" "$_link"
      fi
    fi
  done

  local prompt_file
  prompt_file=$(mktemp /tmp/ralph-prompt-XXXXXX.md)

  # Read current agent from session state (handoff support)
  local current_agent
  current_agent=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" get_current_agent "$RALPH_RUNTIME_DIR/state/session-state.json" 2>/dev/null || echo "coding")

  # Assemble prompt via Python (Lost-in-the-Middle optimization + context history + wiki hint + agent-specific prompt)
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" assemble_prompt "$RALPH_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\",\"project_dir\":\"$PROJECT_DIR\",\"workspace_root\":\"$WORKSPACE_ROOT\",\"agent\":\"$current_agent\"}" \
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

  local out_file
  out_file=$(mktemp /tmp/ralph-iter-XXXXXX.out)

  if [ -n "$TIMEOUT_CMD" ]; then
    $TIMEOUT_CMD $CURRENT_TIMEOUT \
      claude --dangerously-skip-permissions --no-session-persistence \
      --print "$(< "$prompt_file")" > "$out_file" 2>&1 || EXIT_CODE=$?
  else
    claude --dangerously-skip-permissions --no-session-persistence \
      --print "$(< "$prompt_file")" > "$out_file" 2>&1 || EXIT_CODE=$?
  fi

  OUTPUT=$(cat "$out_file" 2>/dev/null || echo "")
  rm -f "$prompt_file" "$out_file"
}
