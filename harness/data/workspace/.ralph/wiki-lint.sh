#!/bin/bash
# wiki-lint.sh — Lightweight wiki health check for Ralph post-story hook
# Called from ralph.sh after each story commit. Checks index/pages consistency
# and broken cross-references. Outputs structured lines for logging.
#
# Usage: wiki-lint.sh [--json] <workspace_root>
#   --json            Output JSON instead of WIKI_*= lines
#   <workspace_root>  Path to workspace root (default: $WORKSPACE_ROOT env)
#
# Output lines (default):
#   WIKI_STATUS=<healthy|issues|no-wiki|no-index>
#   WIKI_PAGES=<count>
#   WIKI_INDEX_ENTRIES=<count>
#   WIKI_ORPHANS=<count>
#   WIKI_PHANTOMS=<count>
#   WIKI_BROKEN_REFS=<count>
#
# Output JSON (--json):
#   {"status":"...","pages":N,"index_entries":N,"orphans":N,"phantoms":N,"broken_refs":N,"issues":N}
#
# Exit: 0 = healthy/no-wiki, 1 = issues found

set -euo pipefail

JSON_MODE=false
if [ "${1:-}" = "--json" ]; then
  JSON_MODE=true
  shift
fi

WORKSPACE_ROOT="${1:-${WORKSPACE_ROOT:-}}"
# Prefer project-level wiki, fallback to workspace-level
WIKI_DIR="${PROJECT_DIR:+$PROJECT_DIR/wiki}"
[ ! -d "$WIKI_DIR" ] && WIKI_DIR="$WORKSPACE_ROOT/wiki"

# Guard: no wiki in this workspace
if [ ! -d "$WIKI_DIR" ]; then
  if [ "$JSON_MODE" = true ]; then
    echo '{"status":"no-wiki","pages":0,"index_entries":0,"orphans":0,"phantoms":0,"broken_refs":0,"issues":0}'
  else
    echo "WIKI_STATUS=no-wiki"
  fi
  exit 0
fi

WIKI_INDEX="$WIKI_DIR/index.md"
WIKI_PAGES="$WIKI_DIR/pages"
ISSUES=0

# --- Check 1: Index exists ---
if [ ! -f "$WIKI_INDEX" ]; then
  if [ "$JSON_MODE" = true ]; then
    echo '{"status":"no-index","pages":0,"index_entries":0,"orphans":0,"phantoms":0,"broken_refs":0,"issues":0}'
  else
    echo "WIKI_STATUS=no-index"
    echo "WIKI_PAGES=0"
    echo "WIKI_INDEX_ENTRIES=0"
    echo "WIKI_ORPHANS=0"
    echo "WIKI_PHANTOMS=0"
    echo "WIKI_BROKEN_REFS=0"
  fi
  exit 1
fi

# --- Gather counts ---
INDEX_ENTRIES=$(grep -c "^| \[" "$WIKI_INDEX" 2>/dev/null || echo 0)

PAGE_COUNT=0
if [ -d "$WIKI_PAGES" ]; then
  PAGE_COUNT=$(ls -1 "$WIKI_PAGES"/*.md 2>/dev/null | wc -l | tr -d ' ')
fi

# --- Check 2: Orphan pages (files not in index) ---
ORPHANS=0
if [ "$PAGE_COUNT" -gt 0 ] && [ -d "$WIKI_PAGES" ]; then
  for page in "$WIKI_PAGES"/*.md; do
    [ -f "$page" ] || continue
    filename=$(basename "$page")
    if ! grep -q "| \[.*\]($filename)" "$WIKI_INDEX" 2>/dev/null; then
      ORPHANS=$((ORPHANS + 1))
    fi
  done
fi

# --- Check 3: Phantom entries (index entries with no matching file) ---
PHANTOMS=0
if [ "$INDEX_ENTRIES" -gt 0 ]; then
  while IFS= read -r match; do
    [ -z "$match" ] && continue
    f="${match#(}"; f="${f%)}"
    [ -n "$f" ] && [ ! -f "$WIKI_PAGES/$f" ] && PHANTOMS=$((PHANTOMS + 1))
  done < <(grep -o '(../pages/[^)]*\.md)' "$WIKI_INDEX" 2>/dev/null || true)
fi

# --- Check 4: Broken cross-refs (related: targets with no file) ---
BROKEN_REFS=0
if [ -d "$WIKI_PAGES" ]; then
  for page in "$WIKI_PAGES"/*.md; do
    [ -f "$page" ] || continue
    while IFS= read -r line; do
      ref=$(echo "$line" | grep -oP '\(\K[^)]+' 2>/dev/null || true)
      [ -n "$ref" ] && [ ! -f "$WIKI_PAGES/$ref" ] && BROKEN_REFS=$((BROKEN_REFS + 1))
    done < <(sed -n '/^related:/,/^[a-z]/p' "$page" 2>/dev/null | grep '^  - ' || true)
  done
fi

# --- Report ---
ISSUES=$((ORPHANS + PHANTOMS + BROKEN_REFS))

if [ "$JSON_MODE" = true ]; then
  if [ ! -d "$WIKI_DIR" ]; then
    echo '{"status":"no-wiki","pages":0,"index_entries":0,"orphans":0,"phantoms":0,"broken_refs":0,"issues":0}'
    exit 0
  fi
  if [ ! -f "$WIKI_INDEX" ]; then
    echo '{"status":"no-index","pages":0,"index_entries":0,"orphans":0,"phantoms":0,"broken_refs":0,"issues":0}'
    exit 1
  fi
  if [ "$ISSUES" -gt 0 ]; then
    STATUS="issues"
    RC=1
  else
    STATUS="healthy"
    RC=0
  fi
  printf '{"status":"%s","pages":%d,"index_entries":%d,"orphans":%d,"phantoms":%d,"broken_refs":%d,"issues":%d}\n' \
    "$STATUS" "$PAGE_COUNT" "$INDEX_ENTRIES" "$ORPHANS" "$PHANTOMS" "$BROKEN_REFS" "$ISSUES"
  exit $RC
fi

echo "WIKI_PAGES=$PAGE_COUNT"
echo "WIKI_INDEX_ENTRIES=$INDEX_ENTRIES"
echo "WIKI_ORPHANS=$ORPHANS"
echo "WIKI_PHANTOMS=$PHANTOMS"
echo "WIKI_BROKEN_REFS=$BROKEN_REFS"
echo "WIKI_ISSUES=$ISSUES"

if [ "$ISSUES" -gt 0 ]; then
  echo "WIKI_STATUS=issues"
  exit 1
else
  echo "WIKI_STATUS=healthy"
  exit 0
fi
