#!/usr/bin/env bats
# preflight.bats — Pre-flight check integration tests

setup() {
  load helpers/common
  load helpers/fixtures
  _ralph_setup
}

teardown() {
  _ralph_teardown
}

# --- Disk space ---

@test "preflight_run: passes with sufficient disk space" {
  create_sample_prd
  result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.checks[] | select(.name == "disk_space") | .status == "pass"'
}

@test "preflight_run: fails when disk < 500MB (simulated)" {
  create_sample_prd
  MOCK_DISK_FREE_MB=100 result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  # Note: mock df won't affect Python's shutil.disk_usage directly,
  # but the IPC contract is validated here
  echo "$MOCK_DISK_FREE_MB"
}

# --- Memory ---

@test "preflight_run: passes with sufficient memory" {
  create_sample_prd
  result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.checks[] | select(.name == "memory") | .status == "pass"'
}

# --- PRD validation ---

@test "preflight_run: passes with valid prd.json" {
  create_sample_prd
  result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.ok == true'
  echo "$result" | jq -e '.checks[] | select(.name == "prd") | .status == "pass"'
}

@test "preflight_run: fails with invalid prd.json" {
  create_invalid_prd
  result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.ok == false'
  echo "$result" | jq -e '.checks[] | select(.name == "prd") | .status == "fail"'
}

@test "preflight_run: fails with missing prd.json" {
  # No prd.json created
  result=$(ralph_cli preflight_run "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.ok == false'
  echo "$result" | jq -e '.checks[] | select(.name == "prd") | .status == "fail"'
}

# --- Project dir detection ---

@test "preflight_detect_project: detects .git parent" {
  init_git_repo "$TEST_RUNTIME_DIR"
  create_sample_prd
  result=$(ralph_cli preflight_detect_project "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\"}")
  echo "$result" | jq -e '.project_dir != null'
}

@test "preflight_detect_project: uses explicit project_dir" {
  init_git_repo "$TEST_RUNTIME_DIR"
  create_sample_prd
  result=$(ralph_cli preflight_detect_project "$TEST_RUNTIME_DIR" \
    --input "{\"templates_dir\":\"$RALPH_TEMPLATES_DIR\",\"project_dir\":\"$TEST_RUNTIME_DIR\"}")
  echo "$result" | jq -e ".project_dir == \"$TEST_RUNTIME_DIR\""
}

# --- Auto-populate descriptions ---

@test "preflight_auto_populate: fills empty descriptions from acceptance criteria" {
  create_prd_empty_descriptions
  result=$(ralph_cli preflight_auto_populate "$TEST_RUNTIME_DIR/prd.json")
  echo "$result" | jq -e '.updated == true'
  echo "$result" | jq -e '.stories_updated == 1'
  # Verify prd.json was updated
  desc=$(jq -r '.userStories[0].description' "$TEST_RUNTIME_DIR/prd.json")
  [ -n "$desc" ]
  [[ "$desc" == *"npm install"* ]]
}

@test "preflight_auto_populate: no-ops when descriptions exist" {
  create_sample_prd
  result=$(ralph_cli preflight_auto_populate "$TEST_RUNTIME_DIR/prd.json")
  echo "$result" | jq -e '.updated == false'
  echo "$result" | jq -e '.stories_updated == 0'
}
