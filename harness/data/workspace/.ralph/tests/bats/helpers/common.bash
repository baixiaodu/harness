#!/usr/bin/env bash
# common.bash — Shared functions for Ralph bats tests
#
# Usage in .bats file:
#   load helpers/common
#
# Then in your setup():
#   _ralph_setup
#
# And in your teardown():
#   _ralph_teardown

# Resolve RALPH_TEMPLATES_DIR from the test file location
_ralph_resolve_dirs() {
  local test_dir
  test_dir="$(cd "$(dirname "${BATS_TEST_FILENAME:-$0}")" && pwd)"
  # .ralph/ is 3 levels up from tests/bats/
  RALPH_TEMPLATES_DIR="$(cd "$test_dir/../.." && pwd)"
  export RALPH_TEMPLATES_DIR
}

# Create isolated temp runtime directory
_ralph_setup() {
  _ralph_resolve_dirs

  TEST_RUNTIME_DIR="$(mktemp -d /tmp/ralph-bats-XXXXXX)"
  export TEST_RUNTIME_DIR
  export RALPH_RUNTIME_DIR="$TEST_RUNTIME_DIR"

  # Mock bin overrides real commands
  local mock_bin
  mock_bin="$(dirname "${BASH_SOURCE[0]}")/mock-bin"
  export PATH="$mock_bin:$PATH"
}

# Clean up temp directory
_ralph_teardown() {
  rm -rf "$TEST_RUNTIME_DIR"
}

# Call Python IPC bridge
ralph_cli() {
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" "$@"
}
