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

**Chinese rule:** 规划/设计/方案/想想/讨论/你觉得/帮我想 → MUST Phase 0, even with action verbs. Exception: "直接开始" / "skip brainstorming".

**Skip only:** specific tech-stack + concrete action verbs + clear scope boundaries.

→ **Full heuristics:** `internals/brainstorming.md`

### Process (结构化交互)

**MANDATORY: Every confirmation/disambiguation step MUST use the `AskUserQuestion` tool call — NEVER output confirmation options as plain text.**

Each question → user answers → synthesize → show progress → **`AskUserQuestion` tool call** (确认/修改/跳过/够了) → next.

1. Initialize empty Requirements Memo, ask Q1 (as conversational text — no tool call for the question itself)
2. After answer: synthesize, update memo, show progress text, then **call `AskUserQuestion` tool** with structured options
3. User selects from the interactive widget: 确认 / 修改 / 跳过 / 够了
4. Repeat Q2–Q7. After Q7 or "够了" → show complete memo
5. Final: **`AskUserQuestion` tool call** (确认 / 修改 / 重新开始) → confirm → Step 1

**Anti-pattern — DO NOT do this:**
```
Q1: 核心问题是什么？
→ 确认 / 修改 / 跳过 / 够了
```
This outputs options as plain text. The AI agent cannot respond to plain text choices.

**Correct pattern — MUST do this:**
```
## 当前进度
核心问题: Timely user notification after report completion ✅
目标用户: (pending)
...

AskUserQuestion({
  questions: [{
    question: "核心问题已记录。如何继续？",
    header: "Q1 确认",
    options: [
      { label: "确认，继续", description: "记录当前回答，进入下一题" },
      { label: "修改当前回答", description: "重新编辑这道题的回答" },
      { label: "跳过此题", description: "留空此字段，进入下一题" },
      { label: "够了，出结果", description: "结束问答，用已有内容生成需求备忘录" }
    ],
    multiSelect: false
  }]
})
```

**AskUserQuestion rules:**
- **CRITICAL**: Use the actual `AskUserQuestion` tool call, NOT text rendering of options
- Q1 itself is conversational text (no tool call) — the tool call comes AFTER the user answers
- After synthesizing user's answer → show progress text, then call `AskUserQuestion` with 3-4 options
- Option labels must be short (1-5 words), descriptions explain what each does
- "修改" option: when selected, re-ask the same question allowing free-text edit
- Final memo confirmation: `AskUserQuestion` with 确认/修改/重新开始

→ **Full AskUserQuestion patterns, option definitions, edge cases:** `internals/brainstorming.md` Section 3

| # | Question | Memo Field |
|---|----------|------------|
| 1 | Core problem or opportunity? | 核心问题 |
| 2 | Who would use or benefit? | 目标用户 |
| 3 | 2-3 must-have capabilities? | 核心能力 |
| 4 | In scope vs. out of scope? | 范围边界 |
| 5 | How would you know this is done? | 成功标准 |
| 6 | Realistic constraints? | 约束条件 |
| 7 | Anything else? | 补充 |

→ **Full prompts, examples, edge cases:** `internals/brainstorming.md`

## Steps 0–7

| Step | What | Reference |
|------|------|-----------|
| **0: Project Detection** | FIRST: Check if running inside an existing project directory. If cwd has `.git/` and is under `projects/`, use that project name as `$PROJECT_NAME`. If no existing project, derive name from requirement (kebab-case) or ask user. | — |
| **1: Classification** | Phase 0 gate. Memo → classify, else raw input. Types: Feature/Bug/Refactor/Perf/Docs/Infra. "fix+refactor" → Bug. Default Feature. | — |
| **2: Context Discovery** | Detect tech stack via package.json, tsconfig, existing source patterns | — |
| **3: Decomposition** | Break into `US-NNN` tasks. 1 endpoint/entity/screen = 1 task. **"and" in description → split.** Scaffold → separate tasks: project setup, toolchain, DB, migration, lint. | `output-format.md` |
| **4: Dependency** | Directed graph. Rules: DB schema → hard dep for API; API contracts → hard for frontend; UI parallel if no shared state; E2E depends on all integration points. | — |
| **5: Routing** | ≤5 tasks → 2 phases; 6-10 → 3; 11-15 → 4-5; >15 → split feature. Templates: feature/bug/refactor/perf/docs/infra. | `phase-templates.md` |
| **6: Deep Analysis** | Conditional. Parallel Implementer+Critic+PM when risk=high, >10 tasks, multi-stack, mixed type. Council → Unified Review Report. | `execution.md` |
| **7: Generate** | Conversation text only. **Phase rules: (1) Foundation first. (2) API before UI. (3) Test embedded in every story — NOT a separate phase. (4) Parallel max. (5) Integration immediately after core, no gap. (6) Polish last.** | `output-format.md` |

## HARD STOP: Wait for Confirmation

1. Output plan as conversation text only
2. Ask: "Confirm this plan, or would you like to modify it?"
3. If changes → revise, then ask again. **Loop until explicit confirmation.**
4. On confirm: write manifest.json + `phase-N-plan.md` to `projects/.ralph/phases/`
5. Tell user: `/implement` or `harness run --manifest`

→ **File formats:** `internals/phase-files.md`

## Violations

- Writing source code (`.prisma`, Vue, React, API controllers) during planning
- Writing plans to `templates/` — output to `projects/.ralph/phases/` AFTER confirmation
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
