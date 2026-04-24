# Brainstorming Mode (Phase 0)

Reference document for the optional pre-planning brainstorming phase.
Referenced by SKILL.md Phase 0 when user input is vague or exploratory.

## 1. Entry Conditions

### Auto-detection: Vague Input Heuristics

**Enter Phase 0 when ANY of these conditions are true:**

1. **Keywords detected** (user explicitly wants to explore):
   - English: `brainstorm`, `/brainstorm`, `thinking about`, `what if`, `idea for`, `considering`, `maybe`
   - Chinese: `脑暴`, `头脑风暴`, `想一个`, `有个想法`, `探讨`, `如果我想`, `考虑一下`,
     `规划`, `给我规划`, `帮我规划`, `帮我想想`, `讨论一下`, `设计方案`, `你觉得`,
     `帮我分析一下需求`, `我想讨论`

2. **Vague structure** (fewer than 3 sentences AND no concrete specifics):
   - No action verb (`add`, `implement`, `fix`, `refactor`, `create`, `build`, `update`, `migrate`)
   - No tech-stack reference (`NestJS`, `React`, `Prisma`, `PostgreSQL`, etc.)
   - Contains uncertainty markers (`maybe`, `perhaps`, `possibly`, `maybe`, `也许`, `可能`)

3. **Chinese planning requests (MUST enter Phase 0):**
   - Any input in Chinese containing `规划`, `设计`, `方案`, `想想`, `讨论`, `你觉得`, `帮我想`
   - This overrides the "action verb" check — even "帮我规划一个店铺" → Phase 0

4. **User explicitly requests brainstorming**:
   - "Let's brainstorm", "help me think through", "我们先讨论一下", "帮我分析一下需求"

**Skip Phase 0 (backwards compatible) ONLY when:**

- Input has specific tech-stack references + concrete action verbs + clear scope (e.g., "Add JWT auth with refresh tokens to NestJS /auth endpoints")
- User explicitly says "skip brainstorming", "直接开始", "不用讨论了"
- Input is a follow-up to an existing plan (already has context)

**IMPORTANT — Chinese input fallback:** If you are unsure whether the input is concrete enough, err on the side of entering Phase 0. It is better to ask one extra question than to generate a plan based on incorrect assumptions.

### Commands While in Phase 0

| User Says | Behavior |
|-----------|----------|
| `brainstorm`, `/brainstorm`, `我想讨论` | **Force enter Phase 0** from any state (even if input seems concrete) |
| **确认**, `confirm`, `yes`, `好` | Confirm current field, proceed to next question |
| **修改**, `modify`, `改一下`, `重说` | Re-open current field for revision, then re-display and re-ask |
| **跳过**, `skip`, `过`, `下一个` | Skip current field (leave blank), proceed to next question |
| **够了**, `done`, `finalize`, `好了` | Exit Phase 0 early, show partial memo for final confirmation |
| `我不确定`, `I don't know` | Accept brief answer, enter "TBD" in field, then show 确认/修改/跳过 |
| `回到上个问题`, `go back` | Go back to previous question, re-ask with option to update |

## 2. Q&A Sequence (7 Questions)

Questions follow a **divergent → convergent** arc:

```
Q1 (Core Problem) ──→ Q2 (Users) ──→ Q3 (Capabilities)
        ↓                                       ↓
  Explore the "why"                     Converge on "what"
        ↓                                       ↓
Q7 ←── Q6 ←── Q5 ←── Q4 ←── (pivot: scope)
Open   Constrain  Measure  Boundaries
```

### Q1: 核心问题 / Core Problem

**Purpose**: Understand the fundamental need, not the solution.

**Prompt (English)**:
> "Tell me about the core problem or opportunity you see. What's driving this idea — what would it help users or the team achieve?"

**Prompt (Chinese)**:
> "说说核心问题或机会是什么？是什么驱动这个想法——它帮用户或团队解决什么？"

**Memo field**: `核心问题 (Core Problem)`

**Synthesis**: Extract ONE paragraph that captures the need. If user gives a solution, ask "what problem does that solution address?" and capture the answer instead.

### Q2: 目标用户 / Target Users

**Purpose**: Identify stakeholders and beneficiaries.

**Prompt (English)**:
> "Who would use or benefit from this? Are there different types of users with different needs?"

**Prompt (Chinese)**:
> "谁会使用或受益？有没有不同类型的用户，他们的需求有什么不同？"

**Memo field**: `目标用户 / 受众 (Target Users / Audience)`

**Synthesis**: List specific user roles (end users, admins, API consumers, etc.). Note stakeholder priorities if given.

### Q3: 核心能力 / Key Capabilities

**Purpose**: Extract 2-3 essential capabilities that define the solution.

**Prompt (English)**:
> "If you had to pick the 2-3 most important things this should do — the non-negotiable capabilities — what would they be?"

**Prompt (Chinese)**:
> "如果只选 2-3 个最重要的功能——必须有的核心能力——是什么？"

**Memo field**: `核心能力 (Key Capabilities)`

**Synthesis**: Bullet list, max 3 items. If user lists more, note them in Additional Notes.

### Q4: 范围边界 / Scope Boundaries

**Purpose**: Establish what's in and explicitly out of scope.

**Prompt (English)**:
> "Let's draw some boundaries. What's clearly in scope for this effort, and what's explicitly out of scope — things you know you DON'T want to include?"

**Prompt (Chinese)**:
> "我们来划一下边界。什么是范围内的，什么是明确不做的？"

**Memo field**: `范围边界 (Scope)`

**Synthesis**: Two bullet lists: In Scope / Out of Scope.

### Q5: 成功标准 / Success Criteria

**Purpose**: Define "done" before starting.

**Prompt (English)**:
> "How would you know this is successful? What would you check or verify to say 'yes, this is done'?"

**Prompt (Chinese)**:
> "怎么才算做成了？你会检查什么来确认'这个搞定了'？"

**Memo field**: `成功标准 (Success Criteria)`

**Synthesis**: 1-3 concrete, verifiable criteria. Prefer behavioral over technical (e.g., "User can see their report status" over "Add status field to model").

### Q6: 约束条件 / Constraints

**Purpose**: Surface real-world limits.

**Prompt (English)**:
> "Any realistic constraints we should keep in mind — technology preferences, timeline expectations, team availability, budget, or compliance requirements?"

**Prompt (Chinese)**:
> "有什么现实约束需要考虑吗——技术偏好、时间线、团队情况、预算、合规要求？"

**Memo field**: `约束条件 (Constraints)`

**Synthesis**: Grouped by category (Tech / Timeline / Team / Budget / Compliance). Note which are hard vs. soft.

### Q7: 补充 / Additional Notes

**Purpose**: Open floor for anything missed.

**Prompt (English)**:
> "Is there anything else we haven't covered that feels important? Any concerns, ideas, or context you'd like to add?"

**Prompt (Chinese)**:
> "还有什么我们没聊到但你觉得重要的吗？任何顾虑、想法或背景信息？"

**Memo field**: `补充 (Additional Notes)`

## 3. Requirements Memo Format

### Template

```markdown
# Requirements Memo

## 核心问题 (Core Problem)
{One paragraph synthesizing the core need from Q1}

## 目标用户 / 受众 (Target Users / Audience)
{User roles identified from Q2}

## 核心能力 (Key Capabilities)
- {Capability 1}
- {Capability 2}
- {Capability 3}

## 范围边界 (Scope)
- **In Scope**: {bullet list}
- **Out of Scope**: {bullet list}

## 成功标准 (Success Criteria)
1. {Criterion 1}
2. {Criterion 2}

## 约束条件 (Constraints)
- **Tech**: {constraint}
- **Timeline**: {constraint}
- **Other**: {constraint}

## 补充 (Additional Notes)
{Anything else captured}
```

### Per-turn Output Format

After each answer, show the **current progress + next question + action prompt**:

```
## 当前进度 (Progress)
核心问题: {confirmed value} ✅
目标用户: (pending)
核心能力: (pending)
范围边界: (pending)
成功标准: (pending)
约束条件: (pending)
补充: (pending)

## 当前问题
Q3: What are the 2-3 must-have capabilities?

→ 确认 / 修改 / 跳过 / 够了
```

Only show ✅ for confirmed fields. Show the full progress list every turn so the user always sees where they are.

### Synthesis Rules

| Situation | Action |
|-----------|--------|
| User gives short answer | Accept as-is, show in progress, prompt 确认/修改/跳过 |
| User gives very long answer | Extract key sentence, show synthesis, prompt 确认/修改/跳过 |
| User answers covers upcoming questions | Fill those memo fields, skip to next unanswered, prompt 确认/修改/跳过 |
| User contradicts earlier answer | Note both views, ask for clarification, then prompt 确认/修改/跳过 for current field |
| User asks question back | Answer briefly if possible, redirect, then prompt 确认/修改/跳过 |

## 4. Turn Flow

### Full Flow Example

```
Turn 1 (User): "I'm thinking about adding notification system"

Turn 2 (Agent → Q1):
  "Let's explore that. Q1: What's the core problem you see?"
  (shows empty progress + Q1 + action prompt)

Turn 3 (User): "Users miss important updates when reports finish"

Turn 4 (Agent — shows progress + 确认/修改/跳过):
  ## 当前进度
  核心问题: Users miss timely report completion notifications ✅
  目标用户: (pending)
  ...
  → 确认 / 修改 / 跳过 / 够了

Turn 5 (User): "确认"

Turn 6 (Agent → Q2):
  ## 当前进度
  核心问题: Users miss timely report completion notifications ✅
  目标用户: (pending)
  ...
  ## 当前问题
  Q2: Who specifically would benefit?
  → 确认 / 修改 / 跳过 / 够了

Turn 7 (User): "Mainly end users, sometimes admins"

Turn 8 (Agent — shows progress + 确认/修改/跳过):
  ## 当前进度
  核心问题: Users miss timely report completion notifications ✅
  目标用户: End users + admins ✅
  ...
  → 确认 / 修改 / 跳过 / 够了

Turn 9 (User): "确认"
  ...continues through Q7 with same 确认/修改/跳过 pattern...
```

### Early Exit Flow

```
Turn N (User): "够了"
Agent:
  1. Show complete Requirements Memo (all fields, confirmed or blank)
  2. Ask: "请确认以下需求备忘录：确认 / 修改 / 重新开始？"
  3. If 确认 → "Proceeding to Step 1" → enter Step 1
  4. If 修改 → "Which field would you like to update?" → update → re-display → re-ask
  5. If 重新开始 → reset memo, restart Phase 0 from Q1
```

### Adaptive Skip Flow

If user's answer naturally covers multiple questions (e.g., answering Q1 also describes users, capabilities, and scope), fill all covered fields and skip to the first unanswered question.

## 5. Transition Protocol

**Exit Phase 0 → Enter Step 1:**

1. The Requirements Memo becomes the primary input to Step 1 (Requirement Classification)
2. Classification reads from `核心问题` and `核心能力` fields
3. Context Discovery gets richer signals from `目标用户` and `约束条件`
4. Atomic Decomposition uses `范围边界` to determine task boundaries
5. Steps 2-7 operate identically — the memo enriches without changing the engine

**Input Priority:**
- If Requirements Memo exists → use memo as primary, raw input as supplementary
- If no memo → use raw input directly (backwards compatible)

## 6. Edge Cases

### Empty Answers ("I don't know")
Accept the uncertainty. Note in memo: "TBD — needs further investigation". Move to next question. The plan will flag this as a risk.

### Complete Answer (covers everything in one turn)
Detect which memo fields are filled, skip covered questions, show: "I've captured: [fields]. Shall I ask about [next field] or proceed?"

### User Asks Questions Back ("What do you think?")
Brief answer (2-3 sentences) if you have context, then redirect: "Based on patterns I've seen, [brief answer]. But more importantly, what's your view on [current question]?"

### Bilingual Answers
Accept any language. Keep the memo in the same language as the answer. Don't translate.

### Non-stakeholder User
If user says "it's not for me, it's for client X", ask: "How well do you understand their needs? Should we make more assumptions or keep it high-level?"
