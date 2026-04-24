---
name: create-project
description: |
  Create a new project in the workspace.
  Defaults to scaffold-only (no backend/frontend). Use --template for full stack.
  Handles git init inside project directory (prevents workspace-root mistakes).
  TRIGGER when: asked to create a new project, initialize a project, scaffold a project.
---

# Create Project

Creates a new project at `projects/<name>/`.

**Default mode: scaffold only** — creates `.ralph/`, `tasks/`, `IDENTITY.md`, `MEMORY.md`, `.gitignore`, and initializes git.  
**Full mode** — additionally copies `backend/` + `frontend/` + `docker-compose.yml` from the template.

## Usage

Trigger the `/create-project` skill and pass the project name:

```bash
# Scaffold only (default)
.claude/skills/create-project/create-project.sh "$PROJECT_NAME"

# Full template with backend+frontend
.claude/skills/create-project/create-project.sh "$PROJECT_NAME" --full
```

Or run via CLI:

```bash
# Scaffold only
harness new "$PROJECT_NAME"

# Full template
harness new "$PROJECT_NAME" --template nestjs-vue
```

## Steps

### 1. Verify project doesn't already exist

```bash
if [ -d "projects/$PROJECT_NAME" ]; then
  echo "Project already exists at projects/$PROJECT_NAME"
  # Do NOT recreate — stop here
fi
```

### 2. Run create-project.sh

```bash
# Scaffold only (default)
.claude/skills/create-project/create-project.sh "$PROJECT_NAME"

# Full template
.claude/skills/create-project/create-project.sh "$PROJECT_NAME" --full
```

The script:
- Creates `projects/$PROJECT_NAME/`
- In scaffold mode: copies `.gitignore` and creates generic `README.md`
- In full mode: copies entire `templates/nestjs-vue/` including `backend/` + `frontend/`
- Removes template `node_modules` (fresh install needed per project)
- **cds into project dir before any git command** — prevents workspace-root git mistakes
- Initializes git on branch `agent/$PROJECT_NAME`
- Commits initial scaffold

### 3. Verify creation

```bash
cd "projects/$PROJECT_NAME"
git log --oneline -1
```

Expected output: `feat: initial project scaffold`

### 4. Install dependencies (full mode only)

```bash
cd "projects/$PROJECT_NAME/backend" && npm install
cd "projects/$PROJECT_NAME/frontend" && npm install
```

### 5. Sync Ralph scripts

After project creation, ensure `projects/.ralph/` has the latest scripts:

```bash
PROJECT_RALPH_DIR="projects/.ralph"
ROOT_RALPH_DIR=".ralph"
mkdir -p "$PROJECT_RALPH_DIR"
cp "$ROOT_RALPH_DIR/ralph.sh" "$PROJECT_RALPH_DIR/"
cp "$ROOT_RALPH_DIR/ralph-phases.sh" "$PROJECT_RALPH_DIR/" 2>/dev/null || true
cp "$ROOT_RALPH_DIR/ralph-state.sh" "$PROJECT_RALPH_DIR/"
cp "$ROOT_RALPH_DIR/ralph-recovery.sh" "$PROJECT_RALPH_DIR/"
cp "$ROOT_RALPH_DIR/CLAUDE.md" "$PROJECT_RALPH_DIR/"
cp "$ROOT_RALPH_DIR/AGENTS.md" "$PROJECT_RALPH_DIR/"
cp "$ROOT_RALPH_DIR/prompt.md" "$PROJECT_RALPH_DIR/"
chmod +x "$PROJECT_RALPH_DIR/ralph.sh" "$PROJECT_RALPH_DIR/ralph-state.sh" "$PROJECT_RALPH_DIR/ralph-recovery.sh"
```

## Critical: Git CWD Guard

The agent runs from workspace root by default. **Before any git operation**, verify CWD:

```bash
pwd | grep -q "projects/" || { echo "FATAL: git ops must run inside projects/<name>/"; exit 1; }
```

If `create-project.sh` is not used, manually:
1. `cd "projects/$PROJECT_NAME"`
2. `git init -b "agent/$PROJECT_NAME"`
3. `git add .`
4. `git commit -m "feat: initial project scaffold"`

## Post-Creation Checklist

Scaffold mode:
- [ ] `projects/$PROJECT_NAME/.gitignore` exists
- [ ] `projects/$PROJECT_NAME/README.md` exists
- [ ] `projects/$PROJECT_NAME/tasks/` directory exists
- [ ] `cd "projects/$PROJECT_NAME" && git log --oneline -1` shows commit
- [ ] `cd "projects/$PROJECT_NAME" && git status` is clean
- [ ] `projects/.ralph/` has latest scripts synced

Full mode (additional):
- [ ] `projects/$PROJECT_NAME/backend/node_modules/` exists
- [ ] `projects/$PROJECT_NAME/frontend/node_modules/` exists
