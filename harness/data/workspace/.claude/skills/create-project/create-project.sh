#!/bin/bash
# create-project.sh — Create a new project scaffold in the workspace
# Usage: .claude/skills/create-project/create-project.sh <project-name>
#
# CRITICAL: All git operations happen AFTER cd into the project directory.
# The agent runs from workspace root by default — this script prevents that mistake.

set -e

PROJECT_NAME="${1:?Usage: create-project.sh <project-name>}"

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PROJECT_DIR="$WORKSPACE_DIR/projects/$PROJECT_NAME"

# --- Validate ---

if [ -d "$PROJECT_DIR" ]; then
  echo "ERROR: Project '$PROJECT_NAME' already exists at $PROJECT_DIR"
  echo "To reinitialize, remove it first: rm -rf $PROJECT_DIR"
  exit 1
fi

# --- Create project directory ---

echo "Creating project: $PROJECT_NAME"
mkdir -p "$PROJECT_DIR"

# Scaffold: create .gitignore and README
cat > "$PROJECT_DIR/.gitignore" << 'GITIGNORE'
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
.DS_Store/
GITIGNORE

cat > "$PROJECT_DIR/README.md" << EOF
# $PROJECT_NAME

Project scaffold created by Harness.

## Next Steps

- Run \`harness run $PROJECT_NAME\` to start Ralph loop
EOF

echo "  Scaffold created → $PROJECT_DIR"

# --- Initialize git (INSIDE project directory) ---

cd "$PROJECT_DIR"

git init -b "agent/$PROJECT_NAME"

# Add all files (node_modules excluded by .gitignore)
git add .
COMMIT_MSG="feat: initial project scaffold"
git commit -m "$COMMIT_MSG"

echo "  Git initialized on branch: agent/$PROJECT_NAME"
echo "  Commit: $COMMIT_MSG"
echo ""
echo "Project '$PROJECT_NAME' ready at $PROJECT_DIR"
echo "Next: cd $PROJECT_DIR && harness run $PROJECT_NAME"
