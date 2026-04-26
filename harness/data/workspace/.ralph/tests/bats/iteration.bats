#!/usr/bin/env bats
# iteration.bats — Iteration logic integration tests
# Tests: timeout resolution, counter management, story completion, death-loop, pause/resume

setup() {
  load helpers/common
  load helpers/fixtures
  _ralph_setup
}

teardown() {
  _ralph_teardown
}

# --- Timeout resolution ---

@test "iteration_resolve_timeout: default 900s for normal story" {
  create_sample_prd
  result=$(ralph_cli iteration_resolve_timeout "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"story_id":"US-001","story_title":"Login page","default_timeout":900,"long_timeout":1200}')
  echo "$result" | jq -e '.timeout_seconds == 900'
  echo "$result" | jq -e '.reason == "default"'
}

@test "iteration_resolve_timeout: scaffold detection extends to 1800s" {
  create_sample_prd
  result=$(ralph_cli iteration_resolve_timeout "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"story_id":"US-001","story_title":"初始化项目结构","default_timeout":900,"long_timeout":1200}')
  echo "$result" | jq -e '.timeout_seconds == 1800'
  echo "$result" | jq -e '.reason == "scaffold_detected"'
}

@test "iteration_resolve_timeout: US-FINAL gets 1200s" {
  create_sample_prd
  result=$(ralph_cli iteration_resolve_timeout "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"story_id":"US-FINAL","story_title":"Finalize","default_timeout":900,"long_timeout":1200}')
  echo "$result" | jq -e '.timeout_seconds == 1200'
  echo "$result" | jq -e '.reason == "us_final"'
}

# --- Counter management ---

@test "iteration_update_counter_success: resets all counters" {
  result=$(ralph_cli iteration_update_counter_success /dev/null \
    --input '{"counters":{"consecutive_timeouts":3,"consecutive_idle":2,"consecutive_no_changes":1,"consecutive_identical_error":5,"pause_cycles":0}}')
  echo "$result" | jq -e '.consecutive_timeouts == 0'
  echo "$result" | jq -e '.consecutive_idle == 0'
}

@test "iteration_update_counter_timeout: increments and detects halt at max" {
  # First timeout
  result=$(ralph_cli iteration_update_counter_timeout /dev/null \
    --input '{"counters":{"consecutive_timeouts":0,"consecutive_idle":0,"consecutive_no_changes":0,"consecutive_identical_error":0,"pause_cycles":0},"max_consecutive":3}')
  echo "$result" | jq -e '.consecutive_timeouts == 1'
  echo "$result" | jq -e '.should_halt == false'

  # Third timeout
  result=$(ralph_cli iteration_update_counter_timeout /dev/null \
    --input '{"counters":{"consecutive_timeouts":2,"consecutive_idle":0,"consecutive_no_changes":0,"consecutive_identical_error":0,"pause_cycles":0},"max_consecutive":3}')
  echo "$result" | jq -e '.consecutive_timeouts == 3'
  echo "$result" | jq -e '.should_halt == true'
}

@test "iteration_update_counter_idle: detects idle and triggers recovery" {
  # Quick iteration (<60s) with exit 0
  result=$(ralph_cli iteration_update_counter_idle /dev/null \
    --input '{"counters":{"consecutive_timeouts":0,"consecutive_idle":2,"consecutive_no_changes":0,"consecutive_identical_error":0,"pause_cycles":0},"exit_code":0,"duration":30,"idle_threshold":60,"max_consecutive":3}')
  echo "$result" | jq -e '.consecutive_idle == 3'
  echo "$result" | jq -e '.should_recover == true'
}

@test "iteration_update_counter_idle: resets on long iteration" {
  result=$(ralph_cli iteration_update_counter_idle /dev/null \
    --input '{"counters":{"consecutive_timeouts":0,"consecutive_idle":2,"consecutive_no_changes":0,"consecutive_identical_error":0,"pause_cycles":0},"exit_code":0,"duration":120,"idle_threshold":60,"max_consecutive":3}')
  echo "$result" | jq -e '.consecutive_idle == 0'
  echo "$result" | jq -e '.should_recover == false'
}

# --- Story completion detection ---

@test "iteration_detect_completions: detects newly completed stories" {
  create_partial_prd
  result=$(ralph_cli iteration_detect_completions "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"before_completed_ids":[]}')
  echo "$result" | jq -e '.has_new_completions == true'
  echo "$result" | jq -e '.newly_completed | index("US-001") != null'
}

@test "iteration_detect_completions: no completions when none new" {
  create_partial_prd
  result=$(ralph_cli iteration_detect_completions "$TEST_RUNTIME_DIR/prd.json" \
    --input '{"before_completed_ids":["US-001"]}')
  echo "$result" | jq -e '.has_new_completions == false'
  echo "$result" | jq -e '.newly_completed | length == 0'
}

# --- Death-loop detection ---

@test "iteration_check_death_loop: different errors produce different hashes" {
  hash_file="$TEST_RUNTIME_DIR/.error-hash"
  result1=$(ralph_cli iteration_check_death_loop /dev/null \
    --input "{\"exit_code\":1,\"output\":\"error A\",\"last_error_hash_file\":\"$hash_file\",\"max_consecutive\":3}")
  hash1=$(echo "$result1" | jq -r '.new_hash')

  result2=$(ralph_cli iteration_check_death_loop /dev/null \
    --input "{\"exit_code\":1,\"output\":\"error B\",\"last_error_hash_file\":\"$hash_file\",\"max_consecutive\":3}")
  hash2=$(echo "$result2" | jq -r '.new_hash')

  [ "$hash1" != "$hash2" ]
}

@test "iteration_check_death_loop: identical errors produce same hash" {
  hash_file="$TEST_RUNTIME_DIR/.error-hash"
  result1=$(ralph_cli iteration_check_death_loop /dev/null \
    --input "{\"exit_code\":1,\"output\":\"same error\",\"last_error_hash_file\":\"$hash_file\",\"max_consecutive\":3}")
  hash1=$(echo "$result1" | jq -r '.new_hash')

  result2=$(ralph_cli iteration_check_death_loop /dev/null \
    --input "{\"exit_code\":1,\"output\":\"same error\",\"last_error_hash_file\":\"$hash_file\",\"max_consecutive\":3}")
  hash2=$(echo "$result2" | jq -r '.new_hash')

  [ "$hash1" == "$hash2" ]
}

# --- Pause/resume ---

@test "iteration_check_pause: no pause when memory OK" {
  result=$(ralph_cli iteration_check_pause "$TEST_RUNTIME_DIR" \
    --input '{"free_mb":1000,"pause_cycles":0,"max_pause_cycles":10,"resume_threshold_mb":300}')
  echo "$result" | jq -e '.should_pause == false'
  echo "$result" | jq -e '.should_halt == false'
}

@test "iteration_check_pause: creates pause when memory low" {
  result=$(ralph_cli iteration_check_pause "$TEST_RUNTIME_DIR" \
    --input '{"free_mb":150,"pause_cycles":0,"max_pause_cycles":10,"resume_threshold_mb":300}')
  echo "$result" | jq -e '.should_pause == true'
}

@test "iteration_check_pause: resumes when memory recovers" {
  touch "$TEST_RUNTIME_DIR/.pause"
  result=$(ralph_cli iteration_check_pause "$TEST_RUNTIME_DIR" \
    --input '{"free_mb":400,"pause_cycles":2,"max_pause_cycles":10,"resume_threshold_mb":300}')
  echo "$result" | jq -e '.should_pause == false'
}

@test "iteration_check_pause: halts after max pause cycles" {
  touch "$TEST_RUNTIME_DIR/.pause"
  result=$(ralph_cli iteration_check_pause "$TEST_RUNTIME_DIR" \
    --input '{"free_mb":100,"pause_cycles":9,"max_pause_cycles":10,"resume_threshold_mb":300}')
  echo "$result" | jq -e '.should_halt == true'
}
