# Step 1: Verify Workspace .ralph/ Integrity

Ralph scripts run from the workspace `.ralph/` directory (not copied into the project). Verify all required files exist and are executable.

First, sync workspace `.ralph/` from the built-in template (ensures latest scripts):

```bash
# Auto-sync workspace .ralph/ from built-in template if available
if command -v harness &>/dev/null; then
  echo "[implement] Running harness sync $PROJECT_NAME..."
  harness sync "$PROJECT_NAME" 2>&1 || echo "[implement] WARNING: harness sync failed, continuing with existing files"
fi
```

Then verify workspace `.ralph/` has all required files:

```bash
RALPH_SRC="$(pwd)/.ralph"

# Verify core script files exist and are executable
CORE_FILES="ralph.sh ralph-phases.sh ralph-state.sh ralph-runner.sh ralph-loop-handlers.sh ralph-watchdog.sh ralph-recovery.sh ralph-overseer.sh ralph-resume.sh wiki-lint.sh"
for f in $CORE_FILES; do
  [ -f "$RALPH_SRC/$f" ] || { echo "FATAL: workspace .ralph/$f missing"; exit 1; }
  [ -x "$RALPH_SRC/$f" ] || { echo "FATAL: workspace .ralph/$f not executable"; exit 1; }
done

# Verify lib/ directory exists (contains cli.py, state.py, etc.)
[ -d "$RALPH_SRC/lib" ] || { echo "FATAL: workspace .ralph/lib/ missing"; exit 1; }
[ -f "$RALPH_SRC/lib/cli.py" ] || { echo "FATAL: workspace .ralph/lib/cli.py missing"; exit 1; }

# Verify content files exist
for f in CLAUDE.md prompt.md; do
  [ -f "$RALPH_SRC/$f" ] || { echo "FATAL: workspace .ralph/$f missing"; exit 1; }
done

echo "[implement] Workspace .ralph/ verified — all core files present and executable"
```

**Project runtime directory:**

```bash
mkdir -p "$(pwd)/.ralph/projects/$PROJECT_NAME/phases"
echo "[implement] Runtime directory ready: .ralph/projects/$PROJECT_NAME/"
```

**Clean up any stale legacy .ralph/ directories (migration):**

```bash
# Remove legacy projects/.ralph/ if it exists (pre-April-2026 layout)
LEGACY_RALPH="$(pwd)/projects/.ralph"
if [ -d "$LEGACY_RALPH" ]; then
  echo "[implement] Removing legacy projects/.ralph/ (state now lives at .ralph/projects/<name>/)"
  rm -rf "$LEGACY_RALPH"
fi

# Remove stale per-project .ralph/ symlinks
LEGACY_PROJECT_RALPH="$(pwd)/projects/$PROJECT_NAME/.ralph"
if [ -d "$LEGACY_PROJECT_RALPH" ] || [ -L "$LEGACY_PROJECT_RALPH" ]; then
  echo "[implement] Removing stale project .ralph/ entry"
  rm -rf "$LEGACY_PROJECT_RALPH"
fi
```

**Key rules**:
- Workspace root `.ralph/` is the source of truth — Ralph scripts run from here directly
- Runtime state lives at `.ralph/projects/<name>/` — one directory per project
- Do NOT copy `.ralph/` into project directories — it creates copy-then-delete churn
- Do NOT create `projects/.ralph/` — this is a legacy layout that causes path resolution bugs
- Missing files or non-executable scripts are FATAL — do not proceed
