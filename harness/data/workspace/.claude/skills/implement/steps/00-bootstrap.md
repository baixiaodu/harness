# Step 0: Bootstrap, Resolve Project, Ready-State

## Git Safety Discipline (CRITICAL — read before any shell command)

**The workspace root (`workspace/`) is NOT a Ralph-owned git repo. Each project under `projects/<name>/` is its own git repository.**

> Note: a parent repo at `harness/` (the tooling repo) may exist outside the workspace, but the Ralph AI must never run git commands relative to the workspace root — only relative to `$PROJECT_DIR`.

| ❌ Anti-pattern (causes death-loop) | ✅ Correct pattern |
|---|---|
| `mkdir projects/foo && git branch -m main` | `bash .claude/skills/create-project/create-project.sh foo` |
| `cd projects/foo && git init` (from workspace root) | `bash .claude/skills/create-project/create-project.sh foo` |
| `git status` (from workspace root) | `git -C "$PROJECT_DIR" status` |
| `cd projects/foo && git ...; git ...` (cwd may drift) | `git -C "$PROJECT_DIR" ...` for every call |

**If `git status` returns "fatal: not a git repository" TWICE on the same path, STOP and re-read this table.** Do not retry the same command from the same wrong directory — that is the failure mode that consumed 12+ iterations in real runs and is what hardened-Ralph circuit-breakers now halt on.

**Project creation MUST go through `create-project.sh`** — it does `cd "$PROJECT_DIR"` before `git init`, sets the agent branch, makes the bootstrap commit, and writes IDENTITY.md. Manual `git init` from the wrong cwd is the canonical mistake.

## 0a. Bootstrap — Infrastructure Self-Healing

Run `/bootstrap` skill to verify Ralph infrastructure integrity.

- Checks `.ralph/` for 7 core files — auto-repairs if missing
- Scans `projects/*/` for runnable projects (`.git/` required; classifies as RUNNING vs SCAFFOLD)
- Writes `~/.claude/memory/ralph-state/health-report.json`

**If bootstrap reports 0 runnable projects**: log `FATAL: no runnable projects found` → Memory Protocol (Result: FATAL) → exit.

## 0a-1. Initialize Core Variables

Set `WORKSPACE_ROOT` immediately — it is used by Steps 2-3 (guards), US-FINAL acceptance criteria, and the launch command:

```bash
WORKSPACE_ROOT="$(pwd)"
```

`RALPH_RUNTIME_DIR` will be set after Step 0b resolves `$PROJECT_NAME`.

## 0b. Resolve PROJECT_NAME

Determine which project to work on. **Must complete before any other step uses `$PROJECT_NAME`.**

A project is **runnable** if it is a git repository (`.git/` exists). Stack files
(`package.json`, `backend/`, `frontend/`, `src/`) are NOT required — the user may
have created an empty scaffold to be populated on the first Ralph iteration. Step
`0c. Auto-Repair` will create `IDENTITY.md` and link `.ralph/` if missing.

**Priority 1: Environment variable** — if `$PROJECT_NAME` is set, verify it maps to a runnable project:

```bash
if [ -n "$PROJECT_NAME" ] && [ -d "projects/$PROJECT_NAME/.git" ]; then
  echo "[implement] PROJECT_NAME resolved: $PROJECT_NAME (from env)"
fi
```

**Priority 2: Single runnable project** — auto-select if only one exists:

```bash
RUNNABLE=$(ls -d projects/*/ 2>/dev/null | while read d; do
  [ -d "$d/.git" ] && basename "$d"
done)
RUNNABLE_COUNT=$(echo "$RUNNABLE" | grep -c .)

if [ "$RUNNABLE_COUNT" -eq 1 ]; then
  PROJECT_NAME="$RUNNABLE"
elif [ "$RUNNABLE_COUNT" -eq 0 ]; then
  echo "[implement] FATAL: no runnable projects found (no projects/*/.git/)"
  # → Memory Protocol (Result: FATAL) → exit
else
  PROJECT_NAME=$(echo "$RUNNABLE" | tr ' ' '\n' | sort | head -1)
  echo "[implement] Multiple projects — selected: $PROJECT_NAME"
fi
```

**Never silently fall back to creating a NEW project from `prd.json.project_name`.** If
the user explicitly created `projects/$NAME/`, Ralph must run inside it — even if it's
scaffold-only. Auto-creating a sibling project hides the user's intent and is the bug
that produced surprise directories like `projects/unify-auth/` next to a user-created
`projects/my-app/`.

**PROJECT_NAME is now set and MUST NOT change** for the remainder of this run.

```bash
PROJECT_DIR="projects/$PROJECT_NAME"
RALPH_RUNTIME_DIR=".ralph/projects/${PROJECT_NAME}"
PRD_FILE="$RALPH_RUNTIME_DIR/state/prd.json"
```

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

# 3. Ensure phases/ symlink exists
if [ ! -L "$PROJECT_DIR/.ralph/phases" ] && [ ! -d "$PROJECT_DIR/.ralph/phases" ]; then
  mkdir -p "projects/.ralph/phases"
  ln -s "$(pwd)/projects/.ralph/phases" "$PROJECT_DIR/.ralph/phases" 2>/dev/null || true
  REPAIRS+=("phases/ linked")
fi

# 4. Report repairs
if [ ${#REPAIRS[@]} -gt 0 ]; then
  echo "[implement] Auto-repaired: ${REPAIRS[*]}"
fi
```

## 0d. Ready-State — Pre-Execution Validation

Run `/ready-state` skill to validate execution prerequisites.

- Checks `ROADMAP.md` exists — generates minimal version if missing
- Scans `feat/*` branches — calls `/merge-completed` for completed ones
- Ensures `_backlog/` has tasks ready for `/implement` to pick (manifest or ROADMAP)
- Writes `~/.claude/memory/ralph-state/ready-state.json`

**If ready-state reports NOT_READY**: log the blocking reason → Memory Protocol (Result: FATAL) → exit.

> **Why four steps**: 0a = "do the tools exist?", 0b = "which project?", 0c = "is the project structure complete?", 0d = "is the state ready?"
