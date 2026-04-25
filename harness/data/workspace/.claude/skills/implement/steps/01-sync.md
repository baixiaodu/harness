# Step 1: Sync Ralph Scripts to Project

Copy workspace root `.ralph/` templates to `projects/$PROJECT_NAME/.ralph/` so Ralph runs with the latest scripts.

First, sync workspace `.ralph/` from the built-in template (ensures latest scripts):

```bash
# Auto-sync workspace .ralph/ from built-in template if available
if command -v harness &>/dev/null; then
  echo "[implement] Running harness sync $PROJECT_NAME..."
  harness sync "$PROJECT_NAME" 2>&1 || echo "[implement] WARNING: harness sync failed, falling back to direct copy"
fi
```

Then perform the direct file sync as a fallback:

```bash
RALPH_SRC="$(pwd)/.ralph"
RALPH_DST="$(pwd)/projects/$PROJECT_NAME/.ralph"
mkdir -p "$RALPH_DST"

# Sync core script files
CORE_FILES="ralph.sh ralph-phases.sh ralph-state.sh ralph-runner.sh ralph-loop-handlers.sh ralph-watchdog.sh ralph-recovery.sh ralph-overseer.sh ralph-resume.sh wiki-lint.sh CLAUDE.md AGENTS.md prompt.md"
for f in $CORE_FILES; do
  [ -f "$RALPH_SRC/$f" ] && cp "$RALPH_SRC/$f" "$RALPH_DST/$f" && echo "[implement] Synced .ralph/$f"
done

# Sync lib/ directory (CRITICAL — contains resolve.sh, cli.py, state.py, etc.)
if [ -d "$RALPH_SRC/lib" ]; then
  # Safely remove old lib: unlink if symlink (don't follow it), rm -rf if real dir
  if [ -L "$RALPH_DST/lib" ]; then
    rm "$RALPH_DST/lib"
  elif [ -d "$RALPH_DST/lib" ]; then
    rm -rf "$RALPH_DST/lib"
  fi
  cp -r "$RALPH_SRC/lib" "$RALPH_DST/lib"
  echo "[implement] Synced .ralph/lib/ (critical runtime files)"
fi

# Make all shell scripts executable
chmod +x "$RALPH_DST/ralph.sh" "$RALPH_DST/ralph-phases.sh" \
  "$RALPH_DST/ralph-state.sh" "$RALPH_DST/ralph-runner.sh" "$RALPH_DST/ralph-loop-handlers.sh" \
  "$RALPH_DST/ralph-watchdog.sh" "$RALPH_DST/ralph-recovery.sh" "$RALPH_DST/ralph-overseer.sh" \
  "$RALPH_DST/ralph-resume.sh" "$RALPH_DST/wiki-lint.sh" \
  "$RALPH_DST/lib/resolve.sh" 2>/dev/null
```

**Verify executability after sync — FATAL if any core script is not executable:**

```bash
for f in ralph.sh ralph-phases.sh ralph-state.sh ralph-runner.sh ralph-loop-handlers.sh ralph-watchdog.sh ralph-recovery.sh ralph-overseer.sh ralph-resume.sh wiki-lint.sh; do
  [ -x "$RALPH_DST/$f" ] || { echo "FATAL: $f not executable after sync"; exit 1; }
done
```

**Shared phases directory (symlink):**

```bash
mkdir -p "$(pwd)/projects/.ralph/phases"
if [ ! -L "$RALPH_DST/phases" ] && [ ! -d "$RALPH_DST/phases" ]; then
  ln -s "$(pwd)/projects/.ralph/phases" "$RALPH_DST/phases"
  echo "[implement] Linked .ralph/phases → projects/.ralph/phases"
fi
```

**Key rules**:
- Workspace root `.ralph/` is the source of truth — always sync before launch
- `phases/` is shared across all projects at `projects/.ralph/phases/`
- Sync failure is FATAL — do not proceed with unexecutable scripts
