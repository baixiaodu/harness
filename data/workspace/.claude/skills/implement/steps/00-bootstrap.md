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

## 0c. Ready-State — Pre-Execution Validation

Run `/ready-state` skill to validate execution prerequisites.

- Checks `ROADMAP.md` exists — generates minimal version if missing
- Scans `feat/*` branches — calls `/merge-completed` for completed ones
- Ensures `_backlog/` directory exists for each healthy project
- Writes `~/.claude/memory/ralph-state/ready-state.json`

**If ready-state reports NOT_READY**: log the blocking reason → Memory Protocol (Result: FATAL) → exit.

> **Why three steps**: 0a = "do the tools exist?", 0b = "which project?", 0c = "is the state ready?"
