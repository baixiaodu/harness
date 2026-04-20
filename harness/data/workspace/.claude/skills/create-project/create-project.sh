#!/bin/bash
# create-project.sh — Create a new project from the nestjs-vue template
# Usage: .claude/skills/create-project/create-project.sh <project-name>
#
# CRITICAL: All git operations happen AFTER cd into the project directory.
# The agent runs from workspace root by default — this script prevents that mistake.

set -e

PROJECT_NAME="${1:?Usage: create-project.sh <project-name>}"
WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
TEMPLATE_DIR="$WORKSPACE_DIR/templates/nestjs-vue"
PROJECT_DIR="$WORKSPACE_DIR/projects/$PROJECT_NAME"

# --- Validate ---

if [ -d "$PROJECT_DIR" ]; then
  echo "ERROR: Project '$PROJECT_NAME' already exists at $PROJECT_DIR"
  echo "To reinitialize, remove it first: rm -rf $PROJECT_DIR"
  exit 1
fi

if [ ! -d "$TEMPLATE_DIR" ]; then
  echo "ERROR: Template not found at $TEMPLATE_DIR"
  exit 1
fi

# --- Create project directory ---

echo "Creating project: $PROJECT_NAME"
mkdir -p "$PROJECT_DIR"
cp -r "$TEMPLATE_DIR"/. "$PROJECT_DIR/"

# Remove template node_modules (fresh install needed per project)
rm -rf "$PROJECT_DIR/backend/node_modules"
rm -rf "$PROJECT_DIR/frontend/node_modules"

echo "  Template copied → $PROJECT_DIR"

# --- Initialize git (INSIDE project directory) ---

# CRITICAL: cd first, then git. Never run git from workspace root.
cd "$PROJECT_DIR"

# Remove any .git that might have been copied from template
rm -rf .git

git init -b "agent/$PROJECT_NAME"

# Create .gitignore if template didn't provide one at project root
if [ ! -f ".gitignore" ]; then
  cat > .gitignore << 'EOF'
node_modules/
**/node_modules/
dist/
.env
.env.local
*.log
npm-debug.log*
yarn-debug.log*
yarn-error.log*
.idea/
.vscode/
coverage/
.DS_Store

# Ralph temporary files
.ralph/prd.json
.ralph/progress.txt
.ralph/session-state.json
.ralph/failure-snapshot.json
.ralph/recovery-config.json
EOF
fi

# Add all files (node_modules excluded by .gitignore)
git add .
COMMIT_MSG="feat: initial project scaffold"
git commit -m "$COMMIT_MSG"

FILES_CHANGED=$(git diff --stat HEAD~1 2>/dev/null | tail -1)
echo "  Git initialized on branch: agent/$PROJECT_NAME"
echo "  Commit: $COMMIT_MSG"
echo "  $FILES_CHANGED"

echo ""
echo "Project '$PROJECT_NAME' ready at $PROJECT_DIR"
echo "Next: cd $PROJECT_DIR && npm install --workspaces"
