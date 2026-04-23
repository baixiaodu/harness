# Step 0: Bootstrap, Resolve Project, Ready-State

## 0a. Bootstrap — Infrastructure Self-Healing

Run `/bootstrap` skill to verify Ralph infrastructure integrity.

- Checks `.ralph/` for 7 core files — auto-repairs if missing
- Scans `projects/*/` for health (.git, IDENTITY.md, package.json, code structure)
- Writes `~/.claude/memory/ralph-state/health-report.json`

**If bootstrap reports 0 healthy projects**: log `FATAL: no runnable projects found` → Memory Protocol (Result: FATAL) → exit.

## 0b. Resolve PROJECT_NAME

Determine which project to work on. **Must complete before any other step uses `$PROJECT_NAME`.**

**Priority 1: Environment variable** — if `$PROJECT_NAME` is set, verify it maps to a healthy project:

```bash
if [ -n "$PROJECT_NAME" ] && [ -d "projects/$PROJECT_NAME" ] && [ -d "projects/$PROJECT_NAME/.git" ] && \
   ([ -f "projects/$PROJECT_NAME/package.json" ] || [ -d "projects/$PROJECT_NAME/backend" ] || \
    [ -d "projects/$PROJECT_NAME/frontend" ] || [ -d "projects/$PROJECT_NAME/src" ]); then
  echo "[implement] PROJECT_NAME resolved: $PROJECT_NAME (from env)"
fi
```

**Priority 2: Single healthy project** — auto-select if only one exists:

```bash
HEALTHY=$(ls -d projects/*/ 2>/dev/null | while read d; do
  [ -d "$d/.git" ] && [ -f "$d/IDENTITY.md" ] && \
  ([ -f "$d/package.json" ] || [ -d "$d/backend" ] || [ -d "$d/frontend" ] || [ -d "$d/src" ]) && \
  basename "$d"
done)
HEALTHY_COUNT=$(echo "$HEALTHY" | grep -c .)

if [ "$HEALTHY_COUNT" -eq 1 ]; then
  PROJECT_NAME="$HEALTHY"
elif [ "$HEALTHY_COUNT" -eq 0 ]; then
  echo "[implement] FATAL: no healthy projects found"
  # → Memory Protocol (Result: FATAL) → exit
else
  PROJECT_NAME=$(echo "$HEALTHY" | tr ' ' '\n' | sort | head -1)
  echo "[implement] Multiple projects — selected: $PROJECT_NAME"
fi
```

**PROJECT_NAME is now set and MUST NOT change** for the remainder of this run.

## 0c. Auto-Repair Project Structure (CRITICAL)

Before proceeding, ensure `projects/$PROJECT_NAME/` has everything `/implement` needs. **Auto-repair instead of failing.**

All shared `.ralph/` content is **symlinked** from workspace root; only runtime-only dirs (e.g. `logs/`) are created locally.

```bash
PROJECT_DIR="projects/$PROJECT_NAME"
REPAIRS=()

# 1. Ensure .ralph/ is symlinked from workspace root
if [ ! -L "$PROJECT_DIR/.ralph/ralph-state.sh" ]; then
  mkdir -p "$PROJECT_DIR/.ralph"
  for item in .ralph/*; do
    [ -e "$item" ] || continue
    name=$(basename "$item")
    dst="$PROJECT_DIR/.ralph/$name"
    # Skip macOS metadata
    [ "$name" = ".DS_Store" ] && continue
    # Runtime-only dir: create real directory
    if [ "$name" = "logs" ] && [ -d "$item" ]; then
      mkdir -p "$dst"
      continue
    fi
    # Remove existing file/dir before creating symlink
    [ -e "$dst" ] && rm -rf "$dst"
    ln -s "$(pwd)/$item" "$dst" 2>/dev/null || true
  done
  REPAIRS+=(".ralph/ linked")
fi

# 2. Ensure IDENTITY.md exists
if [ ! -f "$PROJECT_DIR/IDENTITY.md" ]; then
  cat > "$PROJECT_DIR/IDENTITY.md" << EOF
# $PROJECT_NAME — Identity

## Tech Stack
- Backend: (detect from package.json)
- Frontend: (detect from package.json)

## Directory Structure
- backend/ — API server
- frontend/ — Web client
EOF
  REPAIRS+=("IDENTITY.md created")
fi

# 3. Ensure tasks/ directories exist
for d in _backlog _in-progress _done; do
  mkdir -p "$PROJECT_DIR/tasks/$d"
done
[ ! -d "$PROJECT_DIR/tasks/_backlog" ] || REPAIRS+=("tasks/ dirs created")

# 4. Ensure phases/ symlink exists
if [ ! -L "$PROJECT_DIR/.ralph/phases" ] && [ ! -d "$PROJECT_DIR/.ralph/phases" ]; then
  mkdir -p "projects/.ralph/phases"
  ln -s "$(pwd)/projects/.ralph/phases" "$PROJECT_DIR/.ralph/phases" 2>/dev/null || true
  REPAIRS+=("phases/ linked")
fi

# 5. Report repairs
if [ ${#REPAIRS[@]} -gt 0 ]; then
  echo "[implement] Auto-repaired: ${REPAIRS[*]}"
fi
```

## 0d. Ready-State — Pre-Execution Validation

Run `/ready-state` skill to validate execution prerequisites.

- Checks `ROADMAP.md` exists — generates minimal version if missing
- Scans `feat/*` branches — calls `/merge-completed` for completed ones
- Ensures `_backlog/` directory exists for each healthy project
- Writes `~/.claude/memory/ralph-state/ready-state.json`

**If ready-state reports NOT_READY**: log the blocking reason → Memory Protocol (Result: FATAL) → exit.

> **Why four steps**: 0a = "do the tools exist?", 0b = "which project?", 0c = "is the project structure complete?", 0d = "is the state ready?"
