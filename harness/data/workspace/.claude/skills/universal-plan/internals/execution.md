# Phase Execution & Orchestration

## Multi-phase Auto-continue

After user confirmation, the skill generates:

1. `.ralph/projects/$PROJECT_NAME/phases/manifest.json` — phase list with titles, branch names
2. `.ralph/projects/$PROJECT_NAME/phases/phase-N-plan.md` for each phase

## Execution Flow

`/implement` detects manifest → launches Ralph in multi-phase mode:
- Ralph reads manifest, executes phases sequentially
- Each phase's `phase-N-plan.md` is converted to `prd.json` on-demand
- All stories in a phase must pass before advancing

## Manifest Format

```json
{
  "version": 1,
  "project": "$PROJECT_NAME",
  "totalPhases": N,
  "currentPhase": 1,
  "phases": [
    {
      "number": 1,
      "title": "{Phase Title}",
      "description": "{Phase goal}",
      "planFile": "phase-1-plan.md",
      "tasks": ["US-001", "US-002"],
      "branchName": "agent/$PROJECT_NAME"
    }
  ]
}
```

## Per-phase Plan Format

Each `phase-N-plan.md` is a markdown file with user stories. The parser identifies stories by `## US-XXX` headings and extracts bullet points as acceptance criteria.

```markdown
# Phase N: {Title}

branch: {branch-name}

## US-001: {Story title}
- Acceptance criterion 1
- Acceptance criterion 2
- Acceptance criterion 3

## US-002: {Story title}
- Acceptance criterion 1
- Acceptance criterion 2
```

**Parser rules:**
- Story headings must match `## US-NNN` or `## Story N`
- Bullet points (`- `) under a heading become acceptance criteria
- Non-bullet, non-heading text becomes the story description
- `## Tasks`, `## Dependencies`, `## Verification` sections are NOT parsed — do not use them

## Loop Protection (CRITICAL)

Ralph execution must enforce these guards to prevent runaway loops:

**Turn limit guard:**
```
MAX_TURNS_PER_PHASE = 30
if turn_count > MAX_TURNS_PER_PHASE:
    → Save progress to phase-state.json
    → Output: "Phase paused: turn limit reached. Resume with /ralph --resume"
```

**Token budget guard:**
```
TOKEN_BUDGET = 120000  # 80% of typical 150K context window
if cumulative_tokens > TOKEN_BUDGET:
    → Trigger context compaction (summarize completed work)
    → If still over budget after compaction:
    → Save progress → Pause → Require manual resume
```

**Error accumulation guard:**
```
CONSECUTIVE_ERRORS_THRESHOLD = 3
if consecutive_errors > CONSECUTIVE_ERRORS_THRESHOLD:
    → Halt execution
    → Log error pattern to phase-state.json
    → Output: "3 consecutive failures detected. Manual intervention required."
```

**Stall detection guard:**
```
STALL_THRESHOLD = 5  # turns with no state change
if no_progress_turns > STALL_THRESHOLD:
    → Re-read manifest and phase plan
    → If still stalled: Save → Pause → Require manual resume
```

## Concurrency Control

**File lock mechanism (prevents multiple Ralph instances):**
```bash
# On Ralph start:
LOCK_FILE=".ralph/projects/$PROJECT_NAME/ralph.lock"
if [ -f "$LOCK_FILE" ]; then
    PID=$(cat "$LOCK_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        echo "Ralph already running (PID: $PID). Exiting."
        exit 1
    fi
fi
echo $$ > "$LOCK_FILE"

# On Ralph exit (success or failure):
rm -f "$LOCK_FILE"
```

**State checksum (detects concurrent modifications):**
```json
// phase-state.json includes:
{
  "checksum": "sha256_of_last_commit+plan_content",
  "lastModified": "2026-04-19T10:30:00Z",
  "sessionId": "uuid"
}
```

Before each phase advance, verify checksum matches. If mismatch → abort with warning about concurrent modification.
