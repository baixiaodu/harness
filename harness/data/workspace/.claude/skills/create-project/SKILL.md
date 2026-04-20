---
name: create-project
description: |
  Create a new project from the nestjs-vue template.
  Handles git init inside project directory (prevents workspace-root mistakes).
  TRIGGER when: asked to create a new project, initialize a project, scaffold a project.
---

# Create Project from Template

Creates a new project at `projects/<name>/` from the `templates/nestjs-vue/` template.

## Usage

Trigger the `/create-project` skill and pass the project name, or run the bundled script directly:

```bash
.claude/skills/create-project/create-project.sh <project-name>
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
.claude/skills/create-project/create-project.sh "$PROJECT_NAME"
```

The script:
- Copies `templates/nestjs-vue/` to `projects/$PROJECT_NAME/`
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

### 4. Install dependencies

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

- [ ] `projects/$PROJECT_NAME/backend/node_modules/` exists
- [ ] `projects/$PROJECT_NAME/frontend/node_modules/` exists
- [ ] `cd "projects/$PROJECT_NAME" && git log --oneline -1` shows commit
- [ ] `cd "projects/$PROJECT_NAME" && git status` is clean
- [ ] `projects/.ralph/` has latest scripts synced
