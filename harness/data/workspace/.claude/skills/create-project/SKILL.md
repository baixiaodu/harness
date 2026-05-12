---
name: create-project
description: |
  Create a new project in the workspace.
  Creates scaffold with .gitignore, README, MEMORY.md, and initializes git.
  Handles git init inside project directory (prevents workspace-root mistakes).
  TRIGGER when: asked to create a new project, initialize a project, scaffold a project.
---

# Create Project

Creates a new project at `projects/<name>/` with scaffold structure.

## Usage

Trigger the `/create-project` skill and pass the project name:

```bash
.claude/skills/create-project/create-project.sh "$PROJECT_NAME"
```

Or run via CLI:

```bash
harness new "$PROJECT_NAME"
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
- Creates `projects/$PROJECT_NAME/`
- Writes `.gitignore` (node_modules, dist, .env, IDE dirs)
- Writes generic `README.md`
- **cds into project dir before any git command** — prevents workspace-root git mistakes
- Initializes git on branch `agent/$PROJECT_NAME`
- Commits initial scaffold

### 3. Verify creation

```bash
cd "projects/$PROJECT_NAME"
git log --oneline -1
```

Expected output: `feat: initial project scaffold`

### 4. Create Runtime State Directory

After project creation, ensure runtime state directory exists:

```bash
RUNTIME_DIR=".ralph/projects/$PROJECT_NAME"
mkdir -p "$RUNTIME_DIR/state" "$RUNTIME_DIR/phases" "$RUNTIME_DIR/logs" "$RUNTIME_DIR/diagnostics"
```

## Critical: Git CWD Guard

The agent runs from workspace root by default. **Before any git operation**, verify CWD:

```bash
pwd | grep -q "projects/" || { echo "FATAL: git ops must run inside projects/<name>/"; exit 1; }
```

## Post-Creation Checklist

- [ ] `projects/$PROJECT_NAME/.gitignore` exists
- [ ] `projects/$PROJECT_NAME/README.md` exists
- [ ] `cd "projects/$PROJECT_NAME" && git log --oneline -1` shows commit
- [ ] `cd "projects/$PROJECT_NAME" && git status` is clean
- [ ] `.ralph/projects/$PROJECT_NAME/` runtime state directory created
