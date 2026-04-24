---
name: universal-plan
description: |
  Universal requirement decomposition — analyzes ANY requirement (feature, bug, refactor, perf, docs, infra)
  and generates a structured implementation plan with task breakdown, dependency graph, and execution routing.
  Framework-agnostic, tech-stack-aware, adaptive phase planning.
  TRIGGER when: user says "plan" (bare word, not "plan this feature" or "write a prd"),
  "拆解", "拆分任务", "设计方案", "给我个计划", or asks to break down ANY requirement before implementation.
  ALSO TRIGGER: when user describes a feature/bug/refactor without asking to implement immediately.
  DO NOT trigger when user explicitly asks for a PRD document — that routes to /prd skill.
---

# Universal Requirement Decomposition

Analyze any requirement and produce a structured, actionable implementation plan.

## Core Rule

**This skill is PLANNING ONLY. It must NEVER write code, create files, or spawn execution agents.**
The sole output is a plan document + a confirmation question. Execution happens via `/implement` skill after explicit user approval.

## Git Repository Rule (CRITICAL)

**All git operations run inside `projects/$PROJECT_NAME/` — NEVER at the workspace root.**

## Decision Flow

```
User Requirement (any format)
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 1: Requirement Classification      │
│ Detect type: Feature / Bug / Refactor   │
│ / Performance / Docs / Infra / Mixed    │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 2: Context Discovery               │
│ Detect tech stack, existing patterns    │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 3: Atomic Decomposition            │
│ Break into smallest verifiable units    │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 4: Dependency Analysis             │
│ Build directed graph, find parallelism  │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 5: Phase Routing                   │
│ Select template → adapt to scope        │
│ See: internals/phase-templates.md       │
└─────────────────────────────────────────┘
    │
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 6: Deep Analysis (conditional)     │
│ Spawn sub-agents for complex plans      │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ Step 7: Generate Plan                   │
│ Output plan with budget management      │
└─────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────┐
│ HARD STOP: Wait for User Confirmation   │
│ Do NOT proceed to implementation        │
└─────────────────────────────────────────┘
```

## Step 1: Requirement Classification

Analyze the user's input to determine the primary type:

| Type | Keywords / Patterns | Phase Template |
|------|---------------------|----------------|
| **Feature** | "add", "support", "new", "implement" | `feature` (adaptive phases) |
| **Bug** | "fix", "bug", "error", "crash" | `bug` (diagnose → fix → verify) |
| **Refactor** | "refactor", "rewrite", "clean up" | `refactor` (analyze → migrate → verify) |
| **Performance** | "slow", "optimize", "cache", "latency" | `performance` (benchmark → optimize) |
| **Documentation** | "doc", "README", "guide" | `docs` (audit → write → review) |
| **Infrastructure** | "CI/CD", "docker", "deploy", "config" | `infra` (design → implement → validate) |
| **Mixed** | Multiple types in one request | `mixed` (decompose into sub-plans) |

**Rules:**
- Default to `feature` if ambiguous
- "fix" + "refactor" → classify as `bug` (fix first)
- "optimize" + "rewrite" → classify as `refactor` with perf targets

## Step 2: Context Discovery

Before planning, gather project context:

```bash
# Detect tech stack
ls projects/$PROJECT_NAME/package.json 2>/dev/null && cat projects/$PROJECT_NAME/package.json | grep -E '"dependencies"|"devDependencies"' -A 20
ls projects/$PROJECT_NAME/backend/package.json 2>/dev/null
ls projects/$PROJECT_NAME/frontend/package.json 2>/dev/null

# Detect existing patterns
find projects/$PROJECT_NAME -name "*.ts" -o -name "*.vue" -o -name "*.tsx" | head -20
ls projects/$PROJECT_NAME/src/ 2>/dev/null || ls projects/$PROJECT_NAME/frontend/src/ 2>/dev/null
```

## Step 3: Atomic Decomposition

Break the requirement into **atomic tasks** — the smallest unit of work that can be independently completed and verified.

**Each atomic task must have:**
- **ID**: `US-NNN` (User Story — used by Ralph parser)
- **Type**: `backend` | `frontend` | `integration` | `test` | `config` | `docs`
- **Description**: One sentence, action-oriented
- **Inputs**: Dependencies from other tasks
- **Outputs**: Artifacts produced
- **Verification**: How to verify it's done
- **Complexity**: `S` (1-2h) | `M` (2-4h) | `L` (4-8h) | `XL` (1-2d)

**Heuristics:**
- One API endpoint = one task
- One DB entity = one task
- One UI screen = one task
- One reusable component = one task
- If a task has "and" in description → split it

**Example:**
```
"Add user authentication with JWT"
├── [US-001] Create User entity
├── [US-002] Password hashing utility
├── [US-003] POST /auth/register endpoint
├── [US-004] POST /auth/login endpoint
├── [US-005] JWT generation/validation
├── [US-006] Auth middleware
├── [US-007] Login UI page
├── [US-008] Register UI page
├── [US-009] Auth state management
└── [US-010] E2E test: full auth flow
```

## Step 4: Dependency Analysis

Build a dependency graph to determine execution order and parallelization.

### Dependency Types

| Type | Notation | Meaning |
|------|----------|---------|
| **Hard** | A → B | B cannot start until A completes |
| **Soft** | A ~~> B | B can start with mocks/stubs |
| **Parallel** | A \| B | A and B can run simultaneously |
| **Mutual** | A <> B | Must be done together (atomic) |

### Rules

- Database schema tasks are always hard dependencies for API tasks
- API contracts are hard dependencies for frontend tasks
- UI components can be built in parallel if they don't share state
- E2E tests depend on all integration points being ready

## Step 5: Phase Routing

Select phase template based on requirement type and complexity.

**Adaptive rules:**
- Small feature (≤5 atomic tasks): 1-2 phases (Foundation + combined Core)
- Medium feature (6-10 tasks): 3 phases (Foundation + Backend + Frontend)
- Large feature (11-15 tasks): 4-5 phases (+ Integration + Polish)
- **>15 tasks: MUST split into multiple independent features** — each gets its own plan

**Available templates:** `feature`, `bug`, `refactor`, `performance`, `docs`, `infra`

→ **Full template definitions:** `internals/phase-templates.md`

## Step 6: Deep Analysis (conditional)

When the plan meets **any** of these triggers, spawn parallel sub-agents before generating the final plan:

| Trigger | Condition |
|---------|-----------|
| **High risk** | Risk Level = `High` |
| **Large scope** | Atomic tasks > 10 |
| **Multi-stack** | Backend + Frontend + Infra all involved |
| **Mixed type** | Multiple requirement types in one request |
| **User asks** | User explicitly requests "deep analysis" or "multi-perspective review" |

If **no trigger** matches, skip this step entirely and proceed to Step 7.

### 6a. Spawn Parallel Sub-agents

Launch 3 Agent tool calls **in a single message** (parallel execution). Each agent is defined in `.claude/agents/`:

| Sub-agent | Agent file | Perspective | Model |
|-----------|-----------|-------------|-------|
| **Implementer** | `.claude/agents/implementer.md` | Technical approach, affected files, architecture, implementation order | sonnet |
| **Critic** | `.claude/agents/critic.md` | Edge cases, security, performance, failure modes, hidden dependencies | sonnet |
| **PM** | `.claude/agents/pm.md` | Task granularity, contract boundaries, model delegation, execution ordering | sonnet |

Pass each sub-agent:
- Complete requirement description from the user
- Detected tech stack (from Step 2)
- Atomic task list (from Step 3, draft)
- Dependency graph (from Step 4, draft)
- Instruction to follow their agent definition's output format exactly

**Rules:**
- Sub-agents do NOT see each other's output
- Sub-agents must NOT write code or create files
- Each sub-agent returns a structured analysis (bullet points, max 500 words)

### 6b. Expert AI Council

Launch a single Agent tool call using the council agent (`.claude/agents/council.md`):

```
Implementer Analysis ──┐
Critic Analysis ───────┼──→ Council ──→ Unified Review Report
PM Analysis ───────────┘
```

Pass the Council:
- All three sub-agent analyses
- Original atomic task list and dependency graph
- Phase template selection

The Council produces a **Unified Review Report** covering:
1. **Discrepancies** — where sub-agents disagree
2. **Omissions** — what the draft plan missed
3. **Refinements** — recommended changes to tasks, dependencies, or phases
4. **Risk Adjustments** — revised risk level with justification

### 6c. Apply Review to Plan

Merge the Council's Unified Review Report into the plan:

- Add/modify atomic tasks based on omissions discovered
- Adjust dependency edges based on hidden dependencies
- Update risk level if Critic raised new concerns
- Add mitigation items to Risk Assessment section
- **Do NOT add new phases** — refinements stay within existing phase structure

**If this step was skipped (no trigger)**, use the draft from Steps 3–5 directly.

## Step 7: Generate Plan

### Context Budget Management

Before generating the plan, assess context window usage:

```
Current Context Usage Estimate:
├── System prompt: ~2K tokens
├── Tool schemas: ~3K tokens
├── Memory files: ~1K tokens
├── Conversation history: ~X tokens
└── Available for plan: ~{remaining} tokens
```

**Context compression rules (trigger when >70% usage):**

| Priority | Action | What happens |
|----------|--------|-------------|
| P0 | Keep intact | System prompt, current user message, tool schemas |
| P1 | Summarize | Earlier conversation turns → bullet-point summary |
| P2 | Compress | Tool call details older than 5 turns → result only |
| P3 | Archive | Completed analysis steps → conclusion only |
| P4 | Evict | Oldest tool calls → "[Tool result archived]" |

**Never compress:**
- Current requirement being planned
- Dependency graph (needed for phase routing)
- Atomic task list (core output)
- User's last 3 messages

### Output Rules (CRITICAL)

**Step 7 ONLY outputs the plan as conversation text. NO files are written. NO tools are called.**

The plan is presented as markdown text in the response. It is NOT written to disk.

```markdown
# Implementation Plan: {Requirement Summary}

## Overview
- **Type**: {Feature | Bug | Refactor | Performance | Docs | Infra | Mixed}
- **Scope**: {Brief description}
- **Total Atomic Tasks**: N
- **Estimated Duration**: {Sum of complexities}
- **Tech Stack**: {Detected from project}
- **Risk Level**: {Low | Medium | High}

## Context
- **Project**: $PROJECT_NAME
- **Backend**: {framework + language}
- **Frontend**: {framework + language}
- **Database**: {type}
- **Key Conventions**: {list relevant patterns}

## Atomic Tasks

### [US-001] {Story Title}
- **Type**: {backend|frontend|integration|test|config|docs}
- **Complexity**: {S|M|L|XL}
- **Description**: {One sentence}
- **Inputs**: {Dependencies}
- **Outputs**: {Artifacts produced}
- **Acceptance Criteria**:
  1. {Criterion 1}
  2. {Criterion 2}

## Dependency Graph

```text
{ASCII diagram or list format}
```

## Phase Breakdown

### Phase 1: {Title}
**Tasks**: US-001, US-002, ...
**Goal**: {One sentence}
**Deliverable**: {What completes this phase}
**Parallelizable**: Yes/No

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| {Description} | Low/Med/High | Low/Med/High | {Action} |

## Verification Strategy

### Unit Tests
- {What to unit test}

### Integration Tests
- {What to integration test}

### E2E Tests (if applicable)
- {Critical user journey}

## Rollback Plan
- {How to revert if things go wrong}
```

### Phase Assignment Rules

1. **Foundation first**: DB schema, shared types, base config → Phase 1
2. **API before UI**: Backend endpoints → Phase 2; Frontend pages/components → Phase 3
3. **Test embedded**: Every backend/frontend story MUST include its own unit test as acceptance criteria — testing is not a separate phase
4. **Parallel maximization**: No-dependency tasks → same phase
5. **Integration immediately after Core**: Phase 4 follows Phase 3 directly — no gap between UI and integration
6. **Polish at end**: Docs, cleanup, performance tweaks, edge cases → Phase 5 only

## HARD STOP: Wait for Confirmation

**CRITICAL: After outputting the plan, STOP. Do NOT write code. Do NOT spawn agents. Do NOT create files.**

Required behavior:
1. Output the complete plan as **conversation text only** (Step 7 format)
2. Ask: "Confirm this plan, or would you like to modify it?"
3. Wait for user response
4. If user requests changes → revise the plan text, then ask again
5. **Only after explicit user confirmation** ("go ahead", "looks good", "start"):
   - Generate `projects/.ralph/phases/manifest.json`
   - Generate `projects/.ralph/phases/phase-N-plan.md` for each phase
   - Tell user to run `/implement` or `harness run --manifest`

**Step 7 = TEXT OUTPUT ONLY. NO FILES. NO TOOLS. Violation = skill failure.**

## Phase Orchestration (After Confirmation)

After user confirms the plan, follow this exact sequence. **Do NOT deviate. Do NOT write source code.**

### Step 0: Task → Story Mapping (CRITICAL)

The conversation plan uses `US-NNN` identifiers. When writing phase files, you must preserve these exact IDs and transform each task into a story with acceptance criteria.

**Mapping rules:**
1. Each `US-NNN` task from the conversation plan becomes one story in the phase file
2. Story heading: `## US-NNN: {Task Title}` (use the exact ID from the plan)
3. The task's `Description` and `Acceptance Criteria` become bullet points under the heading
4. If a task has no explicit acceptance criteria, use its description as the single acceptance criterion

**Example conversion:**

Conversation plan:
```
[US-001] Create User entity
- Description: Create Prisma User model with email, passwordHash, name, status
- Acceptance Criteria:
  1. User model has id, email, passwordHash, name, status, roleId, createdAt
  2. Role model has id, name, description, associated permissions
```

Phase file output:
```markdown
## US-001: Create User entity
- Create Prisma User model with email, passwordHash, name, status
- User model has id, email, passwordHash, name, status, roleId, createdAt
- Role model has id, name, description, associated permissions
```

### Step A: Create `projects/.ralph/phases/manifest.json`

```json
{
  "version": 1,
  "project": "$PROJECT_NAME",
  "totalPhases": 5,
  "phases": [
    {
      "number": 1,
      "title": "Phase Title",
      "planFile": "phase-1-plan.md",
      "tasks": ["US-001", "US-002"],
      "branchName": "agent/$PROJECT_NAME",
      "description": "One sentence describing what this phase delivers"
    }
  ]
}
```

### Step B: Create `projects/.ralph/phases/phase-N-plan.md` for each phase

**CRITICAL: This format MUST match what `convert_plan_to_prd` parses.**
Stories are identified by `## US-XXX` headings. Bullet points under each heading become acceptance criteria.

```markdown
# Phase N: [Title]

branch: agent/$PROJECT_NAME

## US-001: [Story title]
- Acceptance criterion 1
- Acceptance criterion 2
- Acceptance criterion 3

## US-002: [Story title]
- Acceptance criterion 1
- Acceptance criterion 2
```

**Rules:**
- Each story must have a `## US-XXX: Title` heading (US-001, US-002, ...)
- Bullet points (`- `) under the heading are acceptance criteria
- Do NOT use `## Tasks`, `## Dependencies`, or `## Verification` sections — they are ignored by the parser
- Story IDs must start with `US-` followed by digits

### Step C: Final Message (Do NOT write code here)

After all files are written, output exactly:

```
Plan files generated. To start execution, run:

  /implement

or

  harness run --manifest projects/.ralph/phases/manifest.json
```

**File Path Enforcement:**
- manifest.json → `projects/.ralph/phases/manifest.json`
- phase plans → `projects/.ralph/phases/phase-N-plan.md`
- **NEVER write to** `templates/`, `projects/$PROJECT_NAME/src/`, or any source directory

**NEVER write source code, schema files, or component code at this stage. The actual implementation is handled by the `/implement` skill or `harness run`.**

## Common Violations (DO NOT DO THESE)

| Violation | What happens | Why it's wrong |
|-----------|-------------|----------------|
| Write `task_plan.md` to `templates/` during Step 7 | Violates HARD STOP | Plan text must be conversation output only; files go to `projects/.ralph/phases/` AFTER confirmation |
| Write `.prisma` schema | Skips manifest generation | Schema belongs in Phase 1, executed by Ralph |
| Create Vue/React components | Skips phase planning | UI belongs in designated UI phase |
| Write API controllers | Skips backend phase | Backend code belongs in designated API phase |
| Add tasks to Claude Code task list | Bypasses Ralph loop | Task list is ephemeral; manifest is the SSOT |
| Directly call tools like Write/Edit on source files | Violates skill contract | Only manifest + plan files should be written, and ONLY after user confirmation |

→ **Execution details, loop protection, concurrency control:** `internals/execution.md`

## Memory Protocol

**Log** — append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:

```markdown
## Universal-Plan — HH:MM UTC
- **Result**: Plan generated for {type} — N atomic tasks, M phases
- **Action**: Awaiting user confirmation before /implement
- **Observation**: [one sentence about complexity or risk]
```

## Special Cases

### Mixed Requirements

When a request contains multiple types (e.g., "fix this bug and refactor the module"):
1. Decompose into separate sub-plans
2. Order by dependency: bug fix before refactor
3. Generate a combined manifest with phases from all sub-plans

### Vague Requirements

When the requirement is unclear or underspecified:
1. Identify ambiguity points
2. Make reasonable assumptions
3. **Explicitly list assumptions** in the plan
4. Ask user to confirm assumptions before proceeding

### No Existing Project

If no project exists at `projects/$PROJECT_NAME/`:
1. Ask user for project name
2. Suggest using `/create-project` skill first
3. Do NOT generate a plan without a target project

## Internal Modules

| Module | Path | Contents |
|--------|------|----------|
| Phase Templates | `internals/phase-templates.md` | 6 phase templates + assignment rules |
| Execution | `internals/execution.md` | Manifest format, loop protection, concurrency |
| Security | `internals/security.md` | Permission matrix, sensitive ops, planning-phase guards |
| Efficiency | `internals/efficiency.md` | Prompt caching, tool batching, model routing, token budget |
