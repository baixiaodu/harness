---
name: universal-plan
description: |
  Universal requirement decomposition — analyzes ANY requirement (feature, bug, refactor, perf, docs, infra)
  and generates a structured implementation plan with task breakdown, dependency graph, and execution routing.
  Framework-agnostic, tech-stack-aware, adaptive phase planning.
  TRIGGER when: user says "plan" (bare word, "plan this feature"), "拆解", "拆分任务", "设计方案",
  "给我个计划", "规划", "给我规划", "帮我想想", "讨论一下", "brainstorm",
  or describes a feature/bug/refactor without asking to implement immediately.
  Supports brainstorming mode (Phase 0): auto-detects vague/exploratory input and
  guides users through structured Q&A to converge requirements before planning.
  Use "brainstorm" or "我想讨论一下" to explicitly enter brainstorming mode.
  DO NOT trigger when user explicitly asks for a PRD document — that routes to /prd skill.
---

# Universal Requirement Decomposition

**PLANNING ONLY — never write code, create files, or spawn execution agents.**
Output is conversation text + manifest files. Execution via `/implement` after user approval.
**Git operations inside `projects/$PROJECT_NAME/`, never at workspace root.**

## Decision Flow

```
Input → Clear ─────────────────────────────┐
        └ Vague → Phase 0 (Brainstorming) ─→ Requirements Memo ─┤
                                                                  ▼
  [Step 1 Classification] → [Step 2 Context] → [Step 3 Decomposition]
         → [Step 4 Dependency] → [Step 5 Routing] → [Step 6 Deep Analysis?]
         → [Step 7 Generate Plan] → HARD STOP (wait for confirmation)
```

---

## Phase 0: Brainstorming Mode (Optional Entry Gate)

**MUST evaluate entry before touching Step 1.**

**Enter when ANY:** user says brainstorm/我想讨论/帮我分析; Chinese contains 规划/设计/方案/讨论/你觉得; input <3 sentences, vague, no tech stack; describes a concept without concrete requirements.

**Chinese rule:** 规划/设计/方案/想想/讨论/你觉得/帮我想 → MUST Phase 0, **overrides ALL skip conditions**. The only exception is user explicitly saying "直接开始" or "skip brainstorming".

**Skip only when:** NONE of the Enter conditions match AND input has specific tech-stack + concrete action verbs + clear scope boundaries.

→ **Full heuristics:** `internals/brainstorming.md`

### Process (Structured AskUserQuestion — 3 rounds)

**MANDATORY: Present ALL questions via `AskUserQuestion` tool calls with structured options (checkboxes/radio). NEVER ask open-ended text questions.**

**Step A — Analyze Input:** After entering Phase 0, analyze user's vague input to infer domain and generate option pools. → Domain inference table: `internals/brainstorming.md` Section 2

**Step B — Round 1 (Q1-Q4):** Present up to 4 questions in one AskUserQuestion call:

| # | Dimension | Type | Memo Field |
|---|-----------|------|------------|
| Q1 | Core Problem | singleSelect (4-6 inferred + Other) | 核心问题 |
| Q2 | Core Capabilities | multiSelect (4-8 from domain pool + Other) | 核心能力 |
| Q3 | Scope Level | singleSelect (MVP/Standard/Full) | 范围 |
| Q4 | Target Users | multiSelect, conditional | 目标用户 |

**Step C — Round 2 (Q5-Q7):** Based on Round 1 answers, present remaining dimensions:

| # | Dimension | Type | Memo Field |
|---|-----------|------|------------|
| Q5 | Key Constraints | multiSelect (Tech/Timeline/Team/Budget/Compliance) | 约束条件 |
| Q6 | Success Criteria | singleSelect (inferred from Q1+Q2) | 成功标准 |
| Q7 | Out-of-Scope | multiSelect, optional | 排除项 |

**Step D — Final Confirmation:** Show synthesized Requirements Memo, then AskUserQuestion (确认/修改/重新开始) → confirm → Step 1.

→ **Full call specs, domain mapping, flow examples:** `internals/brainstorming.md`

## Steps 0–7

| Step | What | Reference |
|------|------|-----------|
| **0: Project Detection** | FIRST: Check if running inside an existing project directory. If cwd has `.git/` and is under `projects/`, use that project name as `$PROJECT_NAME`. If no existing project, derive name from requirement (kebab-case) or ask user. | — |
| **1: Classification** | Phase 0 gate. Memo → classify, else raw input. Types: Feature/Bug/Refactor/Perf/Docs/Infra. "fix+refactor" → Bug. Default Feature. | — |
| **1.5: Wiki Context** | If `wiki/pages/` exists and has pages for $PROJECT_NAME: run `/wiki-query "$PROJECT_NAME architecture tech-stack data-model"` → use wiki findings as **primary** project context. If wiki covers tech stack and architecture, skip mechanical file detection. If no wiki pages: fall through to Step 2. | — |
| **2: Context Discovery** | If wiki context available (Step 1.5), use it directly. **Fallback**: detect tech stack via package.json, tsconfig, existing source patterns. | — |
| **3: Decomposition** | Break into `US-NNN` tasks. 1 endpoint/entity/screen = 1 task. **"and" in description → split.** Scaffold → separate tasks: project setup, toolchain, DB, migration, lint. | `output-format.md` |
| **4: Dependency** | Directed graph. Rules: DB schema → hard dep for API; API contracts → hard for frontend; UI parallel if no shared state; E2E depends on all integration points. | — |
| **5: Routing** | Assign complexity (S/M/L/XL) and type per story. Document dependencies. Phase count and grouping are computed algorithmically by `adaptive_compute_phases`. Templates: feature/bug/refactor/perf/docs/infra. | `phase-templates.md` |
| **6: Deep Analysis** | Conditional. Parallel Implementer+Critic+PM when risk=high, >10 tasks, multi-stack, mixed type. Council → Unified Review Report. | `execution.md` |
| **7: Generate** | Conversation text only. **Phase rules: (1) Foundation first. (2) API before UI. (3) Test embedded in every story — NOT a separate phase. (4) Parallel max. (5) Integration immediately after core, no gap. (6) Polish last.** | `output-format.md` |

## HARD STOP: Present AskUserQuestion Immediately

1. Output plan as conversation text
2. **Present confirmation + next-step via `AskUserQuestion`** — do NOT ask plain text "请确认" or "would you like to modify it?".
   → Full options + action contract: `internals/phase-files.md` § Final Confirmation
3. **Do NOT write manifest/phase files before user selects an option.** Files are written inside the action contract.
4. On `立即开始执行`: write files → set `planned` marker → `Skill(skill="implement")`
5. On `还要改方案`: revise plan → re-present AskUserQuestion

→ **File formats + AskUserQuestion spec:** `internals/phase-files.md`

## Violations

- Writing source code (`.prisma`, Vue, React, API controllers) during planning
- Writing plans to `templates/` — output to `.ralph/projects/$PROJECT_NAME/phases/` AFTER confirmation
- Claude Code task list → manifest is SSOT
- Spawning execution agents during planning

## Special Cases

- **Mixed**: Decompose, order by dependency, combined manifest
- **Vague (no Phase 0)**: Offer Phase 0; if declined, list assumptions in plan
- **No project**: Ask name, suggest `/create-project` first

## Memory

Append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`: "Plan for {type} — N tasks, M phases. Awaiting confirmation."

## Internal Modules

| Module | Path |
|--------|------|
| Phase 0: Brainstorming | `internals/brainstorming.md` |
| Phase Templates | `internals/phase-templates.md` |
| Output Format | `internals/output-format.md` |
| Phase Files | `internals/phase-files.md` |
| Execution | `internals/execution.md` |
| Security | `internals/security.md` |
| Efficiency | `internals/efficiency.md` |
