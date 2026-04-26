#!/usr/bin/env bash
# fixtures.bash — Test fixtures for Ralph bats tests
#
# Source after common.bash:
#   load helpers/common
#   load helpers/fixtures

# Create minimal valid prd.json
create_sample_prd() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  cat > "$dir/prd.json" <<'EOF'
{
  "projectName": "test-project",
  "branchName": "feat/test-branch",
  "userStories": [
    {"id": "US-001", "title": "Setup project", "description": "Init and scaffold", "acceptanceCriteria": ["npm install completes", "Typecheck passes"], "passes": false},
    {"id": "US-002", "title": "Login page", "description": "Build login form", "acceptanceCriteria": ["form renders", "validation works"], "passes": false},
    {"id": "US-FINAL", "title": "Finalize", "description": "Archive and CI check", "acceptanceCriteria": ["CI passes"], "passes": false}
  ]
}
EOF
}

# Create prd.json with some stories already completed
create_partial_prd() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  cat > "$dir/prd.json" <<'EOF'
{
  "projectName": "test-project",
  "branchName": "feat/test-branch",
  "userStories": [
    {"id": "US-001", "title": "Setup project", "description": "Init and scaffold", "acceptanceCriteria": ["npm install completes", "Typecheck passes"], "passes": true},
    {"id": "US-002", "title": "Login page", "description": "Build login form", "acceptanceCriteria": ["form renders", "validation works"], "passes": false},
    {"id": "US-FINAL", "title": "Finalize", "description": "Archive and CI check", "acceptanceCriteria": ["CI passes"], "passes": false}
  ]
}
EOF
}

# Create invalid JSON file
create_invalid_prd() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  echo "{invalid json" > "$dir/prd.json"
}

# Create prd.json with empty descriptions
create_prd_empty_descriptions() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  cat > "$dir/prd.json" <<'EOF'
{
  "projectName": "test-project",
  "branchName": "feat/test-branch",
  "userStories": [
    {"id": "US-001", "title": "Setup", "description": "", "acceptanceCriteria": ["npm install", "typecheck passes"], "passes": false}
  ]
}
EOF
}

# Initialize session state via Python
create_session_state() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  local status="${2:-running}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" init_state "$dir/session-state.json" \
    --input "{\"project_name\":\"test\",\"project_dir\":\"$dir\",\"session_name\":\"ralph-test\",\"tool\":\"claude\",\"max_iterations\":10}" 2>/dev/null
  if [ "$status" != "running" ]; then
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" mark_session_status "$dir/session-state.json" \
      --input "{\"status\":\"$status\"}" 2>/dev/null
  fi
}

# Init a git repo in the given directory
init_git_repo() {
  local dir="$1"
  git init "$dir" >/dev/null 2>&1
  git -C "$dir" config user.email "test@test.com"
  git -C "$dir" config user.name "Test"
  echo "# README" > "$dir/README.md"
  git -C "$dir" add -A >/dev/null 2>&1
  git -C "$dir" commit -m "init" >/dev/null 2>&1
}

# Mark a story as completed in prd.json
mark_story_complete() {
  local dir="${1:-$TEST_RUNTIME_DIR}"
  local story_id="$2"
  local tmp="${dir}/prd.json.tmp"
  (
    flock -x 200
    jq --arg sid "$story_id" '.userStories |= map(if .id == $sid then . + {passes: true} else . end)' \
      "$dir/prd.json" > "$tmp" 2>/dev/null && mv "$tmp" "$dir/prd.json"
  ) 200>"${dir}/prd.json.lock"
}
