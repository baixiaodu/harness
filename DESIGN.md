# Harness Architecture Design

## Overview

Harness is an autonomous software development orchestration framework. It manages an AI agent loop that reads a PRD (Product Requirements Document), iteratively implements user stories, recovers from failures, and maintains consistency between declarative goals and actual execution state.

The system follows a **Python/Bash hybrid architecture**: Bash provides the outer orchestration loop (process management, timeouts, signal handling), Python provides typed state management, validation, and recovery logic. The two layers communicate through JSON files with POSIX advisory locks (fcntl.flock).

---

## Architecture Layers

```
┌──────────────────────────────────────────────────────────┐
│              Skill Layer  (.claude/skills/)               │
│  18 Claude Code skills forming a directed lifecycle      │
│  pipeline: planning → ready → implement → merge           │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
│  │implement │ │ralph     │ │prd       │ │agent-browser │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │universal │ │merge-    │ │quality-  │ │ci-check      │ │
│  │-plan     │ │completed │ │gate      │ │              │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ │
│  skill_manager.py: conflict detection, user-level backup │
└──────────────────────┬───────────────────────────────────┘
                       │ invokes
┌──────────────────────────────────────────────────────────┐
│                     CLI  (harness)                        │
│  Python CLI with subcommands: status, init, resume, etc.  │
└──────────────────────┬───────────────────────────────────┘
                       │ spawns
┌──────────────────────▼───────────────────────────────────┐
│              Ralph Loop  (ralph.sh / Bash)                 │
│  Iteration orchestration, timeout, git operations,        │
│  pre-flight checks, heartbeat monitoring                  │
├──────────────────────────────────────────────────────────┤
│  ralph-state.sh     │  ralph-runner.sh  │  ralph-phases.sh│
│  (state operations)  │  (tool execution)  │  (multi-phase) │
└──────────┬──────────┴────────┬──────────┴─────────────────┘
           │                    │
           │  cli.py bridge    │  JSON IPC
           ▼                    ▼
┌──────────────────────────────────────────────────────────┐
│              Python Library  (lib/)                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
│  │ state.py │ │recovery  │ │overseer  │ │ tool_audit   │ │
│  │          │ │ .py      │ │ .py      │ │ .py          │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │schemas   │ │workflow  │ │constraint│ │ handoff.py   │ │
│  │.py       │ │_guard.py │ │s.py      │ │              │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │health.py │ │context   │ │prompt    │ │ tool_schemas │ │
│  │          │ │_history  │ │_assembly │ │ .py          │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ │
└──────────────────────────────────────────────────────────┘
```

### Layer 1: Bash Orchestration (ralph.sh)

The Bash layer is the outer loop. It owns:

- **Process lifecycle**: timeout enforcement, signal handling (EXIT trap writes terminal state), heartbeat monitoring
- **Pre-flight checks**: disk space (500MB min), memory (500MB warn/100MB fail), git availability, JSON validity of prd.json
- **Iteration execution**: runs `claude --print` or equivalent tool with the assembled prompt, captures output and exit code
- **Git operations**: auto-commit on story completion, stash snapshot of working tree, story order enforcement
- **Signal handling**: reads overseer action signals from `.overseer-action` file, responds to pause markers

Key design choice: the outer loop **purposely does not parse model output structure** beyond `<promise>COMPLETE</promise>`, `<handoff to="..." reason="..."/>`, and `<tool_call>` XML tags. Structured decisions are delegated to the Python layer.

### Layer 2: Python Logic (lib/)

The Python layer provides typed, testable logic:

- **Pydantic v2 models** (`schemas.py`) for every JSON state file — guarantees structural validity at I/O boundaries
- **State operations** (`state.py`) — pure functions accepting/returning typed models, with atomic .tmp + rename writes
- **Recovery engine** (`recovery.py`) — failure classification, fallback chain escalation, timeout management
- **Overseer** (`overseer.py`) — health monitoring, alert detection (stuck story, spinning, memory pressure), auto-heal actions
- **Constraint engine** (`constraints.py`) — YAML-driven behavioral constraint loading, filtering, and markdown rendering
- **Tool audit** (`tool_audit.py`) — deny-list validation of model-reported tool calls
- **Workflow guard** (`workflow_guard.py`) — session state machine transitions, sequential story order validation
- **Agent handoff** (`handoff.py`) — multi-agent orchestration via XML tag
- **Health checks** (`health.py`) — cross-platform disk/memory queries (macOS + Linux)

### Layer 3: JSON IPC (cli.py bridge)

A thin CLI entry point (`cli.py`) translates shell commands into Python function calls, passing data via stdin/stdout JSON. This is the **sole interface** between Bash and Python — no direct module calls, no environment variable sharing for structured data.

```bash
# Example: Bash calls Python to run overseer checks
OVERSEER_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_run_checks "$STATE_FILE" \
  --input "{\"prd_path\":\"$PRD_FILE\"}" 2>/dev/null || echo '{"alerts":[],"alert_count":0}')
```

---

## Core Loop: 7-Step Agent Iteration

Each iteration of ralph.sh follows this sequence:

### Step 1: Pre-iteration State

- Read prd.json to find the first pending story (sequential execution)
- Read per-story timeout from prd.json or recovery override
- Validate story order via workflow_guard.enforce_sequential_execution()
- Capture BEFORE_STORY_COMPLETED_IDS for detecting newly completed stories

### Step 2: Tool Execution

- Build prompt (constraints + context history + recovery info)
- Run `claude --print` with timeout wrapper
- Capture stdout + exit code

### Step 3: Audit

- Parse `<tool_call>` XML from model output (tool_audit.parse_tool_calls)
- Validate against deny-list (loaded from constraints.yaml + built-in defaults)
- Log to tool-audit.jsonl
- Check for `<handoff to="..." reason="..."/>` XML tag

### Step 4: Completion Detection

- Check for `<promise>COMPLETE</promise>` in output
- If found and exit code 0: mark session complete
- If exit code 124: handle_timeout — classify failure, write failure snapshot
- If exit code non-zero: handle_crash — classify failure, attempt recovery

### Step 5: Recovery / Escalation

- Read failure-snapshot.json
- Classify failure (timeout, oom_kill, crash, missing_dependency, etc.)
- Resolve recovery action from fallback chain (indexed by consecutive failure count)
- Apply action: increased_timeout, clear_build_cache, reinstall_deps, etc.
- Record recovery in recovery-config.json

### Step 6: Post-iteration State

- Run overseer checks (stuck story, spinning, timeout escalation, memory pressure)
- Update session-state.json with iteration data
- Auto-commit newly completed stories with `feat(<id>): <title>`
- Snapshot working tree via git stash
- Append context entry to context-history.jsonl

### Step 7: Loop Decision

- Check max iterations → exit
- Check all stories complete → exit
- Check pause marker → sleep 30s and retry
- Continue to Step 1

---

## State Management

### Dual-State Model

The system maintains two state views that are kept eventually consistent:

| File | Role | Schema |
|------|------|--------|
| `prd.json` | Declarative target state — what stories exist, which are done | JSON array of userStories with `passes` and `skipped` flags |
| `session-state.json` | Actual execution state — what the agent is doing right now | Pydantic `SessionState` model |

**Consistency mechanisms**:
- `skip_story` in both `recovery.py` and `overseer.py` updates **both** files atomically (prd.json first, then session-state.json)
- `init_state()` reads prd.json to populate pending/completed lists
- `reset_for_phase()` syncs from prd.json when advancing phases
- Best-effort fallback: if one file is corrupt, the other can still drive decisions

### State Machine (workflow_guard.py)

Session status transitions form a validated state machine:

```
running ──→ complete
running ──→ recovering ──→ running (after recovery)
running ──→ needs_review
running ──→ stopped_* (terminal, no outgoing transitions)
recovering ──→ running | needs_review | stopped_max_iterations
complete / needs_review / stopped_* = terminal (no outgoing transitions)
```

Illegal transitions raise ValueError. Terminal statuses block session restart.

### File Locking

All shared state files use POSIX advisory locks (`fcntl.flock`):

- **Wire-compatible** between Python `fcntl.flock` and Bash `flock` CLI — Bash and Python writers coordinate on the same `.lock` files
- **Write path**: acquire exclusive lock → write to `.tmp` file → rename over target (atomic on same filesystem) → release lock
- **Read path**: acquire shared lock → read → release
- **Failure handling**: `.tmp` files cleaned up on any write error

### File Layout

```
.ralph/
├── ralph.sh                    # Main orchestration loop
├── ralph-state.sh              # Bash state helpers (sourced)
├── ralph-runner.sh             # Tool execution
├── ralph-phases.sh             # Multi-phase orchestrator
├── lib/
│   ├── cli.py                  # JSON IPC bridge
│   ├── schemas.py              # All Pydantic v2 models
│   ├── state.py                # Core state operations
│   ├── recovery.py             # Failure recovery engine
│   ├── overseer.py             # Health monitoring
│   ├── constraints.py          # Constraint engine
│   ├── tool_audit.py           # Tool call deny-list
│   ├── workflow_guard.py       # Session state machine + story order
│   ├── handoff.py              # Agent handoff detection
│   ├── health.py               # System resource checks
│   ├── context_history.py      # Cross-iteration context
│   ├── prompt_assembly.py      # Prompt construction
│   └── tool_schemas.py         # Tool schema definitions
├── constraints.yaml            # SSOT behavioral constraints
├── prompts/                    # Agent-specific prompt templates
├── session-state.json          # Execution state (runtime)
├── recovery-config.json        # Recovery override state
├── overseer-status.json        # Health monitoring state
├── failure-snapshot.json       # Last failure details
├── progress.txt                # Human-readable progress log
├── context-history.jsonl       # Per-iteration structured records
└── tool-audit.jsonl            # Per-iteration tool audit trail
```

---

## Recovery System

### Failure Classification

Classified from exit code + output pattern matching (`recovery.py:classify_failure`):

| Failure Type | Detection | Primary Recovery |
|--------------|-----------|-----------------|
| `timeout` | Exit code 124 | Increase timeout by 50% (cap 3600s) |
| `oom_kill` | Exit code 137 | Clear build caches |
| `crash` | Any non-zero exit | Retry as-is |
| `missing_dependency` | Output: "cannot find module", "command not found" | Reinstall deps |
| `disk_full` | Output: "disk full", "no space left" | Clean artifacts |
| `port_in_use` | Output: "EADDRINUSE", "port already in use" | Kill port holder |
| `permission_denied` | Output: "Permission denied", "EACCES" | Fix permissions |
| `idle_loop` | Explicit override from idle detection | Simplify and commit |
| `unknown` | Fallback | Retry as-is |

### Fallback Chain Escalation

Each failure type has a chain of recovery actions indexed by consecutive failure count for that story. The chain is defined in `_FALLBACK_CHAINS`:

```
timeout:         increased_timeout → simplify_and_commit → skip_story
oom_kill:        clear_build_cache → clean_artifacts → simplify_and_commit
crash:           retry_as_is → clear_build_cache → simplify_and_commit
missing_dep:     reinstall_deps → clear_build_cache → simplify_and_commit
disk_full:       clean_artifacts → clear_build_cache → simplify_and_commit
port_in_use:     kill_port_holder → clear_build_cache → simplify_and_commit
permission_denied: fix_permissions → simplify_and_commit → skip_story
idle_loop:       simplify_and_commit → skip_story
```

- `resolve_recovery_action()` counts previous failures for the story in session-state.json, indexes into chain (capped at last entry)
- Max attempts check: if `attempt_number >= max_recovery_attempts (default 3)`, skips story
- `skip_story` is terminal — updates both prd.json (`skipped: true`) and session-state.json

### Timeout Management

- Base timeout: 900s (15 minutes), extended to 1200s for US-FINAL
- Scaffold/init stories: auto-extended to 1800s by title heuristics
- Recovery overrides: +50% per escalation, capped at 3600s (1 hour)
- Max 2 timeout overrides per story before forcing simplification

### Working Tree Snapshot

Before each iteration, the working tree is snapshotted via git stash:

1. **Ensure `.ralph/` is in .gitignore** (avoids stashing state files)
2. **Check untracked file count** — if >200, falls back to auto-commit instead of stash (avoids out-of-memory on large node_modules)
3. **Add bloat directories** (node_modules, .next, dist, etc.) to .gitignore if they exist unsafely
4. **Stash with `git stash push -u`** for dirty working trees
5. **Record snapshot** in session-state.json under `recovery.snapshots[]`

On failure recovery, `restore_working_tree()` pops the most recent stash.

---

## Constraint Engine

### SSOT: constraints.yaml

All behavioral constraints are declared in a single `constraints.yaml` file. Each constraint is a pair:

```yaml
- id: wd-cmd-location
  domain: working_directory
  name: "Run commands from project directory"
  forbidden: "Run bash commands from workspace root"
  required: "ALWAYS prepend `cd \"$PROJECT_DIR\" && ` before running ANY bash command"
  severity: block
  critical: true
  agents: [coding, init, reviewer]
  audit:
    tool: Bash
    pattern: "git\\s+clone"
```

### Three-Function Output

The constraint engine serves three independent consumers:

1. **Prompt injection** (`constraints.py:render_constraint_markdown`): Renders (DON'T, DO) pairs as markdown into the model's system prompt. Critical rules are repeated in a "CRITICAL RULES REMINDER" tail.

2. **Tool audit deny-list** (`constraints.py:get_audit_rules` → `tool_audit.py:_load_deny_list`): Compiles regex patterns from `audit_rules` section + per-constraint `audit` definitions into a running deny-list. Every `<tool_call>` XML from the model is validated against these patterns.

3. **Overseer alert guidance** (`constraints.py:get_suggested_action`): Maps overseer alert types (e.g., "stuck_story") to constraint IDs in the `recovery_strategy` domain, providing context-aware DO guidance in alerts.

### Built-in Safety Net

If `constraints.yaml` is missing or corrupted, `tool_audit.py` falls back to 11 built-in deny-list patterns covering: rm -rf of .ralph/, force push, hard reset, output suppression, rm -rf /, JSON state file truncation, sudo, chmod 777, curl|sh, npm global install, chown.

---

## Overseer

### Alert Detectors

| Detector | Trigger | Response |
|----------|---------|----------|
| `detect_stuck_story` | ≥4 failures or ≥2 timeouts on same story | Skip story, suggest P0-only |
| `detect_spinning` | 3+ idle iterations (exit 0, no story progress, same pending count) | Suggest decisive change |
| `detect_timeout_escalation` | First timeout on a story | Increase timeout, suggest simplification |
| `detect_phase_issue` | Session complete but pending stories remain | Recommend committing partial progress |
| `detect_memory_pressure` | <300MB free (warn), <150MB (pause), <100MB (danger) | Write pause marker, require manual resume |

### Auto-Heal Actions

The overseer can execute three types of actions:

1. **skip_story**: Marks story as skipped in both prd.json and session-state.json atomically
2. **clear_build_caches**: Removes .vite/, dist/, node_modules/.cache/, screenshots/
3. **Signal files**: Writes `.overseer-action` for ralph.sh to read on next iteration (TIMEOUT_OVERRIDE, SKIP_STORY signals)

### Memory Pressure Handling

Cross-platform (macOS + Linux) via `health.py`. On memory pressure:
- **Warning (300MB)**: Alert logged, no automatic action
- **Pause (150MB)**: `.pause` marker file written, iteration loop skips with 30s sleep until marker is removed
- **Danger (100MB)**: Emergency alert, requires manual intervention

---

## Agent Handoff

### XML Protocol

The model requests a handoff via XML tag in its output:

```xml
<handoff to="reviewer" reason="UI implementation complete, requesting code review"/>
```

### Validation

- Target agent must be in `VALID_AGENTS = {"coding", "init", "reviewer"}`
- Same-agent handoffs are silently ignored
- Unknown agents are rejected with an error message listing valid options

### State Tracking

- Handoff history is recorded in `session-state.json` under `handoff_history[]`
- `current_agent` field drives which prompt template is used for the next iteration
- Each agent type has its own prompt file in `prompts/{agent}.md`

---

## Multi-Phase Mode

For large projects, the manifest.json file can define multiple phases with separate prd.json files:

1. `ralph.sh` detects `--manifest` argument → delegates to `ralph-phases.sh`
2. `ralph-phases.sh` iterates through phases, generating phase-specific prd.json
3. On phase advancement, `reset_for_phase()` syncs session state from new prd.json
4. Phase context (phase number, title) is preserved across re-initializations via `phase` field in session-state.json

---

## File Integrity and Safety

### Write Atomicity

Every Python state write follows the same pattern:

```python
tmp = path.with_suffix(path.suffix + ".tmp")
try:
    tmp.write_text(data)  # Write to temp file
    tmp.rename(path)      # Atomic move over target
except Exception:
    tmp.unlink(missing_ok=True)
    raise
```

### Crash Recovery

- **Heartbeat**: `/tmp/ralph-heartbeat-{project}` written each iteration; if >10min stale, previous run suspected crashed
- **EXIT trap**: Bash `trap cleanup_on_exit EXIT` writes terminal session status on any exit (including kill -9 on macOS, OOM kill)
- **Stale temp cleanup**: `/tmp/ralph-prompt-*.md`, `/tmp/ralph-iter-*.out`, and `*.tmp` files cleaned at startup

### Pre-flight Validation

Before any iteration runs:
1. Disk space ≥500MB
2. Memory ≥100MB (fail) / 500MB (warn)
3. prd.json exists and is valid JSON
4. Git repository is accessible
5. Story order is sequential (no skipped stories)
6. No existing session in `running` or `recovering` state

---

## Git Integration

### Per-Story Commits

Each newly completed story (detected by comparing BEFORE/AFTER `passes: true` IDs) is auto-committed:

```
feat(<story-id>): <story title>
```

This creates a clean, granular commit history where each commit maps to exactly one user story.

### Working Tree Snapshots

Between commits, the working tree is snapshot via `git stash push -u` at the end of each iteration. This ensures uncommitted changes survive crashes. The stash guard prevents excessive untracked files (>200 files = fallback to auto-commit).

### Branch Tracking

- Current branch is read from prd.json's `branchName` field
- On branch change, previous run artifacts are archived to `archives/{date}/{branch-name}/`
- `.last-branch` file tracks the previous branch for change detection

---

## Security Model

### Dangerous Operation Prevention

15 audit rules (12 from constraints.yaml + 3 unique built-in defaults) block dangerous operations at the tool-call level:

| Category | Rules |
|----------|-------|
| **Filesystem destruction** | rm -rf .ralph, rm -rf /, :> *.json, chmod 777, chown |
| **Privilege escalation** | sudo |
| **Remote execution** | curl | sh |
| **Git integrity** | force push, hard reset |
| **System pollution** | npm global install, pip system install |
| **Safety suppression** | > /dev/null || true |

### Tool Call Audit Layer

The `tool_audit.py` module is a **partial Step 3-5 implementation** — it cannot intercept tool calls inside `claude --print` (it's a black box), but it:

1. Parses `<tool_call>` XML declarations from model output
2. Validates against the deny-list
3. Logs results to `tool-audit.jsonl`
4. Flags iterations with `block`-severity violations

### Agent Behavioral Constraints

The model is instructed via constraints.yaml with 25+ (DON'T, DO) pairs covering:
- Working directory discipline (always cd to PROJECT_DIR)
- Sequential story execution (one story per iteration, no skipping ahead)
- Recovery strategy (simplify on timeout, decisive action on idle)
- Quality gates (tests must pass, fix in same iteration)
- UI verification (browser QA with design reference)
- Autonomy (never ask user for next steps)

---

## Metrics and Observability

### Structured Logging

- **context-history.jsonl**: Per-iteration structured records (story, exit code, duration, git diff summary, key decisions)
- **tool-audit.jsonl**: Per-iteration tool call declarations and validation errors
- **Failure history**: Structured entries in session-state.json with timestamps, types, and recovery actions

### Aggregated Metrics (harness status --metrics)

Computed from context history + session state:

| Metric | Source |
|--------|--------|
| Iteration utilization | currentIteration / maxIterations |
| Average iteration duration | context-history.jsonl duration_seconds |
| Story completion rate | completed / (completed + pending + skipped) |
| Average story duration | completedStories[].durationSeconds |
| Failure breakdown by type | failureHistory[].failureType |
| Git throughput | Files changed, lines inserted/deleted |
| Trend sparkline | Exit codes of last 10 iterations |

### Status Display (harness status)

Displays current session state: project, status, session ID, current story with attempt number, phase progress, and queue summary (pending/completed/skipped/failures).

---

## Skills System

Harness includes a **skill-based workflow system** — 18 skills that form a complete development lifecycle from planning to deployment. Skills are Claude Code's native plugin mechanism (SKILL.md files), enhanced with a conflict detection layer that ensures project-level skills take precedence over user-level ones.

### Skill Lifecycle

```
User request
    │
    ▼
Skill Selection ─── Skill Conflict Detector (skill_manager.py)
    │                     Detects if user-level skills would
    │                     intercept project-level skill routing.
    │                     Optionally backs up conflicting user skills.
    ▼
Skill Execution
    │
    ▼
Output / Side Effects
```

The skills are triggered by description text matching. `skill_manager.py` maintains a domain trigger map that detects when a user-level skill's description overlaps with a project skill's domain (e.g., "implement", "prd", "ralph"), and can back up the conflicting user skill to `~/.claude/skills/.harness-backup/`.

### Skill Pipeline

The skills form a **directed lifecycle pipeline**:

```
User Need
    │
    ├── /universal-plan     Requirement decomposition, phase planning
    ├── /strategic-proposal Architecture & strategy reviews
    │
    ▼
    ├── /ready-state        Pre-flight checks before coding
    ├── /bootstrap          Initialize workspace, scaffold project
    │
    ▼
    ├── /prd                Create PRD from task card
    ├── /ralph              Convert PRD → prd.json
    │
    ▼
    ├── /implement          Unified entry: detect manifest/roadmap, launch Ralph
    │   │
    │   ├── Adapter A: manifest.json → phase plans → prd.json → Ralph
    │   ├── Adapter B: ROADMAP.md → task card → /prd → /ralph → Ralph
    │   │
    │   ├── /agent-browser  UI verification during Ralph loop
    │   ├── /quality-gate   Pre-commit quality checks during Ralph loop
    │   ├── /ci-check       CI pipeline check after Ralph completion
    │   └── /merge-completed Feature branch merge and deploy
    │
    ▼
    ├── /backlog-rank       Prioritize and rank backlog items
    ├── /issue-triage       Bug and issue triage
    ├── /figma-ui-plan      Design-to-code pipeline (FigSpec → PRD)
    ├── /axure-ui-plan      Axure prototype → implementation plan
    ├── /ci-status          Quick CI status check
    ├── /strategy-review    Code review and architecture assessment
    └── /create-project     Scaffold new project structure
```

### Key Skills in Detail

#### /implement — Unified Implementation Entry

The `/implement` skill is the **primary entry point** for all implementation work. It follows a 10-step pipeline:

| Step | Description |
|------|-------------|
| 0: Bootstrap + Project + Ready | Resolve PROJECT_NAME, auto-repair, run ready-state checks |
| 1: Sync scripts | Sync `.ralph/` from workspace to project directory |
| 2: Guard — tmux alive? | If a Ralph session exists and is fresh → SKIP |
| 3: Guard — unmerged branches? | Existing feat/* branches → call `/merge-completed` |
| 4: Detect input source | Adapter A (manifest.json) or Adapter B (ROADMAP.md) |
| 5: Validate prd.json | JSON validity, story count > 0 |
| 6: Inject US-FINAL | Idempotent — skip if already present |
| 7: Critic review | Auto-skip in manifest mode; max 2 rounds in roadmap mode |
| 8: Verify CLAUDE.md rules | Required sections present |
| 9: Launch Ralph in tmux | Dynamic iteration limit based on story count |
| 10: Memory Protocol | Save progress to memory, report health |

**Adapter A (Manifest Mode):** When `projects/.ralph/phases/manifest.json` exists. Reads phase plans via `project.py:convert_plan_to_prd()`, generates multi-phase prd.json, launches `ralph.sh --manifest`.

**Adapter B (Roadmap Mode):** When no manifest exists. Picks top ROADMAP.md item, creates task card, runs `/prd` → `/ralph` → generates prd.json, launches ralph.sh directly.

**Dynamic iteration limit:**
- Manifest mode: 20 iterations
- Roadmap mode: 10 (≤4 stories), 15 (≤7), 20 (8+)

#### /ralph — PRD to prd.json Converter

The `/ralph` skill converts markdown PRD to the `prd.json` format. Enforces:

- **Right-sizing**: Each story must be completable in one Ralph iteration (one context window). Rule of thumb: if a change cannot be described in 2-3 sentences, split the story.
- **Dependency ordering**: Stories execute in priority order; earlier stories must not depend on later ones (schema → backend → UI → aggregation).
- **Verifiable acceptance criteria**: Each criterion must be something Ralph can check (not vague). Every story must include "Typecheck passes". UI stories must include "Verify in browser using agent-browser skill".
- **US-FINAL convention**: The last story in every prd.json creates a feature branch, archives the run, writes MERGE_REQUEST.md, and verifies CI is green.

#### /agent-browser — UI Verification

Integrated into Ralph's inner loop for UI stories. After implementation, the agent-browser skill is invoked to navigate to the affected page, take screenshots, and verify visual fidelity against design references. Screenshots are saved to `$PROJECT_DIR/screenshots/<story-id>-qa.png`.

#### /prd — Task Card to PRD

Converts a task card (`projects/$PROJECT_NAME/tasks/_backlog/`) into a structured PRD markdown file.

### Runnable Helpers

Three skills provide command-line tooling independent of the Ralph loop:

- **`ci-status/ci-local.sh`** — Runs local CI checks (lint, typecheck, test) and reports results
- **`create-project/create-project.sh`** — Interactive project scaffolding
- **`figma-ui-plan/figma-export.sh`** — Exports Figma design tokens for code generation
- **`figma-ui-plan/visual-qa-diff.py`** — Pixel-level screenshot comparison for visual regression

### Conflict Detection

The `skill_manager.py` module addresses a concrete Claude Code behavior: while project-level skills have highest **load** priority, skill **selection** is description-based. A user-level skill with a broad description can intercept invocations meant for project-level skills.

The detector:
1. Scans `~/.claude/skills/` for user-level skills
2. Compares against project skills (`workspace/.claude/skills/`)
3. Flags conflicts by: exact name match OR description overlap with domain trigger phrases
4. Optionally backs up conflicting user skills to `~/.claude/skills/.harness-backup/`

15 domain trigger sets cover all project skills (universal-plan, prd, implement, ralph, agent-browser, etc.) with multi-language trigger phrases (English + Chinese).

---

## Testing Philosophy

The Python layer is designed for testability:

- **Pure functions**: state operations accept/return typed models, all I/O goes through Path parameters
- **No global state**: each module is self-contained with lazy caches that can be invalidated for testing
- **Focused schema**: Pydantic v2 models handle validation, reducing boilerplate in business logic

Test coverage spans: audit rules, recovery fallback chains, dual-state consistency, idempotency, metrics formatting, working tree guard, state machine transitions, and PRD story order validation.
