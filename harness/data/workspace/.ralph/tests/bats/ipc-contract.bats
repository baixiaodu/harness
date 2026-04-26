#!/usr/bin/env bats
# ipc-contract.bats — Verify Bash-Python IPC contract
#
# Tests that cli.py:
#   1. Returns valid JSON for existing commands
#   2. Exits 1 on missing/invalid --input
#   3. Exits 2 on state corruption (invalid schema)
#   4. Exits 3 on business logic error
#   5. Accepts stdin via --input -

setup() {
  load helpers/common
  load helpers/fixtures
  _ralph_setup
}

teardown() {
  _ralph_teardown
}

# --- Command returns valid JSON ---

@test "init_state returns valid JSON" {
  create_sample_prd
  result=$(ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" \
    --input "{\"project_name\":\"test\",\"project_dir\":\"$TEST_RUNTIME_DIR\",\"session_name\":\"ralph-test\",\"tool\":\"claude\",\"max_iterations\":10}")
  echo "$result" | jq -e '.session.status == "running"'
}

@test "load_state returns valid JSON after init" {
  create_sample_prd
  ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" \
    --input "{\"project_name\":\"test\",\"project_dir\":\"$TEST_RUNTIME_DIR\",\"session_name\":\"ralph-test\",\"tool\":\"claude\",\"max_iterations\":10}" >/dev/null
  result=$(ralph_cli load_state "$TEST_RUNTIME_DIR/session-state.json")
  echo "$result" | jq -e '.session.status == "running"'
}

@test "mark_session_status updates state correctly" {
  create_sample_prd
  ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" \
    --input "{\"project_name\":\"test\",\"project_dir\":\"$TEST_RUNTIME_DIR\",\"session_name\":\"ralph-test\",\"tool\":\"claude\",\"max_iterations\":10}" >/dev/null
  result=$(ralph_cli mark_session_status "$TEST_RUNTIME_DIR/session-state.json" \
    --input '{"status":"complete"}')
  echo "$result" | jq -e '.session.status == "complete"'
}

@test "get_disk_free_mb returns numeric value" {
  result=$(ralph_cli get_disk_free_mb "$TEST_RUNTIME_DIR")
  # Returns raw number (MB), not JSON object
  [ "$result" -gt 0 ] 2>/dev/null
}

@test "get_memory_free_mb returns numeric value" {
  result=$(ralph_cli get_memory_free_mb)
  # Returns raw number (MB), not JSON object
  [ "$result" -gt 0 ] 2>/dev/null
}

# --- Error exit codes ---

@test "cli.py exits 1 on invalid JSON --input" {
  run ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" \
    --input 'not-json'
  [ "$status" -eq 1 ]
}

@test "cli.py exits non-zero on unknown command" {
  run ralph_cli nonexistent_command "$TEST_RUNTIME_DIR"
  [ "$status" -ne 0 ]
}

@test "cli.py exits 2 on state corruption (invalid session-state.json)" {
  echo "{invalid" > "$TEST_RUNTIME_DIR/session-state.json"
  run ralph_cli load_state "$TEST_RUNTIME_DIR/session-state.json"
  [ "$status" -eq 2 ]
}

@test "cli.py exits non-zero on business logic error (invalid status transition)" {
  create_sample_prd
  ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" \
    --input "{\"project_name\":\"test\",\"project_dir\":\"$TEST_RUNTIME_DIR\",\"session_name\":\"ralph-test\",\"tool\":\"claude\",\"max_iterations\":10}" >/dev/null
  # Mark as complete first
  ralph_cli mark_session_status "$TEST_RUNTIME_DIR/session-state.json" \
    --input '{"status":"complete"}' >/dev/null
  # Now try to mark as running again (invalid transition from terminal state)
  run ralph_cli mark_session_status "$TEST_RUNTIME_DIR/session-state.json" \
    --input '{"status":"running"}'
  [ "$status" -ne 0 ]
}

# --- Stdin input ---

@test "cli.py accepts --input - for stdin" {
  create_sample_prd
  result=$(echo '{"project_name":"test","project_dir":"/tmp","session_name":"ralph-test","tool":"claude","max_iterations":10}' \
    | ralph_cli init_state "$TEST_RUNTIME_DIR/session-state.json" --input -)
  echo "$result" | jq -e '.session.status == "running"'
}

# --- workflow_validate_prd ---

@test "workflow_validate_prd returns ok:true for valid PRD" {
  create_sample_prd
  result=$(ralph_cli workflow_validate_prd "$TEST_RUNTIME_DIR/prd.json")
  echo "$result" | jq -e '.ok == true'
}

@test "workflow_validate_prd returns ok:false for story order violation" {
  cat > "$TEST_RUNTIME_DIR/prd.json" <<'EOF'
{
  "projectName": "test-project",
  "branchName": "feat/test",
  "userStories": [
    {"id": "US-001", "title": "First", "description": "First story", "acceptanceCriteria": ["done"], "passes": false},
    {"id": "US-002", "title": "Second", "description": "Second story", "acceptanceCriteria": ["done"], "passes": true}
  ]
}
EOF
  result=$(ralph_cli workflow_validate_prd "$TEST_RUNTIME_DIR/prd.json")
  echo "$result" | jq -e '.ok == false'
}

@test "workflow_validate_story_order returns ok:true for correct order" {
  create_sample_prd
  result=$(ralph_cli workflow_validate_story_order "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"current_story_id":"US-001"}')
  echo "$result" | jq -e '.ok == true'
}
