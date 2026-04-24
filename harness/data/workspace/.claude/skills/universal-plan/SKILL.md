---
name: universal-plan
description: |
  Universal requirement decomposition — analyzes ANY requirement (feature, bug, refactor, perf, docs, infra)
  and generates a structured implementation plan with task breakdown, dependency graph, and execution routing.
  Framework-agnostic, tech-stack-aware, adaptive phase planning.
  TRIGGER when: user says "plan" (bare word, not "plan this feature" or "write a prd"),
  "拆解", "拆分任务", "设计方案", "给我个计划", "规划", "给我规划",
  "帮我想想", "讨论一下", "brainstorm",
  or asks to break down ANY requirement before implementation.
  ALSO TRIGGER: when user describes a feature/bug/refactor without asking to implement immediately.
  Supports brainstorming mode (Phase 0): auto-detects vague/exploratory input and
  guides users through structured Q&A to converge requirements before planning.
  Use "brainstorm" or "我想讨论一下" to explicitly enter brainstorming mode.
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
    ├── Clear/Concrete ───────────────────────┐
    │                                       │
    └── Vague/Exploratory ──→ Phase 0:      │
                             Brainstorming  │
                             Mode           │
                              │              │
                              ▼              │
                          Requirements     │
                          Memo ─────────────┤
                                            │
                                            ▼
┌───────────────────────────────────────────────┐
│ Step 1: Requirement Classification             │
│     Uses Memo if available, else raw input     │
│ Feature / Bug / Refactor / Perf / Docs / Infra │
└───────────────────────────────────────────────┘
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

---

## Phase 0: Brainstorming Mode (Optional Entry Gate)

**MUST evaluate entry conditions below before touching Step 1-7.** Do not skip this evaluation even if the user's input seems like a request for planning.

### Entry Condition

**Enter brainstorming mode IMMEDIATELY when ANY of these are true (do not skip):**

1. **User says "brainstorm", `/brainstorm`, "我想讨论", "帮我分析", "想一个"** — explicit entry command
2. **Input contains any Chinese planning/design keyword:** "规划", "给我规划", "帮我规划", "帮我想想", "讨论一下", "设计方案", "你觉得"
3. **Input is vague or exploratory** (< 3 sentences with uncertainty markers, or no specific tech stack / framework mentioned)
4. **Input describes a general concept** without concrete technical requirements — even if it includes action verbs

**CRITICAL — Chinese input rule:**
- If the user's input is in Chinese and contains "规划", "设计", "方案", "想想", "讨论", "你觉得", "帮我想" — **MUST enter Phase 0**. Do NOT skip even if the input includes action verbs (e.g., "帮我规划一个店铺功能" → Phase 0, not Step 1).
- The only exception is when the user explicitly says "直接开始" or "skip brainstorming".

**Skip brainstorming mode ONLY when:**
- Input contains specific tech-stack references AND concrete action verbs AND clear scope boundaries (e.g., "Add JWT auth with refresh tokens to the NestJS /auth endpoints")
- User explicitly says "skip brainstorming" or "直接开始"

→ **Full heuristics and detection rules:** `internals/brainstorming.md`

### Process (确认/修改/跳过 Pattern)

After each question is answered, ALWAYS pause for user confirmation before moving to the next question.

**Per-step flow:**

```
Ask Q1 → User answers → Show current field → 确认/修改/跳过? → Next question
                                          ↓
                                    确认 → proceed
                                    修改 → update field, re-show
                                    跳过 → skip field, proceed
```

**Steps:**
1. Acknowledge the idea and initialize an empty **Requirements Memo**
2. Ask Q1, wait for user's answer
3. **Synthesize the answer** and show the updated field inline
4. **Show the current memo state** (only field just filled + previous confirmed fields)
5. **Ask: "确认 / 修改 / 跳过？"** — wait for user response
   - **确认** → field is confirmed, proceed to next question
   - **修改** → user provides revised input, update field, re-display, re-ask 确认/修改/跳过
   - **跳过** → leave field blank, proceed to next question
6. Repeat for Q2–Q7, always confirming each field before advancing
7. After Q7 (or user says "够了"): show **complete memo**, ask final confirmation
8. On confirm → enter Step 1

**Each turn output format:**

```
## 当前进度 (Progress)
核心问题: {confirmed value} ✅
目标用户: (pending)
核心能力: (pending)
...

## 当前问题
Q3: What are the 2-3 must-have capabilities?

→ 确认 / 修改 / 跳过 / 够了
```

### Q&A Sequence

| # | Question | Memo Field | Purpose |
|---|----------|------------|---------|
| 1 | "Tell me about the core problem or opportunity you see." | Core Problem | Open-ended exploration |
| 2 | "Who would use or benefit from this?" | Target Users | Stakeholder identification |
| 3 | "What are the 2-3 must-have capabilities?" | Key Capabilities | Scope conception |
| 4 | "What's in scope vs. explicitly out of scope?" | Scope Boundaries | Boundary setting |
| 5 | "How would you know this is successful?" | Success Criteria | Validation criteria |
| 6 | "Any realistic constraints — tech, timeline, team?" | Constraints | Constraint discovery |
| 7 | "Anything else we haven't covered?" | Additional Notes | Open floor |

**Each turn output must include:**
1. **Progress bar** — ✅ for confirmed fields, (pending) for remaining
2. **Current question** — the next question to answer
3. **Action prompt** — "确认 / 修改 / 跳过 / 够了"

→ **Full Q&A prompts, synthesis rules, examples:** `internals/brainstorming.md`

### Exit and Final Confirmation

When user says "够了" / "done" / "finalize" (or after Q7 cycle completes):

1. Display the **complete Requirements Memo** (all fields, confirmed or skipped)
2. Ask: "请确认以下需求备忘录：确认 / 修改 / 重新开始？"
   - **确认** → "Proceeding to Step 1 with the memo as input." → enter Step 1
   - **修改** → ask which field to refine → update → re-display → re-ask confirm
   - **重新开始** → reset memo, restart Phase 0 from Q1

## Step 1: Requirement Classification

**IMPORTANT — Phase 0 gate:**
You MUST NOT reach Step 1 until Phase 0 entry conditions have been evaluated. If the input triggers any Phase 0 condition, go back to Phase 0 first. Step 1 is ONLY for inputs that have explicitly passed (or been skipped by) Phase 0.

**Input priority:**
1. If a **Requirements Memo** exists (from Phase 0), use it as the primary input. Classify based on the memo's "Core Problem" and "Key Capabilities" sections.
2. If no memo exists, use the raw user input directly (backwards compatible).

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
- One `npm install` or dependency installation = one task
- If a task has "and" in description → split it

**Scaffold/Init tasks — MUST split:**
Stories like "初始化项目骨架" or "Initialize project" are too large for a single iteration. Split into:
- **Project scaffold**: `nest new` / `npm create vite` → basic project structure
- **Toolchain config**: ESLint, Prettier, tsconfig strict mode
- **Database integration**: Prisma install + schema file + PostgreSQL connection config
- **Initial migration**: `prisma migrate dev` + connection verification
- **Lint check**: `npm run lint` passes

Each sub-task gets its own `US-NNN` ID and ≤3 acceptance criteria.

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

Launch 3 Agent tool calls **in a single message** (parallel execution):

| Sub-agent | File | Perspective |
|-----------|------|-------------|
| **Implementer** | `.claude/agents/implementer.md` | Technical approach, architecture, implementation order |
| **Critic** | `.claude/agents/critic.md` | Edge cases, security, performance, failure modes |
| **PM** | `.claude/agents/pm.md` | Task granularity, contract boundaries, execution ordering |

**Rules:**
- Sub-agents do NOT see each other's output
- Sub-agents must NOT write code or create files
- Each returns structured analysis (bullet points, max 500 words)

### 6b. Expert AI Council

Launch a single Agent call using `.claude/agents/council.md`:

```
Implementer ──┐
Critic ───────┼──→ Council ──→ Unified Review Report
PM ───────────┘
```

The Council produces a **Unified Review Report** covering:
1. **Discrepancies** — where sub-agents disagree
2. **Omissions** — what the draft plan missed
3. **Refinements** — recommended changes to tasks, dependencies, or phases
4. **Risk Adjustments** — revised risk level with justification

### 6c. Apply Review to Plan

Merge the Council's report into the plan:
- Add/modify tasks based on omissions
- Adjust dependency edges
- Update risk level and mitigations
- **Do NOT add new phases** — refinements stay within existing phase structure

If no trigger matched in Step 6, use the draft from Steps 3–5 directly.

## Step 7: Generate Plan

**Step 7 ONLY outputs the plan as conversation text. NO files are written. NO tools are called.**

→ **Full output format template:** `internals/output-format.md`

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
1. Output the complete plan as **conversation text only**
2. Ask: "Confirm this plan, or would you like to modify it?"
3. Wait for user response
4. If user requests changes → revise the plan text, then ask again
5. **Only after explicit user confirmation** ("go ahead", "looks good", "start"):
   - Generate `projects/.ralph/phases/manifest.json`
   - Generate `projects/.ralph/phases/phase-N-plan.md` for each phase
   - Tell user to run `/implement` or `harness run --manifest`

## Phase Orchestration (After Confirmation)

After user confirms the plan, follow this exact sequence. **Do NOT deviate. Do NOT write source code.**

→ **Full file format details:** `internals/phase-files.md`

### Execution Order

1. **Task → Story Mapping**: Preserve `US-NNN` IDs. Each task becomes a story with `## US-NNN: Title` heading and bullet-point acceptance criteria.
2. **Write manifest.json**: `projects/.ralph/phases/manifest.json`
3. **Write phase-N-plan.md**: One file per phase
4. **Output final message**:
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

**NEVER write source code at this stage. Implementation is handled by `/implement` or `harness run`.**

## Common Violations

- ❌ Write plan to `templates/` during Step 7 — violates HARD STOP; files go to `projects/.ralph/phases/` AFTER confirmation
- ❌ Write `.prisma` schema — skips manifest generation; belongs in Phase 1, executed by Ralph
- ❌ Create Vue/React components — skips phase planning; UI belongs in designated UI phase
- ❌ Write API controllers — skips backend phase; belongs in designated API phase
- ❌ Add tasks to Claude Code task list — bypasses Ralph loop; task list is ephemeral, manifest is the SSOT
- ❌ Directly call Write/Edit on source files — violates skill contract; only manifest + plan files after confirmation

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

### Vague Requirements (Brainstorming Mode Aware)

When the requirement is unclear or underspecified AND the user skipped brainstorming mode:
1. Offer to enter Phase 0 (Brainstorming Mode) now
2. If user declines, follow the original path:
   a. Identify ambiguity points
   b. Make reasonable assumptions
   c. **Explicitly list assumptions** in the plan
   d. Ask user to confirm assumptions before proceeding

**If the requirement came from brainstorming mode (Requirements Memo exists), this section is typically unnecessary — the memo already clarified ambiguities.**

### No Existing Project

If no project exists at `projects/$PROJECT_NAME/`:
1. Ask user for project name
2. Suggest using `/create-project` skill first
3. Do NOT generate a plan without a target project

## Internal Modules

| Module | Path | Contents |
|--------|------|----------|
| Phase 0: Brainstorming | `internals/brainstorming.md` | Entry conditions, Q&A flow, memo format, edge cases |
| Phase Templates | `internals/phase-templates.md` | 6 phase templates + assignment rules |
| Output Format | `internals/output-format.md` | Full plan output template + context budget |
| Phase Files | `internals/phase-files.md` | manifest.json + phase-N-plan.md format |
| Execution | `internals/execution.md` | Loop protection, concurrency, manifest format |
| Security | `internals/security.md` | Permission matrix, sensitive ops, guards |
| Efficiency | `internals/efficiency.md` | Prompt caching, tool batching, token budget |
