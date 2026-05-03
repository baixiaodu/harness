#!/bin/bash
# resolve.sh — Single source of truth for template directory resolution.
# Sourced by ralph.sh, ralph-phases.sh, ralph-overseer.sh, ralph-watchdog.sh,
# ralph-recovery.sh, and ralph-state.sh.
#
# Walks up from the provided directory looking for a location that contains
# BOTH ralph-state.sh AND lib/cli.py.

_ralph_resolve_templates() {
  local _dir="$1"
  for _depth in 0 1 2 3 4 5; do
    if [ -f "$_dir/ralph-state.sh" ] && [ -f "$_dir/lib/cli.py" ]; then
      echo "$_dir"
      return 0
    fi
    _dir="$(dirname "$_dir")"
  done
  # Fallback: return the first directory with ralph-state.sh (legacy behaviour)
  _dir="$1"
  for _depth in 0 1 2 3 4 5; do
    [ -f "$_dir/ralph-state.sh" ] && { echo "$_dir"; return 0; }
    _dir="$(dirname "$_dir")"
  done
  echo "$1"
}
