---
name: universal-plan
description: |
  Universal requirement decomposition — analyzes ANY requirement (feature, bug, refactor, perf, docs, infra)
  and generates a structured implementation plan with task breakdown, dependency graph, and execution routing.
  Framework-agnostic, tech-stack-aware, adaptive phase planning.
  TRIGGER when: user says "plan" (bare word), "拆解", "拆分任务", "设计方案", "给我个计划",
  "规划", "给我规划", "帮我想想", "讨论一下", "brainstorm",
  or describes a feature/bug/refactor without asking to implement immediately.
  Supports brainstorming mode (Phase 0): auto-detects vague/exploratory input and
  guides users through structured Q&A to converge requirements before planning.
  Use "brainstorm" or "我想讨论一下" to explicitly enter brainstorming mode.
  DO NOT trigger when user explicitly asks for a PRD document — that routes to /prd skill.
---

# Universal Requirement Decomposition

**PLANNING ONLY — never write code, create files, or spawn execution agents.**
Output is conversation text + manifest files. Execution via `/implement` after user approval.
**Git operations run inside `projects/$PROJECT_NAME/`, never at workspace root.**

## Decision Flow

```
User Input → Clear/Concrete ──────────────────────┐
            └─ Vague/Exploratory → Phase 0 (Brainstorming) ─→ Requirements Memo ─┤
                                                                                  ▼
            ┌──────────────────────────────────────────────────────────────────────┐
            │ Step 1: Classification (Feature/Bug/Refactor/Perf/Docs/Infra)        │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 2: Context Discovery (tech stack, patterns)                     │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 3: Atomic Decomposition (US-NNN tasks, S/M/L/XL)                │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 4: Dependency Analysis (Hard/Soft/Parallel/Mutual)               │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 5: Phase Routing (template + scope → phases)                     │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 6: Deep Analysis (conditional — parallel sub-agents for complex) │
            ├──────────────────────────────────────────────────────────────────────┤
            │ Step 7: Generate Plan (conversation text only)                        │
            └──────────────────────────────────────────────────────────────────────┘
                                            │
                                            ▼
                               HARD STOP: Wait for Confirmation
```

---

## Phase 0: Brainstorming Mode (Optional Entry Gate)

**MUST evaluate entry before touching Step 1.**

Enter IMMEDIATELY when ANY: user says brainstorm/我想讨论/帮我分析; Chinese contains 规划/设计/方案/讨论; input <3 sentences, vague, no tech stack; describes concept without concrete requirements.

**Chinese rule:** 规划/设计/方案/想想/讨论/你觉得/帮我想 → MUST enter Phase 0, even with action verbs. Exception: "直接开始" / "skip brainstorming".

**Skip only:** specific tech-stack + concrete action verbs + clear scope.

→ **Full heuristics:** `internals/brainstorming.md`

### Process (确认/修改/跳过)

Each question → user answers → show progress → 确认/修改/跳过? → next.

1. Initialize empty Requirements Memo, ask Q1
2. After answer: synthesize → update memo → show progress + action prompt
3. User: 确认 / 修改 / 跳过 / 够了
4. Repeat Q2–Q7. After Q7 or "够了" → show complete memo
5. Final: "确认 / 修改 / 重新开始？" → confirm → Step 1

**Each turn:**
```
## 当前进度
核心问题: ✅ | 目标用户: (pending) | 核心能力: (pending) | ...

## 当前问题
Q3: What are the 2-3 must-have capabilities?
→ 确认 / 修改 / 跳过 / 够了
```

| # | Question | Field |
|---|----------|-------|
| 1 | Core problem or opportunity? | Core Problem |
| 2 | Who would use or benefit? | Target Users |
| 3 | 2-3 must-have capabilities? | Key Capabilities |
| 4 | In scope vs. out of scope? | Scope Boundaries |
| 5 | How would you know this is done? | Success Criteria |
| 6 | Realistic constraints? | Constraints |
| 7 | Anything else? | Additional Notes |

→ **Full prompts, examples, edge cases:** `internals/brainstorming.md`

## Steps 1–7

| Step | What | Reference |
|------|------|-----------|
| **1: Classification** | Phase 0 gate. Memo → classify, else raw input. Types: Feature/Bug/Refactor/Perf/Docs/Infra | — |
| **2: Context Discovery** | Detect tech stack/patterns via package.json/tsconfig/conventions | — |
| **3: Atomic Decomposition** | Break into `US-NNN` tasks (type, description, I/O, verification, S/M/L/XL). 1 endpoint/entity/screen = 1 task | `output-format.md` |
| **4: Dependency Analysis** | Directed graph: Hard (A→B), Soft (A~>B), Parallel (A\|B), Mutual (A<>B) | — |
| **5: Phase Routing** | ≤5 → 2 phases, 6-10 → 3, 11-15 → 4-5, >15 → split. Templates: feature/bug/refactor/perf/docs/infra | `phase-templates.md` |
| **6: Deep Analysis** | Conditional. Spawn Implementer+Critic+PM in parallel when risk=high, >10 tasks, multi-stack, mixed type. Council produces Unified Review Report | `execution.md` |
| **7: Generate Plan** | Conversation text only. Foundation first, API before UI, test embedded. | `output-format.md` |

## HARD STOP: Wait for User Confirmation

1. Output plan as conversation text only
2. **Only after explicit confirmation:** write manifest.json + phase-N-plan.md to `projects/.ralph/phases/`
3. Tell user: `/implement` or `harness run --manifest`

→ **File formats:** `internals/phase-files.md`

## Common Violations

- Writing source code (`.prisma`, Vue, React, API controllers) during planning
- Writing plans to `templates/` — output goes to `projects/.ralph/phases/` AFTER confirmation
- Using Claude Code task list — manifest is the SSOT
- Spawning execution agents during planning

## Special Cases

- **Mixed requirements**: Decompose, order by dependency, combined manifest
- **Vague (no Phase 0)**: Offer Phase 0; if declined, list assumptions in plan
- **No project**: Ask for name, suggest `/create-project` first

## Memory Protocol

Append `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`: "Plan for {type} — N tasks, M phases. Awaiting confirmation."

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
