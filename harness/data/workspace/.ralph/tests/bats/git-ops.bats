#!/usr/bin/env bats
# git-ops.bats — Git operations integration tests

setup() {
  load helpers/common
  load helpers/fixtures
  _ralph_setup
}

teardown() {
  _ralph_teardown
}

# --- git_auto_commit ---

@test "git_auto_commit: commits changed files for a story" {
  init_git_repo "$TEST_RUNTIME_DIR"
  echo "new code" > "$TEST_RUNTIME_DIR/src.ts"
  result=$(ralph_cli git_auto_commit /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"story_id\":\"US-001\",\"story_title\":\"Setup project\"}")
  echo "$result" | jq -e '.committed == true'
  echo "$result" | jq -e '.files_changed > 0'
}

@test "git_auto_commit: no commit when no changes" {
  init_git_repo "$TEST_RUNTIME_DIR"
  result=$(ralph_cli git_auto_commit /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"story_id\":\"US-001\",\"story_title\":\"Setup project\"}")
  echo "$result" | jq -e '.committed == false'
  echo "$result" | jq -e '.files_changed == 0'
}

# --- git_ensure_gitignore ---

@test "git_ensure_gitignore: no-op (projects no longer have .ralph/)" {
  init_git_repo "$TEST_RUNTIME_DIR"
  result=$(ralph_cli git_ensure_gitignore /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  echo "$result" | jq -e '.updated == false'
}

@test "git_ensure_gitignore: no-op even when .ralph/ present" {
  init_git_repo "$TEST_RUNTIME_DIR"
  echo ".ralph/" > "$TEST_RUNTIME_DIR/.gitignore"
  result=$(ralph_cli git_ensure_gitignore /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  echo "$result" | jq -e '.updated == false'
}

# --- git_head_hash ---

@test "git_head_hash: returns valid 40-char hash" {
  init_git_repo "$TEST_RUNTIME_DIR"
  result=$(ralph_cli git_head_hash /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  hash=$(echo "$result" | jq -r '.hash')
  [ ${#hash} -eq 40 ]
}

# --- git_has_changes ---

@test "git_has_changes: false when clean" {
  init_git_repo "$TEST_RUNTIME_DIR"
  result=$(ralph_cli git_has_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  echo "$result" | jq -e '.has_changes == false'
}

@test "git_has_changes: true when dirty" {
  init_git_repo "$TEST_RUNTIME_DIR"
  echo "dirty" > "$TEST_RUNTIME_DIR/new-file.txt"
  result=$(ralph_cli git_has_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  echo "$result" | jq -e '.has_changes == true'
}

# --- git_archive_branch_change ---

@test "git_archive_branch_change: archives when branch changes" {
  create_sample_prd
  echo "feat/old-branch" > "$TEST_RUNTIME_DIR/.last-branch"
  mkdir -p "$TEST_RUNTIME_DIR/archives"
  result=$(ralph_cli git_archive_branch_change /dev/null \
    --input "{\"prd_file\":\"$TEST_RUNTIME_DIR/prd.json\",\"last_branch_file\":\"$TEST_RUNTIME_DIR/.last-branch\",\"archive_dir\":\"$TEST_RUNTIME_DIR/archives\"}")
  echo "$result" | jq -e '.archived == true'
  # prd.json should have been moved
  [ ! -f "$TEST_RUNTIME_DIR/prd.json" ]
}

@test "git_archive_branch_change: no archive when same branch" {
  create_sample_prd
  # Set last-branch to match current branch in prd.json
  echo "feat/test-branch" > "$TEST_RUNTIME_DIR/.last-branch"
  mkdir -p "$TEST_RUNTIME_DIR/archives"
  result=$(ralph_cli git_archive_branch_change /dev/null \
    --input "{\"prd_file\":\"$TEST_RUNTIME_DIR/prd.json\",\"last_branch_file\":\"$TEST_RUNTIME_DIR/.last-branch\",\"archive_dir\":\"$TEST_RUNTIME_DIR/archives\"}")
  echo "$result" | jq -e '.archived == false'
  # prd.json should still exist
  [ -f "$TEST_RUNTIME_DIR/prd.json" ]
}

# --- git_check_no_changes ---

@test "git_check_no_changes: detects no changes on clean repo" {
  init_git_repo "$TEST_RUNTIME_DIR"
  hash_file="$TEST_RUNTIME_DIR/.last-commit-hash"
  # First call writes hash
  ralph_cli git_check_no_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"last_commit_hash_file\":\"$hash_file\"}" >/dev/null
  # Second call should detect no changes
  result=$(ralph_cli git_check_no_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"last_commit_hash_file\":\"$hash_file\"}")
  echo "$result" | jq -e '.consecutive_no_changes_delta == 1'
}

@test "git_check_no_changes: detects changes after new commit" {
  init_git_repo "$TEST_RUNTIME_DIR"
  hash_file="$TEST_RUNTIME_DIR/.last-commit-hash"
  # First call writes hash
  ralph_cli git_check_no_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"last_commit_hash_file\":\"$hash_file\"}" >/dev/null
  # Make a commit
  echo "new" > "$TEST_RUNTIME_DIR/new.txt"
  git -C "$TEST_RUNTIME_DIR" add -A >/dev/null 2>&1
  git -C "$TEST_RUNTIME_DIR" commit -m "test" >/dev/null 2>&1
  # Now check
  result=$(ralph_cli git_check_no_changes /dev/null \
    --input "{\"project_dir\":\"$TEST_RUNTIME_DIR\",\"last_commit_hash_file\":\"$hash_file\"}")
  echo "$result" | jq -e '.has_changes == true'
}
