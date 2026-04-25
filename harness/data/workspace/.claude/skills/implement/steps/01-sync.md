# Step 1: Sync Ralph Scripts to Project

Copy workspace root `.ralph/` templates to `projects/$PROJECT_NAME/.ralph/` so Ralph runs with the latest scripts.

```bash
RALPH_SRC="$(pwd)/.ralph"
RALPH_DST="$(pwd)/projects/$PROJECT_NAME/.ralph"
mkdir -p "$RALPH_DST"

# Sync core script files
CORE_FILES="ralph.sh ralph-phases.sh ralph-state.sh ralph-recovery.sh ralph-overseer.sh ralph-resume.sh CLAUDE.md AGENTS.md prompt.md"
for f in $CORE_FILES; do
  [ -f "$RALPH_SRC/$f" ] && cp "$RALPH_SRC/$f" "$RALPH_DST/$f" && echo "[implement] Synced .ralph/$f"
done

# Sync lib/ directory (CRITICAL - contains resolve.sh, cli.py, state.py, etc.)
if [ -d "$RALPH_SRC/lib" ]; then
  rm -rf "$RALPH_DST/lib"  # Remove old lib if exists
  cp -r "$RALPH_SRC/lib" "$RALPH_DST/lib"
  echo "[implement] Synced .ralph/lib/ (critical runtime files)"
fi

# Make all shell scripts executable
chmod +x "$RALPH_DST/ralph.sh" "$RALPH_DST/ralph-phases.sh" \
  "$RALPH_DST/ralph-state.sh" "$RALPH_DST/ralph-recovery.sh" "$RALPH_DST/ralph-overseer.sh" \
  "$RALPH_DST/lib/resolve.sh" 2>/dev/null
```

**Verify executability after sync — FATAL if any core script is not executable:**

```bash
for f in ralph.sh ralph-phases.sh ralph-state.sh ralph-recovery.sh; do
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
