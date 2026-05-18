#!/bin/bash
# Multi-phase Ralph runner with God's Eye overseer
# Reads phases/manifest.json, runs each phase sequentially
# Launches overseer in background for continuous monitoring
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Directory resolution: separate templates from runtime state ---
# Walk up looking for a directory that has BOTH ralph-state.sh AND lib/cli.py.
# Templates live at workspace/.ralph/; runtime state at workspace/.ralph/projects/<name>/
# Use the shared resolution function
source "$SCRIPT_DIR/lib/resolve.sh"
RALPH_TEMPLATES_DIR="$(_ralph_resolve_templates "$SCRIPT_DIR")"

# Runtime directory = workspace/.ralph/projects/<project-name>/
# Respect RALPH_RUNTIME_DIR if already set by the orchestrator.
# First parse --manifest to get MANIFEST_FILE for runtime directory resolution
MANIFEST_FILE=""
for arg in "$@"; do
  if [ "$arg" = "--manifest" ]; then
    IN_MANIFEST=1
  elif [ -n "$IN_MANIFEST" ]; then
    MANIFEST_FILE="$arg"
    IN_MANIFEST=""
  fi
done

if [ -n "${RALPH_RUNTIME_DIR:-}" ]; then
  : # keep orchestrator-provided value
elif [ -n "${PROJECT_DIR:-}" ]; then
  RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR/projects/$(basename "$PROJECT_DIR")"
elif [ -n "$MANIFEST_FILE" ] && [ -f "$MANIFEST_FILE" ]; then
  # Extract project name from manifest.json "project" field.
  # Runtime state always lives at workspace/.ralph/projects/<name>/.
  MANIFEST_PROJECT=$(jq -r '.project // ""' "$MANIFEST_FILE" 2>/dev/null || echo "")
  if [ -n "$MANIFEST_PROJECT" ] && [ "$MANIFEST_PROJECT" != "null" ]; then
    RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR/projects/$MANIFEST_PROJECT"
  else
    # Fallback: derive project name from manifest path
    # manifest at .ralph/projects/<name>/phases/manifest.json
    MANIFEST_DIR="$(dirname "$(dirname "$MANIFEST_FILE")")"
    RALPH_RUNTIME_DIR="$MANIFEST_DIR"
  fi
else
  # Single-project layout: runtime state lives directly in templates dir
  if [ -f "$RALPH_TEMPLATES_DIR/state/prd.json" ] || [ -f "$RALPH_TEMPLATES_DIR/state/session-state.json" ]; then
    RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR"
  else
    RALPH_RUNTIME_DIR="$RALPH_TEMPLATES_DIR"
    echo "  [ralph] WARNING: Could not determine RALPH_RUNTIME_DIR. Using $RALPH_TEMPLATES_DIR (single-project mode)." >&2
  fi
fi
mkdir -p "$RALPH_RUNTIME_DIR" "$RALPH_RUNTIME_DIR/state" "$RALPH_RUNTIME_DIR/diagnostics" "$RALPH_RUNTIME_DIR/logs"

export RALPH_TEMPLATES_DIR RALPH_RUNTIME_DIR

# Get available memory including purgeable + speculative + inactive pages (Mac caches heavily)
# free + purgeable + speculative + inactive = realistic available memory.
# Must match health.py _macos_memory_free_mb() and overseer.py detect_memory_pressure().
_get_free_memory_mb() {
  vm_stat 2>/dev/null | awk '
    /page size of/ { page_size = $8 }
    /Pages free:/ { free_pages = $3 + 0 }
    /Pages purgeable:/ { purgeable_pages = $3 + 0 }
    /Pages speculative:/ { speculative_pages = $3 + 0 }
    /Pages inactive:/ { inactive_pages = $3 + 0 }
    END {
      if (page_size == "") page_size = 4096
      total_available = free_pages + purgeable_pages + speculative_pages + inactive_pages
      print int(total_available * page_size / 1024 / 1024)
    }
  ' 2>/dev/null || echo "0"
}

# Parse arguments
TOOL="claude"
MAX_ITERATIONS=10
MANIFEST=""

while [[ $# -gt 0 ]]; do
  case $1 in
    --tool)
      TOOL="$2"
      shift 2
      ;;
    --manifest)
      MANIFEST="$2"
      shift 2
      ;;
    *)
      if [[ "$1" =~ ^[0-9]+$ ]]; then
        MAX_ITERATIONS="$1"
      fi
      shift
      ;;
  esac
done

# Fallback to env var or hardcoded default if --manifest was not provided
# Note: MANIFEST_FILE may have been parsed earlier for RALPH_RUNTIME_DIR resolution
if [ -z "$MANIFEST" ] && [ -n "$MANIFEST_FILE" ]; then
  MANIFEST="$MANIFEST_FILE"
elif [ -z "$MANIFEST" ]; then
  MANIFEST="${MANIFEST_FILE:-$RALPH_TEMPLATES_DIR/phases/manifest.json}"
fi

PRD_FILE="$RALPH_RUNTIME_DIR/state/prd.json"
PROGRESS_FILE="$RALPH_RUNTIME_DIR/state/progress.txt"
STATE_FILE="$RALPH_RUNTIME_DIR/state/session-state.json"
LAST_BRANCH_FILE="$RALPH_RUNTIME_DIR/state/.last-branch"
OVERSEER_PID=""

# Derive project name: prefer env var, then PROJECT_DIR, then basename of RALPH_RUNTIME_DIR
if [ -n "${PROJECT_NAME:-}" ]; then
  : # already set by orchestrator
elif [ -n "${PROJECT_DIR:-}" ]; then
  PROJECT_NAME="$(basename "$PROJECT_DIR")"
else
  # RALPH_RUNTIME_DIR = workspace/.ralph/projects/<name>/; basename gives <name>
  PROJECT_NAME="$(basename "$RALPH_RUNTIME_DIR")"
fi
export PROJECT_NAME

# Generate a stable session ID for this multi-phase run
SESSION_ID="ralph-phases-${PROJECT_NAME}-$(date +%Y%m%d-%H%M%S)"

# --- Logging helper (mirrors ralph.sh) ---
_log_event() {
  local level="$1" scope="$2" event="$3" event_data="${4:-null}"
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" log_event "" \
    --input "{\"level\":\"$level\",\"scope\":\"$scope\",\"event\":\"$event\",\"session_id\":\"$SESSION_ID\",\"data\":$event_data}" \
    > /dev/null 2>&1 || true
}

# Source state management from templates
source "$RALPH_TEMPLATES_DIR/ralph-state.sh"

if [ ! -f "$MANIFEST" ]; then
  echo "ERROR: No phases/manifest.json found. Running single-phase mode."
  exec bash "$RALPH_TEMPLATES_DIR/ralph.sh" "$@"
  exit $?
fi

# --- Launch God's Eye overseer ---

launch_overseer() {
  local project_dir
  # Derive project dir from workspace + project name
  local _ws_root
  _ws_root="$(dirname "$RALPH_TEMPLATES_DIR")"
  project_dir="${PROJECT_DIR:-$_ws_root/projects/$PROJECT_NAME}"
  local project_name
  project_name="${PROJECT_NAME:-$(basename "$project_dir")}"

  # If project_name is "workspace" (we're at workspace/.ralph/), derive from PRD or manifest
  if [ "$project_name" = "workspace" ]; then
    # Try to extract project name from the active prd.json branch or first phase's pages
    if [ -f "$PRD_FILE" ]; then
      BRANCH=$(jq -r '.branchName // ""' "$PRD_FILE" 2>/dev/null || echo "")
      # branchName is like "feat/001-desc" or "agent/project-name" — extract project from agent branch
      if [[ "$BRANCH" == agent/* ]]; then
        project_name="${BRANCH#agent/}"
      fi
    fi
    # Fallback: find first project with prd.json in workspace/.ralph/projects/
    if [ "$project_name" = "workspace" ]; then
      for candidate in "$RALPH_TEMPLATES_DIR"/projects/*/; do
        if [ -f "$candidate/state/prd.json" ]; then
          project_name=$(basename "$candidate")
          break
        fi
      done
    fi
  fi

  echo ""
  echo "=== Launching God's Eye Overseer ==="
  echo "  Project: $project_name"
  echo "  Logging: .ralph/projects/$project_name/diagnostics/overseer.log"
  echo "  Status:  .ralph/projects/$project_name/diagnostics/overseer-status.json"
  echo ""

  # Launch in background
  nohup bash "$RALPH_TEMPLATES_DIR/ralph-overseer.sh" \
    --project-name "$project_name" \
    --check-interval 30 \
    --auto-heal \
    > "$RALPH_RUNTIME_DIR/diagnostics/overseer-output.log" 2>&1 &
  OVERSEER_PID=$!
  echo "  Overseer PID: $OVERSEER_PID"
  echo "=================================="
  echo ""
  _log_event "INFO" "ralph" "overseer_launched" "{\"pid\":$OVERSEER_PID,\"project\":\"$project_name\",\"check_interval\":30,\"auto_heal\":true}"
}

CLEAN_EXIT=false

cleanup_session_state() {
  # Update session state to reflect process termination.
  # Without this, session-state.json stays at status="running" indefinitely
  # after the process dies, causing overseer to never detect the failure.
  if [ "$CLEAN_EXIT" != "true" ] && [ -f "$STATE_FILE" ]; then
    state_mark_session_status "$STATE_FILE" "stopped" 2>/dev/null || true
    echo "  [session] State updated: status=stopped (process terminated)" >&2
  fi
}

cleanup_overseer() {
  if [ -n "$OVERSEER_PID" ] && kill -0 "$OVERSEER_PID" 2>/dev/null; then
    echo ""
    echo "  [overseer] Stopping overseer (PID: $OVERSEER_PID)"
    kill "$OVERSEER_PID" 2>/dev/null || true
    wait "$OVERSEER_PID" 2>/dev/null || true
    echo "  [overseer] Overseer stopped"
  fi
}

_full_cleanup() {
  cleanup_session_state
  cleanup_overseer
}

trap _full_cleanup EXIT INT TERM

# --- Pre-flight ---

# Normalize manifest fields: support both camelCase (ralph-phases native)
# and snake_case (legacy universal-plan output).
TOTAL_PHASES=$(jq '(.totalPhases // .total_phases // (.phases | length) // 0)' "$MANIFEST" 2>/dev/null || echo "0")
PLAN_TITLE=$(jq -r '(.planTitle // .plan_title // "Untitled Plan")' "$MANIFEST" 2>/dev/null || echo "Untitled Plan")
echo "=== Multi-phase Ralph Runner ==="
echo "Plan: $PLAN_TITLE"
echo "Total phases: $TOTAL_PHASES"
_log_event "INFO" "ralph" "multi_phase_start" "{\"plan\":\"$PLAN_TITLE\",\"total_phases\":$TOTAL_PHASES,\"tool\":\"$TOOL\",\"max_iterations\":$MAX_ITERATIONS}"

# Start the overseer
launch_overseer

# Resume from last completed phase (survives process death)
LAST_COMPLETED=$(jq '.lastCompletedPhase // 0' "$MANIFEST" 2>/dev/null || echo "0")
PHASE_NUM=$((LAST_COMPLETED + 1))

if [ "$LAST_COMPLETED" -gt 0 ]; then
  echo "  Resuming from phase $PHASE_NUM (phase $LAST_COMPLETED previously completed)"
  _log_event "INFO" "ralph" "multi_phase_resume" "{\"from_phase\":$PHASE_NUM,\"last_completed\":$LAST_COMPLETED}"
fi

# --- Generate initial ROADMAP.md (before first phase runs) ---
# ROADMAP lives in the project root, not inside .ralph/
ROADMAP_DIR="${PROJECT_DIR:-$WORKSPACE_ROOT/projects/$PROJECT_NAME}"
TMP_ROADMAP="${ROADMAP_DIR}/ROADMAP.md.tmp"
if [ -d "$ROADMAP_DIR" ]; then
  jq -r --arg project "$PROJECT_NAME" \
        --argjson last_completed "$(jq '.lastCompletedPhase // 0' "$MANIFEST")" \
        --argjson current_phase "$(jq '.currentPhase // 1' "$MANIFEST")" '
    def phase_num: (.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0") | tonumber) // 0;
    def phase_branch: .branchName // .branch_name // "agent/untitled";
    def phase_title: .title // .name // "Untitled";
    "# Roadmap — \(.planTitle // .plan_title // .name // "Untitled")\n\n" +
    "## Overview\n\n" +
    "| Field | Value |\n|-------|-------|\n" +
    "| Project | \($project) |\n" +
    "| Total Phases | \(.totalPhases // .total_phases // (.phases | length) // 0) |\n" +
    "| Execution | Ralph autonomous agent loop (tmux-based) |\n" +
    "| Strategy | Phase-by-phase sequential, each phase = independent feature branch |\n\n" +
    "## Phase Status\n\n" +
    "| # | Title | Branch | Status | Stories |\n" +
    "|---|-------|--------|--------|---------|\n" +
    (.phases | map(
      if phase_num <= $last_completed then
        "| \(phase_num) | \(phase_title) | `\(phase_branch)` | Done | — |"
      elif phase_num == $current_phase then
        "| \(phase_num) | \(phase_title) | `\(phase_branch)` | In Progress | — |"
      else
        "| \(phase_num) | \(phase_title) | `\(phase_branch)` | Pending | — |"
      end
    ) | join("\n")) +
    "\n\n*Auto-generated by ralph-phases.sh — do not edit manually.*\n"
  ' "$MANIFEST" > "$TMP_ROADMAP" && mv "$TMP_ROADMAP" "${ROADMAP_DIR}/ROADMAP.md"
  echo "  [roadmap] Generated initial ROADMAP.md in project root"
fi

# Ensure phases directory exists before writing phase files
mkdir -p "$RALPH_RUNTIME_DIR/phases"

# Initialize session state if it doesn't exist yet
if [ ! -f "$STATE_FILE" ]; then
  SESSION_NAME="ralph-${PROJECT_NAME}"
  # Extract current phase title from manifest for initial phase context (supports .number/.phase, .id="phase-N", .title/.name)
  PHASE_TITLE=$(jq -r --arg n "$PHASE_NUM" '.phases[] | select((.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber)) == ($n|tonumber)) | (.title // .name // "")' "$MANIFEST" 2>/dev/null || echo "")
  state_init "$STATE_FILE" "$PROJECT_NAME" "${PROJECT_DIR:-$RALPH_RUNTIME_DIR}" "$SESSION_NAME" "$TOOL" "$MAX_ITERATIONS" \
    "$PHASE_NUM" "$TOTAL_PHASES" "$PHASE_TITLE"
fi

# Circuit breaker: track consecutive phase failures where NO stories completed.
# A phase with partial progress (some stories done) is not a systemic failure.
# Only halt when multiple phases in a row produce zero completed stories,
# indicating a truly systemic issue (OOM, missing deps, etc.).
CONSECUTIVE_EMPTY_PHASE_FAILURES=0
CIRCUIT_HALT=false

# Use while-loop so dynamically added sub-phases (from auto-split) are visited
while [ "$PHASE_NUM" -le "$TOTAL_PHASES" ]; do
  PHASE_START_TIME=$(date -u +"%Y-%m-%dT%H:%M:%S" 2>/dev/null || date +%s)
  PHASE_PRD="$RALPH_RUNTIME_DIR/phases/phase-${PHASE_NUM}-prd.json"
  PHASE_PLAN="$RALPH_RUNTIME_DIR/phases/phase-${PHASE_NUM}-plan.md"
  # Fallback: subdirectory format
  [ -f "$RALPH_RUNTIME_DIR/phases/phase-${PHASE_NUM}/plan.md" ] && PHASE_PLAN="$RALPH_RUNTIME_DIR/phases/phase-${PHASE_NUM}/plan.md"

  # --- On-demand PRD conversion ---
  # P0 Safety: Never overwrite a manually edited prd.json.
  # Only auto-convert if: (a) prd.json doesn't exist, OR
  # (b) plan.md is newer than prd.json (plan was updated).
  CONVERSION_NEEDED=false
  if [ ! -f "$PHASE_PRD" ]; then
    CONVERSION_NEEDED=true
  elif [ -f "$PHASE_PLAN" ] && [ "$PHASE_PLAN" -nt "$PHASE_PRD" ]; then
    CONVERSION_NEEDED=true
    echo "  [phase-$PHASE_NUM] plan.md is newer than prd.json — regenerating"
  fi

  if [ "$CONVERSION_NEEDED" = true ] && [ -f "$PHASE_PLAN" ]; then
    echo "  [phase-$PHASE_NUM] Converting phase plan → prd.json (on-demand)"

    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" convert_plan_to_prd "$PHASE_PLAN" \
      --input "{\"phase_num\":$PHASE_NUM,\"total_phases\":$TOTAL_PHASES,\"project_name\":\"$PROJECT_NAME\"}" \
      > "$PHASE_PRD" 2>/dev/null

    STORY_COUNT=$(jq '.userStories | length' "$PHASE_PRD" 2>/dev/null || echo "0")
    if [ "$STORY_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [phase-$PHASE_NUM] Generated prd.json: $STORY_COUNT stories"
    else
      echo "  [phase-$PHASE_NUM] WARNING: No stories extracted from plan — skipping"
      PHASE_NUM=$((PHASE_NUM + 1))
      continue
    fi
  elif [ -f "$PHASE_PRD" ]; then
    echo "  [phase-$PHASE_NUM] Using existing prd.json (manually edited or previously generated)"
  fi

  # Guard: validate existing phase PRD is non-empty and valid JSON.
  # A 0-byte file from a previous failed conversion would be treated as valid
  # on re-run, causing garbage to be copied to state/prd.json.
  if [ -f "$PHASE_PRD" ] && { [ ! -s "$PHASE_PRD" ] || ! jq empty "$PHASE_PRD" 2>/dev/null; }; then
    echo "  [phase-$PHASE_NUM] WARNING: phase PRD is empty or invalid JSON — removing"
    rm -f "$PHASE_PRD"
  fi

  if [ ! -f "$PHASE_PRD" ]; then
    echo "WARNING: phase-${PHASE_NUM}-prd.json not found"

    # --- 3-level fallback (fault-tolerant phase switch) ---

    # Level 1: Try on-demand conversion from plan.md
    if [ -f "$PHASE_PLAN" ]; then
      echo "  [recovery-L1] Converting plan.md → prd.json for phase $PHASE_NUM"
      python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" convert_plan_to_prd "$PHASE_PLAN" \
        --input "{\"phase_num\":$PHASE_NUM,\"total_phases\":$TOTAL_PHASES,\"project_name\":\"$PROJECT_NAME\"}" \
        > "$PHASE_PRD" 2>/dev/null

      if [ -f "$PHASE_PRD" ] && jq -e '.userStories | length > 0' "$PHASE_PRD" >/dev/null 2>&1; then
        STORY_COUNT=$(jq '.userStories | length' "$PHASE_PRD")
        echo "  [recovery-L1] Success: $STORY_COUNT stories generated"
        cp "$PHASE_PRD" "$PRD_FILE"
        # Fall through to execution
      else
        rm -f "$PHASE_PRD"
        echo "  [recovery-L1] Conversion produced no stories — trying Level 2"
      fi
    fi

    # Level 2: Generate minimal prd.json from manifest tasks
    if [ ! -f "$PHASE_PRD" ] && [ -f "$MANIFEST" ]; then
      M_PHASE=$(jq --arg n "$PHASE_NUM" '.phases[] | select((.number // .phase // ((.id // "") | capture("phase-(?<n>[0-9]+)" ; "") | .n // "0" | tonumber)) == ($n|tonumber))' "$MANIFEST" 2>/dev/null || echo "")
      if [ -n "$M_PHASE" ]; then
        M_TITLE=$(echo "$M_PHASE" | jq -r '(.title // .name) // "Phase '"$PHASE_NUM"'"')
        M_BRANCH=$(echo "$M_PHASE" | jq -r '.branchName // .branch_name // "agent/'"$PROJECT_NAME"'"')
        M_DESC=$(echo "$M_PHASE" | jq -r '.description // .goal // ""')

        # Check if manifest has task IDs — convert to concrete stories
        M_TASKS=$(echo "$M_PHASE" | jq -r '.tasks // [] | if type == "array" then . else [] end')

        # Load stack rules from rules/ directory (extensible per project)
        STACK_RULES=$(python3 "$RALPH_TEMPLATES_DIR/lib/rule_loader.py" get-prompt-rules "$PROJECT_DIR" "$WORKSPACE_DIR/.claude/rules" 2>/dev/null || echo "")
        if [ -n "$STACK_RULES" ]; then
          STACK_RULES="\n\n## Stack Rules\n$STACK_RULES"
        fi

        echo "  [recovery-L2] Generating prd.json from manifest for phase $PHASE_NUM"

        if [ "$M_TASKS" != "[]" ] && [ "$M_TASKS" != "" ]; then
          # Convert task IDs into individual stories
          echo "$M_TASKS" | jq --arg title "$M_TITLE" \
                                 --arg branch "$M_BRANCH" \
                                 --arg desc "$M_DESC" \
                                 --arg stack_rules "$STACK_RULES" \
                                 --argjson num "$PHASE_NUM" \
                                 --argjson total "$TOTAL_PHASES" \
            '{
              title: $title,
              branchName: $branch,
              userStories: [
                . as $tasks | range(0; ($tasks | length)) | {
                  id: $tasks[.],
                  title: ("Implement " + $tasks[.] + " for " + $title),
                  description: ("Phase: " + $title + " — " + $desc + $stack_rules),
                  acceptanceCriteria: [
                    "Read the phase plan and understand the scope for " + $tasks[.],
                    "Implement the required functionality",
                    "Verify with typecheck and lint"
                  ],
                  priority: (. + 1),
                  passes: false
                },
                # Append a self-generating story if no tasks cover the full scope
                {
                  "id": "US-GEN-001",
                  "title": "Review and refine phase stories",
                  "description": "Review auto-generated stories and update prd.json with any missing work items.",
                  "acceptanceCriteria": [
                    "Verify all auto-generated stories cover the phase scope",
                    "Split any story that is too large (>5 acceptance criteria)",
                    "Mark this story as passes:true when review is complete"
                  ],
                  "priority": (($tasks | length) + 1),
                  "passes": false
                }
              ],
              phase: $num,
              totalPhases: $total
            }' > "$PHASE_PRD" 2>/dev/null
        else
          # No task IDs in manifest — generate self-generating story
          jq -n --arg title "$M_TITLE" \
                 --arg branch "$M_BRANCH" \
                 --arg desc "$M_DESC" \
                 --arg stack_rules "$STACK_RULES" \
                 --argjson num "$PHASE_NUM" \
                 --argjson total "$TOTAL_PHASES" \
            '{
              title: $title,
              branchName: $branch,
              userStories: [
                {
                  "id": "US-GEN-001",
                  "title": "Generate user stories for this phase",
                  "description": ("Phase: " + $title + "\nDescription: " + $desc + $stack_rules + "\n\nAction: Read the project context, understand the phase scope, and update this prd.json with concrete user stories. Then mark this story as passes:true so the next iteration picks up real work.\n\nCRITICAL: Keep stories SMALL and FOCUSED. Each story must be completable within ~15 minutes (one timeout window). Rules:\n- Maximum 5 acceptance criteria per story\n- One story = one endpoint, one page, one component, or one config file\n- If a feature spans multiple subsystems, split it\n- Avoid stories like 'Implement all CRUD operations' — these WILL timeout"),
                  "acceptanceCriteria": [
                    "Update prd.json with concrete user stories (aim for 3-7 stories per phase)",
                    "Each story has: id, title, description, acceptanceCriteria (≤5), priority, passes:false",
                    "Each story is small enough to complete in one iteration (~15 min)",
                    "Mark this US-GEN story as passes:true after adding stories"
                  ],
                  "priority": 0,
                  "passes": false
                }
              ],
              phase: $num,
              totalPhases: $total
            }' > "$PHASE_PRD" 2>/dev/null
        fi

        if [ -f "$PHASE_PRD" ] && jq -e '.userStories | length > 0' "$PHASE_PRD" >/dev/null 2>&1; then
          echo "  [recovery-L2] Skeleton created: $PHASE_PRD"
          cp "$PHASE_PRD" "$PRD_FILE"
          PHASE_TITLE="$M_TITLE"
          PHASE_BRANCH="$M_BRANCH"
        else
          rm -f "$PHASE_PRD"
          echo "  [recovery-L2] Failed — trying Level 3"
        fi
      fi
    fi

    # Level 3: Skip phase gracefully (don't crash the entire session)
    if [ ! -f "$PHASE_PRD" ]; then
      echo "  [recovery-L3] Cannot generate prd.json for phase $PHASE_NUM — skipping"
      echo "  [recovery-L3] This phase will need manual intervention"
      _log_event "WARN" "ralph" "phase_skipped" "{\"phase\":$PHASE_NUM,\"total_phases\":$TOTAL_PHASES,\"reason\":\"prd_generation_failed_all_levels\"}"
      PHASE_NUM=$((PHASE_NUM + 1))
      continue
    fi
  fi

  PHASE_TITLE=$(jq -r '.title' "$PHASE_PRD")
  PHASE_BRANCH=$(jq -r '.branchName' "$PHASE_PRD")

  echo ""
  echo "============================================================"
  echo "  Phase $PHASE_NUM/$TOTAL_PHASES: $PHASE_TITLE"
  echo "  Branch: $PHASE_BRANCH"
  echo "============================================================"
  _log_event "INFO" "ralph" "phase_start" "{\"phase\":$PHASE_NUM,\"total_phases\":$TOTAL_PHASES,\"title\":\"$PHASE_TITLE\",\"branch\":\"$PHASE_BRANCH\"}"

  # --- Ensure feature branch exists from main ---
  # Each phase gets its own feature branch; agent commits directly to it.
  # Phase end merges --no-ff back to main so next phase builds on the full history.
  if [ -d "$PROJECT_DIR/.git" ]; then
    echo "  [git] Ensuring main branch exists..."
    python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_ensure_main_branch /dev/null \
      --input "{\"project_dir\":\"$PROJECT_DIR\"}" 2>/dev/null || true

    echo "  [git] Creating feature branch: $PHASE_BRANCH from main"
    FB_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_create_feature_branch /dev/null \
      --input "{\"project_dir\":\"$PROJECT_DIR\",\"branch_name\":\"$PHASE_BRANCH\",\"base_branch\":\"main\"}" 2>/dev/null || echo '{"ok":false}')
    if echo "$FB_RESULT" | jq -e '.ok' > /dev/null 2>&1; then
      FB_CREATED=$(echo "$FB_RESULT" | jq -r '.created // false')
      if [ "$FB_CREATED" = "true" ]; then
        echo "  [git] Feature branch $PHASE_BRANCH created from main"
      else
        echo "  [git] Feature branch $PHASE_BRANCH already exists — checked out"
      fi
    else
      echo "  [git] WARNING: Failed to create feature branch $PHASE_BRANCH"
    fi
  fi

  # --- Archive previous phase's prd.json before overwriting ---
  # Prevents cross-phase contamination: if Phase 1 failed and left prd.json,
  # copying Phase 2's PRD on top would lose Phase 1's state.
  if [ -f "$PRD_FILE" ] && [ -s "$PRD_FILE" ]; then
    PREV_PHASE_NUM=$(jq -r '.phase // empty' "$PRD_FILE" 2>/dev/null || echo "")
    if [ -n "$PREV_PHASE_NUM" ] && [ "$PREV_PHASE_NUM" != "$PHASE_NUM" ]; then
      PREV_ARCHIVE="$RALPH_RUNTIME_DIR/archives/$(date +%Y-%m-%d)/phase-${PREV_PHASE_NUM}-leftover"
      mkdir -p "$PREV_ARCHIVE"
      cp "$PRD_FILE" "$PREV_ARCHIVE/prd.json"
      [ -f "$PROGRESS_FILE" ] && cp "$PROGRESS_FILE" "$PREV_ARCHIVE/progress.txt"
      echo "  [archive] Saved Phase $PREV_PHASE_NUM leftover before overwriting with Phase $PHASE_NUM"
    fi
  fi

  # --- Append US-FINAL (phase completion ritual) ---
  # US-FINAL handles archive, feature branch creation, and CI verification.
  # Delegated to Python for atomic write and idempotency.
  if [ -f "$PHASE_PRD" ]; then
    US_FINAL_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" phase_ensure_us_final "$PHASE_PRD" \
      --input "{\"prd_path\":\"$PHASE_PRD\",\"project_name\":\"$PROJECT_NAME\",\"branch_name\":\"$BRANCH_NAME\",\"phase_num\":$PHASE_NUM}" \
      2>/dev/null || echo '{"appended": false}')
    US_FINAL_APPENDED=$(echo "$US_FINAL_RESULT" | jq -r '.appended // false')
    if [ "$US_FINAL_APPENDED" = "true" ]; then
      echo "  [phase-$PHASE_NUM] Appended US-FINAL"
    fi
  fi

  # Copy phase PRD to active prd.json
  cp "$PHASE_PRD" "$PRD_FILE"

  # Defensive: verify the copy succeeded and the PRD is valid JSON
  if [ ! -f "$PRD_FILE" ] || ! jq -e '.userStories' "$PRD_FILE" >/dev/null 2>&1; then
    echo "CRITICAL: Phase $PHASE_NUM PRD copy failed — $PRD_FILE is missing or invalid"
    _log_event "CRITICAL" "ralph" "prd_copy_failed" "{\"phase\":$PHASE_NUM,\"source\":\"$PHASE_PRD\",\"dest\":\"$PRD_FILE\"}"
    PHASE_NUM=$((PHASE_NUM + 1))
    continue
  fi

  # Mark the new branch as the active last-branch BEFORE invoking ralph.sh.
  # Without this, ralph.sh's archive_on_branch_change sees a stale OLD branch in
  # LAST_BRANCH_FILE and treats the freshly-copied NEW PRD as cross-branch
  # leftover — moving it to archives/<OLD-branch>/ and leaving prd.json missing.
  # PENDING_CHECK then jq-fails silently, returning 0, and the phase exits with
  # the false claim "All stories already complete". Writing LAST_BRANCH_FILE
  # here makes the archive a no-op for intentional phase transitions.
  if [ -n "$PHASE_BRANCH" ]; then
    echo "$PHASE_BRANCH" > "$LAST_BRANCH_FILE"
  fi

  # --- Carry forward deferred stories from previous phase ---
  # Re-inject stories that were skipped (not truly completed) into the current phase
  # so they get another chance. Controlled by RALPH_CARRY_FORWARD (default: true).
  if [ "${RALPH_CARRY_FORWARD:-true}" = "true" ] && [ -f "$PRD_FILE" ]; then
    # Find the most recent previous phase archive
    _CARRY_SRC=""
    # Phase 1 has no predecessors — skip carry-forward search to avoid `seq 0 -1 1` error
    [ "$PHASE_NUM" -le 1 ] && _CARRY_SRC="" || {
    for _prev_n in $(seq $((PHASE_NUM - 1)) -1 1); do
      _candidate="$RALPH_RUNTIME_DIR/archives/$(date +%Y-%m-%d)/phase-${_prev_n}-leftover/prd.json"
      [ ! -f "$_candidate" ] && _candidate="$RALPH_RUNTIME_DIR/archives/$(date +%Y-%m-%d)/phase-${_prev_n}-partial-complete-agent-$(jq -r '.branchName // "unknown"' "$MANIFEST" 2>/dev/null | sed 's|agent/||')/prd.json"
      if [ -f "$_candidate" ]; then
        _CARRY_SRC="$_candidate"
        break
      fi
    done
    if [ -n "$_CARRY_SRC" ]; then
      CARRY_FORWARD=$(jq -c '[.userStories[] | select(.skipped == true and (.skipStatus // "deferred") == "deferred")]' "$_CARRY_SRC" 2>/dev/null || echo "[]")
      CARRY_COUNT=$(echo "$CARRY_FORWARD" | jq 'length')
      if [ "$CARRY_COUNT" -gt 0 ] 2>/dev/null; then
        echo "  [carry-forward] Re-injecting $CARRY_COUNT deferred stories from previous phase"
        # Reset status: clear skipped/passes/skipReason/skipStatus
        CARRY_CLEAN=$(echo "$CARRY_FORWARD" | jq '[.[] | .skipped = false | .passes = false | del(.skipReason) | del(.skipStatus)]')
        # Rename IDs to avoid collisions with current phase stories
        CARRY_RENAMED=$(echo "$CARRY_CLEAN" | jq --argjson phase "$PHASE_NUM" '
          [.[] | .id = (.id + "-P" + ($phase | tostring))]
        ')
        state_prd_add_stories "$PRD_FILE" "$CARRY_RENAMED"
        echo "  [carry-forward] Added $CARRY_COUNT stories (renamed with -P${PHASE_NUM} suffix)"
        _log_event "INFO" "ralph" "carry_forward" "{\"phase\":$PHASE_NUM,\"carried\":$CARRY_COUNT}"
      fi
    fi
    }
  fi

  # --- Workflow guard: validate phase PRD story order ---
  PHASE_PRD_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" workflow_validate_prd "$PRD_FILE" 2>/dev/null || echo '{"ok":true}')
  PHASE_PRD_OK=$(echo "$PHASE_PRD_CHECK" | jq -r '.ok // true')
  if [ "$PHASE_PRD_OK" != "true" ]; then
    PHASE_VIOLATION=$(echo "$PHASE_PRD_CHECK" | jq -r '.violation // "Unknown PRD violation"')
    echo "CRITICAL: Phase $PHASE_NUM PRD has story order violation"
    echo "  → $PHASE_VIOLATION"
    _log_event "CRITICAL" "ralph" "phase_prd_order_violation" \
      "{\"phase\":$PHASE_NUM,\"violation\":\"$PHASE_VIOLATION\"}"
    # Continue to next phase instead of halting entire multi-phase run
    PHASE_NUM=$((PHASE_NUM + 1))
    continue
  fi

  # Reset progress for this phase — archive old file, create fresh (append-only safe)
  # Preserve Codebase Patterns section from previous phase for cross-phase continuity.
  _CARRY_PATTERNS=""
  if [ -f "$PROGRESS_FILE" ]; then
    ARCHIVE_PROGRESS_DIR="$ARCHIVE_DIR/phase-$((PHASE_NUM-1))"
    mkdir -p "$ARCHIVE_PROGRESS_DIR" 2>/dev/null || true
    # Extract Codebase Patterns before archiving
    _CARRY_PATTERNS=$(sed -n '/^## Codebase Patterns/,/^## \|^---$/p' "$PROGRESS_FILE" 2>/dev/null | head -50 || true)
    mv "$PROGRESS_FILE" "$ARCHIVE_PROGRESS_DIR/progress.txt" 2>/dev/null || true
  fi
  echo "# Ralph Progress Log - Phase $PHASE_NUM: $PHASE_TITLE" > "$PROGRESS_FILE"
  echo "Started: $(date)" >> "$PROGRESS_FILE"
  echo "Branch: $PHASE_BRANCH" >> "$PROGRESS_FILE"
  echo "---" >> "$PROGRESS_FILE"
  if [ -n "$_CARRY_PATTERNS" ]; then
    echo "$_CARRY_PATTERNS" >> "$PROGRESS_FILE"
    echo "---" >> "$PROGRESS_FILE"
    echo "  [progress] Carried forward Codebase Patterns from previous phase"
  fi

  # Run Ralph for this phase
  state_set_phase "$STATE_FILE" "$PHASE_NUM" "$TOTAL_PHASES" "$PHASE_TITLE"
  echo "  Phase context updated in session state"

  # Reset currentStory and pendingStories from the new phase's prd.json.
  # Prevents carrying over the previous phase's currentStory, which causes
  # the agent to start on the wrong story.
  python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" reset_for_phase "$STATE_FILE" \
    --input "{\"prd_path\":\"$PRD_FILE\"}" >/dev/null 2>&1 || true
  echo "  Session state reset for Phase $PHASE_NUM"

  # Infrastructure and complex phases need more iterations
  # Multiplier allows env-var tuning (default 1.5x gives more room per phase)
  RALPH_PHASE_ITER_MULTIPLIER="${RALPH_PHASE_ITER_MULTIPLIER:-1.5}"
  if [ "$PHASE_NUM" -le 2 ]; then
    BASE_ITER=25  # Auth and infra phases need more iterations
  elif [ "$PHASE_NUM" -le 5 ]; then
    BASE_ITER=20  # Page implementation phases
  else
    BASE_ITER=15  # Integration and QA phases
  fi
  MAX_ITER=$(python3 -c "import math; print(int($BASE_ITER * $RALPH_PHASE_ITER_MULTIPLIER))" 2>/dev/null || echo "$BASE_ITER")
  [ "$MAX_ITER" -lt "$BASE_ITER" ] && MAX_ITER=$BASE_ITER
  echo "  Max iterations for phase $PHASE_NUM: $MAX_ITER (base=$BASE_ITER, multiplier=$RALPH_PHASE_ITER_MULTIPLIER)"

  # Clean up stale .pause marker from previous phase (memory pressure)
  # Without this, a phase that entered memory-pressure pause would leave
  # .pause behind, causing the next phase to immediately re-pause.
  rm -f "$RALPH_RUNTIME_DIR/state/.pause"

  # Run Ralph — retry loop: if phase completes but next PRD needs generation,
  # the outer while-loop will regenerate and re-run. If ralph.sh exits cleanly
  # with all stories done, we advance. If it hits max-iterations with pending
  # stories, the auto-split logic below handles it.
  set +e
  bash "$RALPH_TEMPLATES_DIR/ralph.sh" --tool claude $MAX_ITER
  PHASE_EXIT=$?
  set -e

  # Check overseer for skipped stories
  # Alerts are written by overseer to RALPH_RUNTIME_DIR/diagnostics/.alerts
  ALERT_FILE="$RALPH_RUNTIME_DIR/diagnostics/.alerts"
  if [ -f "$ALERT_FILE" ]; then
    SKIPPED_COUNT=$(grep -c "|stuck_story\||spinning\||story_too_large" "$ALERT_FILE" 2>/dev/null || echo "0")
    if [ "$SKIPPED_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [overseer] $SKIPPED_COUNT story(ies) were auto-skipped — review before merging"
    fi
  fi

  if [ $PHASE_EXIT -eq 0 ]; then
    echo "Phase $PHASE_NUM completed successfully!"
    _log_event "INFO" "ralph" "phase_complete" "{\"phase\":$PHASE_NUM,\"title\":\"$PHASE_TITLE\",\"exit_code\":$PHASE_EXIT}"
  else
    echo "Phase $PHASE_NUM completed with exit code $PHASE_EXIT (may have hit max iterations)"
    _log_event "WARN" "ralph" "phase_failed" "{\"phase\":$PHASE_NUM,\"title\":\"$PHASE_TITLE\",\"exit_code\":$PHASE_EXIT}"

    # --- Phase exhaustion auto-split (Layer 4 Recovery) ---
    # Check if there are still pending stories
    PENDING_COUNT=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "")
    if [ -z "$PENDING_COUNT" ]; then
      # Fallback: count from session-state.json (camelCase pendingStories)
      PENDING_COUNT=$(jq '.pendingStories | length' "$STATE_FILE" 2>/dev/null || echo "0")
    fi

    if [ "$PENDING_COUNT" -gt 0 ] 2>/dev/null; then
      echo "  [phase-exhaust] $PENDING_COUNT stories still pending after phase $PHASE_NUM"

      # Write phase-failure.json for implement to detect on next run
      PENDING_STORIES_JSON=$(jq -c '[.userStories[] | select(.passes == false) | {id, title}]' "$PRD_FILE" 2>/dev/null || echo "[]")

      # Grab last error lines from the most recent ralph log for diagnostics
      LATEST_RALPH_LOG=$(ls -t "$RALPH_RUNTIME_DIR"/logs/ralph-*.log 2>/dev/null | head -1)
      LAST_ERROR_LINES=""
      if [ -n "$LATEST_RALPH_LOG" ] && [ -f "$LATEST_RALPH_LOG" ]; then
        LAST_ERROR_LINES=$(grep -E "(ERROR|Traceback|ImportError|ModuleNotFoundError|CRITICAL|FAIL)" "$LATEST_RALPH_LOG" 2>/dev/null | tail -n 5 | sed 's/"/\\"/g' | tr '\n' ' ' || true)
      fi

      cat > "$RALPH_RUNTIME_DIR/phases/phase-failure-${PHASE_NUM}.json" << PHASE_EOF
{
  "phase": $PHASE_NUM,
  "title": "$PHASE_TITLE",
  "exitCode": $PHASE_EXIT,
  "pendingStories": $PENDING_STORIES_JSON,
  "pendingCount": $PENDING_COUNT,
  "timestamp": "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")",
  "recommendation": "$([ "$PENDING_COUNT" -le 3 ] && echo "split_remaining" || echo "redefine_prd")",
  "logFile": "${LATEST_RALPH_LOG:-}",
  "lastError": "${LAST_ERROR_LINES:-}"
}
PHASE_EOF

      # --- Circuit breaker: halt if N consecutive phases fail with zero progress ---
      # A phase that completed some stories is not a systemic failure —
      # it made progress even if it didn't finish everything.
      # Only count phases where NO non-US-GEN stories completed.
      COMPLETED_IN_PHASE=$(jq '[.userStories[] | select(.passes == true and (.id | startswith("US-GEN") | not))] | length' "$PRD_FILE" 2>/dev/null || echo "0")
      if [ "$COMPLETED_IN_PHASE" -eq 0 ] 2>/dev/null; then
        CONSECUTIVE_EMPTY_PHASE_FAILURES=$((CONSECUTIVE_EMPTY_PHASE_FAILURES + 1))
      else
        # Phase made progress — reset counter
        CONSECUTIVE_EMPTY_PHASE_FAILURES=0
      fi

      if [ "$CONSECUTIVE_EMPTY_PHASE_FAILURES" -ge 3 ] 2>/dev/null; then
        echo ""
        echo "CRITICAL: $CONSECUTIVE_EMPTY_PHASE_FAILURES consecutive phases with zero completed stories"
        echo "  No progress across multiple phases — likely a systemic issue (OOM, missing deps, etc.)."
        echo "  Halting multi-phase runner to prevent infinite loop."
        _log_event "CRITICAL" "ralph" "circuit_breaker_halt" \
          "{\"consecutive_failures\":$CONSECUTIVE_EMPTY_PHASE_FAILURES,\"completed_in_phase\":$COMPLETED_IN_PHASE}"
        CIRCUIT_HALT=true
      fi

      # If ≤3 stories remaining, group them into a single sub-phase
      # (prevents plan fragmentation: 3 pending stories → 1 extra phase, not 3)
      if [ "$PENDING_COUNT" -le 3 ] 2>/dev/null; then
        echo "  [phase-exhaust] Grouping $PENDING_COUNT remaining stories into one sub-phase"

        SUB_PHASE_NUM=$((TOTAL_PHASES + 1))
        # Build a combined title from pending story IDs
        COMBINED_TITLE=$(echo "$PENDING_STORIES_JSON" | jq -r 'map(.id) | join(" + ")')

        jq --argjson pending "$PENDING_STORIES_JSON" \
           --arg branch "$PHASE_BRANCH" \
           --argjson num "$SUB_PHASE_NUM" \
           --argjson total "$((TOTAL_PHASES + 1))" \
           --arg title "$COMBINED_TITLE" \
           '{
             title: ("Auto-split: " + $title),
             branchName: $branch,
             userStories: [.userStories[] | select(.id as $sid | $pending | map(.id) | index($sid)) | . + {passes: false}],
             phase: $num,
             totalPhases: $total
           }' "$PRD_FILE" > "$RALPH_RUNTIME_DIR/phases/phase-${SUB_PHASE_NUM}-prd.json" 2>/dev/null || true

        echo "  [phase-exhaust] Created sub-phase $SUB_PHASE_NUM: $COMBINED_TITLE"

        # Update manifest to include one new sub-phase
        jq --argjson total "$((TOTAL_PHASES + 1))" '.totalPhases = $total' \
          "$MANIFEST" > "${MANIFEST}.tmp" && mv "${MANIFEST}.tmp" "$MANIFEST" 2>/dev/null || true

        echo "  [phase-exhaust] Updated manifest: total phases now $((TOTAL_PHASES + 1))"
        _log_event "INFO" "ralph" "phase_auto_split" "{\"phase\":$PHASE_NUM,\"pending_count\":$PENDING_COUNT,\"new_total_phases\":$((TOTAL_PHASES + 1))}"
      else
        echo "  [phase-exhaust] Too many pending stories ($PENDING_COUNT) — recommend redefining PRD with smaller stories"
        _log_event "WARN" "ralph" "phase_exhaust" "{\"phase\":$PHASE_NUM,\"pending_count\":$PENDING_COUNT,\"recommendation\":\"redefine_prd\"}"
      fi
    fi
  fi

  # Mark phase as completed in manifest (survives process death)
  # CRITICAL: Exclude US-FINAL stories from the completion check.
  # US-FINAL is always last and handles archive/branch/CI — if it hasn't run yet,
  # we still want to advance to the next phase. The next phase's US-FINAL will
  # create its own feature branch with all previous phases' work included.
  PENDING_NON_FINAL=$(jq '[.userStories[] | select(.passes == false and (.id | startswith("US-FINAL") | not))] | length' "$PRD_FILE" 2>/dev/null || echo "")
  # Fallback: if PRD_FILE was archived by US-FINAL, read from session state (camelCase)
  if [ -z "$PENDING_NON_FINAL" ]; then
    PENDING_NON_FINAL=$(jq '[.pendingStories[] | select(startswith("US-FINAL") | not)] | length' "$STATE_FILE" 2>/dev/null || echo "0")
  fi

  # Safety: If phase failed and PRD is unreadable, PENDING_NON_FINAL is unreliable.
  # Don't auto-advance on corrupted state — halt for manual intervention.
  if [ $PHASE_EXIT -ne 0 ] && { [ ! -s "$PRD_FILE" ] || ! jq -e '.userStories' "$PRD_FILE" >/dev/null 2>&1; }; then
    echo "  [manifest] Phase $PHASE_NUM failed with unreadable prd.json — halting to prevent false completion"
    _log_event "CRITICAL" "ralph" "phase_halt_corrupted_prd" "{\"phase\":$PHASE_NUM,\"exit_code\":$PHASE_EXIT}"
    _last_done=$(jq -r '.lastCompletedPhase // 0' "$MANIFEST" 2>/dev/null || echo "0")
    state_manifest_update_phase "$MANIFEST" "$PHASE_NUM" "$_last_done"
    ARCHIVE_DATE=$(date +%Y-%m-%d)
    ARCHIVE_FOLDER="$RALPH_RUNTIME_DIR/archives/$ARCHIVE_DATE/phase-${PHASE_NUM}-halted"
    mkdir -p "$ARCHIVE_FOLDER"
    [ -f "$PRD_FILE" ] && cp "$PRD_FILE" "$ARCHIVE_FOLDER/prd.json"
    [ -f "$PROGRESS_FILE" ] && cp "$PROGRESS_FILE" "$ARCHIVE_FOLDER/progress.txt"
    break
  fi

  # --- Phase issue detection (P1-5) ---
  # Warn if phase appears complete but has pending non-US-FINAL stories
  PHASE_ISSUE=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_detect_phase_issue "$STATE_FILE" \
    --input "{\"manifest_path\":\"$MANIFEST\"}" 2>/dev/null || echo '{}')
  if echo "$PHASE_ISSUE" | jq -e '.type' > /dev/null 2>&1; then
    echo "  [overseer] Phase issue: $(echo "$PHASE_ISSUE" | jq -r '.detail')"
    echo "$(echo "$PHASE_ISSUE" | jq -r '.at // ""')|$(echo "$PHASE_ISSUE" | jq -r '.type')|$(echo "$PHASE_ISSUE" | jq -r '.target')|$(echo "$PHASE_ISSUE" | jq -r '.detail')" \
      >> "$RALPH_RUNTIME_DIR/diagnostics/.alerts" 2>/dev/null || true
  fi

  if [ "$PENDING_NON_FINAL" -eq 0 ] 2>/dev/null; then
    # --- Archive current phase artifacts before advancing ---
    ARCHIVE_DATE=$(date +%Y-%m-%d)
    ARCHIVE_FOLDER="$RALPH_RUNTIME_DIR/archives/$ARCHIVE_DATE/phase-${PHASE_NUM}-$(echo "$PHASE_BRANCH" | sed 's|feat/||; s|/|-|g')"
    if [ -f "$PRD_FILE" ] && [ -f "$PROGRESS_FILE" ]; then
      mkdir -p "$ARCHIVE_FOLDER"
      cp "$PRD_FILE" "$ARCHIVE_FOLDER/prd.json"
      cp "$PROGRESS_FILE" "$ARCHIVE_FOLDER/progress.txt"
      echo "  [archive] Phase $PHASE_NUM artifacts saved to $ARCHIVE_FOLDER"
    fi

    # --- Merge feature branch into main for comb history ---
    # MUST succeed before advancing manifest — otherwise next phase builds on stale code.
    MERGE_OK=true
    if [ -d "$PROJECT_DIR/.git" ]; then
      echo "  [git] Merging $PHASE_BRANCH into main ( --no-ff )"
      MERGE_RESULT=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" git_merge_feature_branch /dev/null \
        --input "{\"project_dir\":\"$PROJECT_DIR\",\"branch_name\":\"$PHASE_BRANCH\",\"message\":\"Merge branch '$PHASE_BRANCH'\",\"delete_after\":true}" 2>/dev/null || echo '{"ok":false}')
      if echo "$MERGE_RESULT" | jq -e '.ok' > /dev/null 2>&1; then
        MERGE_COMMIT=$(echo "$MERGE_RESULT" | jq -r '.merge_commit // ""')
        echo "  [git] Merge complete: $MERGE_COMMIT"
      else
        MERGE_ERR=$(echo "$MERGE_RESULT" | jq -r '.error // "unknown"')
        echo "  [git] FATAL: Merge failed — $MERGE_ERR"
        echo "  [git] Phase $PHASE_NUM will NOT be marked complete. Fix conflicts manually on branch $PHASE_BRANCH, then retry."
        _log_event "ERROR" "ralph" "merge_failed" "{\"phase\":$PHASE_NUM,\"branch\":\"$PHASE_BRANCH\",\"error\":\"$MERGE_ERR\"}"
        MERGE_OK=false
      fi
    fi

    # Only advance manifest if merge succeeded (or no git repo)
    if [ "$MERGE_OK" = "true" ]; then
      state_manifest_update_phase "$MANIFEST" "$((PHASE_NUM + 1))" "$PHASE_NUM"
      echo "  [manifest] Phase $PHASE_NUM marked complete — advancing to phase $((PHASE_NUM + 1))"
    else
      echo "  [manifest] Phase $PHASE_NUM NOT advanced — merge blocked"
    fi

    # Auto-generate ROADMAP.md in project root (survives session death, human-readable status)
    ROADMAP_DIR="${PROJECT_DIR:-$WORKSPACE_ROOT/projects/$PROJECT_NAME}"
    if [ -d "$ROADMAP_DIR" ] && [ -f "$MANIFEST" ]; then
      TMP_ROADMAP="${ROADMAP_DIR}/ROADMAP.md.tmp"
      jq -r --arg project "$PROJECT_NAME" \
            --argjson last_completed "$(jq '.lastCompletedPhase // 0' "$MANIFEST")" \
            --argjson current_phase "$(jq '.currentPhase // 1' "$MANIFEST")" '
        def phase_num: .number // .phase // 0;
        def phase_branch: .branchName // .branch_name // "agent/untitled";
        "# Roadmap — \(.planTitle // .plan_title // "Untitled")\n\n" +
        "## Overview\n\n" +
        "| Field | Value |\n|-------|-------|\n" +
        "| Project | \($project) |\n" +
        "| Total Phases | \(.totalPhases // .total_phases // (.phases | length) // 0) |\n" +
        "| Execution | Ralph autonomous agent loop (tmux-based) |\n" +
        "| Strategy | Phase-by-phase sequential, each phase = independent feature branch |\n\n" +
        "## Phase Status\n\n" +
        "| # | Title | Branch | Status | Stories |\n" +
        "|---|-------|--------|--------|---------|\n" +
        (.phases | map(
          if phase_num <= $last_completed then
            "| \(phase_num) | \(.title // "Untitled") | `\(phase_branch)` | Done | — |"
          elif phase_num == $current_phase then
            "| \(phase_num) | \(.title // "Untitled") | `\(phase_branch)` | In Progress | — |"
          else
            "| \(phase_num) | \(.title // "Untitled") | `\(phase_branch)` | Pending | — |"
          end
        ) | join("\n")) +
        "\n\n*Auto-generated by ralph-phases.sh — do not edit manually.*\n"
      ' "$MANIFEST" > "$TMP_ROADMAP" && mv "$TMP_ROADMAP" "${ROADMAP_DIR}/ROADMAP.md"
      echo "  [roadmap] Generated ROADMAP.md in project root"
    fi

    # --- Generate wiki PRD source for this phase ---
    # When a phase completes, extract PRD summary to wiki/sources/ so that
    # /wiki-ingest can process it on the next implement invocation or heartbeat.
    # Non-blocking best-effort — failures are logged but never block advancement.
    _PHASE_WIKI_ROOT="${PROJECT_DIR}"
    if [ -n "$_PHASE_WIKI_ROOT" ] && [ -d "$_PHASE_WIKI_ROOT/wiki" ] && [ -f "$PRD_FILE" ]; then
      python3 -m harness wiki prd-source "$PRD_FILE" \
        --project "$PROJECT_NAME" \
        --phase "$PHASE_NUM" \
        --workspace "$_PHASE_WIKI_ROOT" \
        --mode multi 2>/dev/null || echo "  [wiki] WARN: PRD source generation failed (non-blocking)"
    fi

    # --- Chrome DevTools Audit Fix (interstitial phase) ---
    # If US-FINAL wrote audit-results.json with issues, run a repair phase
    # BEFORE advancing to the next original phase. No manifest changes needed.
    AUDIT_RESULTS="$RALPH_RUNTIME_DIR/audit-results.json"
    if [ -f "$AUDIT_RESULTS" ]; then
      AUDIT_ISSUES=$(jq '.summary.totalIssues // 0' "$AUDIT_RESULTS" 2>/dev/null || echo "0")
      if [ "$AUDIT_ISSUES" -gt 0 ] 2>/dev/null; then
        echo "  [audit] Found $AUDIT_ISSUES issue(s) — generating audit-fix phase"
        python3 "$RALPH_TEMPLATES_DIR/lib/audit_plan.py" "$AUDIT_RESULTS" \
          --output-prd "$RALPH_RUNTIME_DIR/phases/audit-fix-prd.json" 2>/dev/null || true

        if [ -f "$RALPH_RUNTIME_DIR/phases/audit-fix-prd.json" ]; then
          # Archive current prd.json so we can restore it after audit-fix
          [ -f "$PRD_FILE" ] && cp "$PRD_FILE" "$RALPH_RUNTIME_DIR/phases/.phase-${PHASE_NUM}-prd-backup.json"
          # Copy audit-fix prd.json into active state
          cp "$RALPH_RUNTIME_DIR/phases/audit-fix-prd.json" "$PRD_FILE"
          echo "  [audit] Running audit-fix phase ..."
          set +e
          bash "$RALPH_TEMPLATES_DIR/ralph.sh" --tool claude $MAX_ITER
          AUDIT_FIX_EXIT=$?
          set -e
          if [ $AUDIT_FIX_EXIT -eq 0 ]; then
            echo "  [audit] Audit-fix phase completed successfully"
          else
            echo "  [audit] Audit-fix phase exited with code $AUDIT_FIX_EXIT"
          fi
          # Restore original next-phase prd.json if backed up
          if [ -f "$RALPH_RUNTIME_DIR/phases/.phase-${PHASE_NUM}-prd-backup.json" ]; then
            mv "$RALPH_RUNTIME_DIR/phases/.phase-${PHASE_NUM}-prd-backup.json" "$PRD_FILE"
          fi
          # Archive audit artifacts
          AUDIT_ARCHIVE="$RALPH_RUNTIME_DIR/archives/$(date +%Y-%m-%d)/audit-fix"
          mkdir -p "$AUDIT_ARCHIVE"
          [ -f "$AUDIT_RESULTS" ] && mv "$AUDIT_RESULTS" "$AUDIT_ARCHIVE/"
          [ -f "$RALPH_RUNTIME_DIR/phases/audit-fix-prd.json" ] && mv "$RALPH_RUNTIME_DIR/phases/audit-fix-prd.json" "$AUDIT_ARCHIVE/"
          echo "  [audit] Audit artifacts archived to $AUDIT_ARCHIVE"
        fi
      else
        echo "  [audit] Chrome DevTools audit clean — no issues found"
        rm -f "$AUDIT_RESULTS"
      fi
    fi

    # --- Auto-restart for next phase ---
    # When phase completes inside a tmux session, the Claude instance exits
    # and the user sees "ready for Phase 2" but must manually restart.
    # Instead, auto-launch the next phase by re-executing ralph.sh if more
    # phases remain. This keeps the tmux session alive and hands off to
    # Phase 2 without user intervention.
    NEXT_PHASE=$((PHASE_NUM + 1))
    if [ "$NEXT_PHASE" -le "$TOTAL_PHASES" ]; then
      echo ""
      echo ">>> Auto-advancing to Phase $NEXT_PHASE ..."
      echo ""
      # Brief pause to let logs flush
      sleep 2
    fi
  else
    echo "  [manifest] Phase $PHASE_NUM has $PENDING_NON_FINAL pending non-US-FINAL stories"

    # --- Check if phase made progress (has commits) despite incomplete stories ---
    PHASE_PROGRESS="failed-forward"
    if [ -d "$PROJECT_DIR/.git" ]; then
      PHASE_COMMIT_COUNT=$(cd "$PROJECT_DIR" && git log --oneline --since="$PHASE_START_TIME" 2>/dev/null | wc -l | tr -d ' ')
      if [ "$PHASE_COMMIT_COUNT" -gt 0 ] 2>/dev/null; then
        PHASE_PROGRESS="partial-complete"
        echo "  [manifest] Phase $PHASE_NUM has $PHASE_COMMIT_COUNT commits — marking as partial-complete (not failed-forward)"
      fi
    fi

    # --- CRITICAL FIX: Always advance manifest even on failure ---
    # Without this, process restart reads lastCompletedPhase=0 and re-runs
    # Phase 1, overwriting Phase 2/3's prd.json → cross-phase contamination.
    # Archive failed phase artifacts, then advance.
    ARCHIVE_DATE=$(date +%Y-%m-%d)
    ARCHIVE_FOLDER="$RALPH_RUNTIME_DIR/archives/$ARCHIVE_DATE/phase-${PHASE_NUM}-${PHASE_PROGRESS}-$(echo "$PHASE_BRANCH" | sed 's|feat/||; s|/|-|g')"
    if [ -f "$PRD_FILE" ] && [ -f "$PROGRESS_FILE" ]; then
      mkdir -p "$ARCHIVE_FOLDER"
      cp "$PRD_FILE" "$ARCHIVE_FOLDER/prd.json"
      cp "$PROGRESS_FILE" "$ARCHIVE_FOLDER/progress.txt"
      [ -f "$RALPH_RUNTIME_DIR/phases/phase-failure-${PHASE_NUM}.json" ] && \
        cp "$RALPH_RUNTIME_DIR/phases/phase-failure-${PHASE_NUM}.json" "$ARCHIVE_FOLDER/"
      echo "  [archive] Failed Phase $PHASE_NUM artifacts saved to $ARCHIVE_FOLDER"
    fi

    state_manifest_update_phase "$MANIFEST" "$((PHASE_NUM + 1))" "$PHASE_NUM"
    echo "  [manifest] Phase $PHASE_NUM marked as $PHASE_PROGRESS — advancing to phase $((PHASE_NUM + 1))"

    # --- Generate wiki PRD source even for failed phases ---
    _PHASE_WIKI_ROOT="${PROJECT_DIR}"
    if [ -n "$_PHASE_WIKI_ROOT" ] && [ -d "$_PHASE_WIKI_ROOT/wiki" ] && [ -f "$PRD_FILE" ]; then
      python3 -m harness wiki prd-source "$PRD_FILE" \
        --project "$PROJECT_NAME" \
        --phase "$PHASE_NUM" \
        --workspace "$_PHASE_WIKI_ROOT" \
        --mode multi 2>/dev/null || echo "  [wiki] WARN: PRD source generation failed (non-blocking)"
    fi
  fi

  # --- Halt check: circuit breaker engaged? ---
  if [ "$CIRCUIT_HALT" = true ]; then
    break
  fi

  # --- Memory recovery: wait for system to stabilize after phase failure ---
  # Without this, consecutive phase failure from memory pressure immediately
  # re-enters the pause spiral on the next phase launch.
  if [ $PHASE_EXIT -ne 0 ] 2>/dev/null; then
    echo "  [recovery] Phase $PHASE_NUM failed — waiting for memory to recover..."
    for recovery_try in $(seq 1 12); do
      CURR_MEM=$(_get_free_memory_mb)
      if [ "$CURR_MEM" -ge 500 ] 2>/dev/null; then
        echo "  [recovery] Memory recovered: ${CURR_MEM}MB free — proceeding"
        break
      fi
      echo "  [recovery] ${CURR_MEM}MB free — waiting (${recovery_try}/12)..."
      sleep 10
    done
  fi

  PHASE_NUM=$((PHASE_NUM + 1))
  # Re-read TOTAL_PHASES in case auto-split added new phases
  TOTAL_PHASES=$(jq '(.totalPhases // .total_phases // (.phases | length))' "$MANIFEST" 2>/dev/null || echo "$PHASE_NUM")
done

# Check if we exited the loop early (break from halt) vs completed all phases.
# After normal completion, PHASE_NUM > TOTAL_PHASES (incremented past the last).
# After a break, PHASE_NUM <= TOTAL_PHASES.
if [ "$PHASE_NUM" -le "$TOTAL_PHASES" ]; then
  CLEAN_EXIT=true
  echo ""
  echo "=== Multi-phase run halted at phase $PHASE_NUM ==="
  if [ "$CIRCUIT_HALT" = true ]; then
    echo "  Reason: circuit breaker (3+ consecutive phases with zero progress)"
  else
    echo "  Reason: phase failure with unreadable prd.json"
  fi
  echo "  Check archives/ and diagnostics/ for details."
  _log_event "WARN" "ralph" "multi_phase_halted" "{\"reason\":\"$([ "$CIRCUIT_HALT" = true ] && echo circuit_breaker || echo corrupted_state)\",\"halted_phase\":$PHASE_NUM}"
  exit 1
fi

CLEAN_EXIT=true

# ---------------------------------------------------------------------------
# Cleanup Pass — collect all skipped/failed stories across phases and retry
# ---------------------------------------------------------------------------
# Collect skipped stories from all archived PRDs.
# Each archived prd.json has userStories[] with .skipped == true.
# We extract them, deduplicate by original ID, reset status, and build
# a cleanup PRD for one final Ralph round.
if command -v jq &>/dev/null; then
  _CLEANUP_STORY_FILE=$(mktemp)
  > "$_CLEANUP_STORY_FILE"

  for _archive_prd in "$ARCHIVE_DIR"/*/prd.json; do
    [ -f "$_archive_prd" ] || continue
    # Extract skipped stories: id, title, description, acceptanceCriteria
    jq -r '
      .userStories[] | select(.skipped == true) |
      [.id, .title, (.description // ""), ((.acceptanceCriteria // []) | join("; "))] | @tsv
    ' "$_archive_prd" 2>/dev/null >> "$_CLEANUP_STORY_FILE" || true
  done

  # Deduplicate by story id (strip carry-forward suffix like -P2)
  _CLEANUP_DEDUPED=$(mktemp)
  if [ -s "$_CLEANUP_STORY_FILE" ]; then
    awk -F'\t' '{
      id = $1; gsub(/-P[0-9]+$/, "", id);
      if (!(id in seen)) { seen[id]=1; print $0 }
    }' "$_CLEANUP_STORY_FILE" > "$_CLEANUP_DEDUPED"
  fi
  _CLEANUP_COUNT=$(wc -l < "$_CLEANUP_DEDUPED" | tr -d ' ')

  rm -f "$_CLEANUP_STORY_FILE"
else
  _CLEANUP_COUNT=0
  _CLEANUP_DEDUPED=""
fi

if [ "$_CLEANUP_COUNT" -gt 0 ]; then
  echo ""
  echo "=== Cleanup Pass: retrying $_CLEANUP_COUNT skipped story(ies) ==="
  _log_event "INFO" "ralph" "cleanup_pass_start" "{\"skipped_count\":$_CLEANUP_COUNT}"

  CLEANUP_PHASE=$((TOTAL_PHASES + 1))

  # Build cleanup PRD JSON from deduped stories using jq
  CLEANUP_PRD="$PLAN_DIR/phase-${CLEANUP_PHASE}-prd.json"
  CLEANUP_ARRAY="[]"
  _STORY_IDX=0
  while IFS=$'\t' read -r _sid _title _desc _criteria; do
    [ -n "$_sid" ] || continue
    # Strip carry-forward suffix for clean ID
    _clean_id=$(echo "$_sid" | sed 's/-P[0-9]\+$//')
    _STORY_IDX=$((_STORY_IDX + 1))
    CLEANUP_ARRAY=$(echo "$CLEANUP_ARRAY" | jq --arg id "$_clean_id" \
      --arg title "[Retry] $_title" \
      --arg desc "$_desc" \
      --arg crit "$_criteria" \
      '. + [{
        "id": $id,
        "title": $title,
        "description": $desc,
        "acceptanceCriteria": ($crit | split("; ")),
        "priority": "high",
        "passes": false,
        "skipped": false
      }]')
  done < "$_CLEANUP_DEDUPED"
  rm -f "$_CLEANUP_DEDUPED"

  # Wrap in PRD structure
  jq -n --argjson stories "$CLEANUP_ARRAY" --arg phase "$CLEANUP_PHASE" '{
    "title": "Cleanup Pass — Retry Skipped Stories",
    "description": "One final pass to retry all stories that were skipped across previous phases.",
    "branchName": "cleanup-pass",
    "userStories": $stories
  }' > "$CLEANUP_PRD"

  if [ -f "$CLEANUP_PRD" ] && [ -s "$CLEANUP_PRD" ]; then
    # Archive cleanup phase
    CLEANUP_ARCHIVE="$ARCHIVE_DIR/phase-${CLEANUP_PHASE}"
    mkdir -p "$CLEANUP_ARCHIVE"

    # Copy cleanup PRD as active PRD
    cp "$CLEANUP_PRD" "$PRD_FILE"

    # Reset progress.txt with carried patterns
    _CARRY_PATTERNS=$(sed -n '/^## Codebase Patterns/,/^## \|^---$/p' "$PROGRESS_FILE" 2>/dev/null | head -50 || true)
    cat > "$PROGRESS_FILE" <<PROGRESS_EOF
# Progress — Cleanup Pass (Phase ${CLEANUP_PHASE})

## Status
- Phase: Cleanup (retry skipped stories)
- Stories to retry: $_CLEANUP_COUNT

## Completed Stories
(none yet)

## Active Story
(starting cleanup)
PROGRESS_EOF
    if [ -n "$_CARRY_PATTERNS" ]; then
      echo "" >> "$PROGRESS_FILE"
      echo "$_CARRY_PATTERNS" >> "$PROGRESS_FILE"
    fi

    # Calculate cleanup iteration budget: 5 per story, min 15, max 50
    CLEANUP_BUDGET=$((_CLEANUP_COUNT * 5))
    [ "$CLEANUP_BUDGET" -lt 15 ] && CLEANUP_BUDGET=15
    [ "$CLEANUP_BUDGET" -gt 50 ] && CLEANUP_BUDGET=50
    export MAX_ITERATIONS="$CLEANUP_BUDGET"

    echo "  Iteration budget: $CLEANUP_BUDGET"
    echo "  Running ralph.sh for cleanup pass..."

    # Run Ralph for cleanup pass
    bash "$RALPH_DIR/ralph.sh"

    # Archive cleanup results
    cp "$PRD_FILE" "$CLEANUP_ARCHIVE/prd.json" 2>/dev/null || true
    cp "$PROGRESS_FILE" "$CLEANUP_ARCHIVE/progress.txt" 2>/dev/null || true
    cp "$ENTROPY_FILE" "$CLEANUP_ARCHIVE/entropy-state.json" 2>/dev/null || true
    cp "$CONTEXT_HISTORY" "$CLEANUP_ARCHIVE/context-history.jsonl" 2>/dev/null || true
    for _f in "$RALPH_DIR"/*-status.json "$RALPH_DIR"/diagnostics/*.json; do
      [ -f "$_f" ] && cp "$_f" "$CLEANUP_ARCHIVE/" 2>/dev/null || true
    done

    _log_event "INFO" "ralph" "cleanup_pass_end" "{\"phase\":$CLEANUP_PHASE,\"stories\":$_CLEANUP_COUNT,\"iterations\":$CLEANUP_BUDGET}"
    echo "=== Cleanup pass complete ==="
  else
    echo "  WARN: Failed to build cleanup PRD — skipping cleanup pass"
    _log_event "WARN" "ralph" "cleanup_pass_failed" "{\"reason\":\"build_prd_failed\"}"
  fi
else
  rm -f "$_CLEANUP_DEDUPED" 2>/dev/null
  echo ""
  echo "=== No skipped stories — cleanup pass not needed ==="
fi

echo ""
echo "=== All $TOTAL_PHASES phases complete ==="
echo "Check overseer-status.json for the full monitoring log."
_log_event "INFO" "ralph" "multi_phase_complete" "{\"total_phases\":$TOTAL_PHASES,\"plan\":\"$PLAN_TITLE\"}"
exit 0
