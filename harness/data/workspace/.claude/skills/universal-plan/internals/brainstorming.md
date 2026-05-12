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
   - **This overrides ALL skip conditions below** — even if tech-stack, action verbs, and scope are fully specified. When a user says `规划` or `设计`, they are signaling intent to discuss and refine, not requesting a one-shot plan dump. A detailed input with `规划` is a well-prepared starting point for brainstorming, not a reason to skip it.

4. **User explicitly requests brainstorming**:
   - "Let's brainstorm", "help me think through", "我们先讨论一下", "帮我分析一下需求"

**Skip Phase 0 ONLY when NONE of the above 4 conditions match AND one of:**

- Input has specific tech-stack references + concrete action verbs + clear scope (e.g., "Add JWT auth with refresh tokens to NestJS /auth endpoints")
- User explicitly says "skip brainstorming", "直接开始", "不用讨论了"
- Input is a follow-up to an existing plan (already has context)

**IMPORTANT — Chinese input fallback:** If you are unsure whether the input is concrete enough, err on the side of entering Phase 0. It is better to ask one extra question than to generate a plan based on incorrect assumptions.

## 2. Input Analysis & Domain Inference

After entering Phase 0, analyze the user's vague input to **infer the domain** and generate structured options for AskUserQuestion.

### Domain Inference Table

Match keywords from user input to a domain category. Use the matched domain to populate Q1 and Q2 option pools.

| Keywords in input | Domain | Q1 Problem Options | Q2 Capability Pool |
|---|---|---|---|
| 登录/注册/auth/权限/SSO/认证 | Auth | 统一认证管理, 权限体系搭建, OAuth2/OIDC集成, 安全合规, Other | RBAC, SSO, MFA, Session管理, OAuth2, JWT, 安全审计 |
| 商品/订单/支付/店铺/购物车/电商 | E-commerce | 在线交易闭环, 商品管理优化, 支付集成, 供应链管理, Other | 商品CRUD, 购物车, 订单流程, 支付, 库存, 物流, 促销 |
| 报表/数据/统计/分析/dashboard/可视化 | Data | 数据可视化, 报表自动化, 实时监控, 数据治理, Other | Charts, Real-time, Date picker, Export, Filters, Dashboard |
| 通知/推送/消息/email/sms/告警 | Notification | 消息触达不及时, 通知渠道单一, 模板管理困难, Other | Email, In-app, Push, SMS, Templates, 偏好设置 |
| 用户/角色/权限/邀请/个人中心 | User Mgmt | 用户体系混乱, 角色权限管理, 邀请流程缺失, Other | Profile, Roles, Permissions, Invitation, 组织架构 |
| 接口/API/集成/webhook/对接 | Integration | API对接困难, 数据同步, Webhook处理, 系统集成, Other | Rate limiting, Caching, Retry, Webhooks, 数据映射 |
| 工作流/审批/流程/自动化/bpm | Workflow | 流程自动化, 审批管理, 任务编排, 规则引擎, Other | 流程设计器, 审批链, 条件分支, 定时触发, 通知节点 |
| 搜索/推荐/筛选/索引/search | Search | 搜索体验差, 推荐不精准, 数据检索效率, Other | 全文搜索, 模糊匹配, 推荐算法, 筛选器, 聚合统计 |
| (other/unclear/general) | General | 效率提升, 流程自动化, 用户体验改善, 数据管理优化, Other | (infer from context clues) |

### Inference Rules

1. **Match by keyword density**: If input has 2+ keywords from one domain, use that domain
2. **Multi-domain**: If input spans 2 domains (e.g., "用户权限+通知"), merge capability pools from both
3. **No match**: Use "General" domain — Q1 = generic problem options, Q2 = context-based
4. **Q1 options**: 4-5 inferred problems + always include "Other (自定义)"
5. **Q2 options**: 4-8 capabilities from pool + always include "Other (自定义)"
6. **First option = most essential**: Sort by relevance to the inferred problem

### Scope Inference

| Input Complexity | Default Scope |
|---|---|
| Single sentence, <10 words | MVP |
| 2-3 sentences with some specifics | Standard |
| Detailed description with constraints | Full-featured |

### Success Criteria Inference (Q6)

Dynamically generated from Q1-Q4 answers:

| If Q1 + Q2 suggest | Q6 Success Criteria Options |
|---|---|
| Auth system | 用户可正常登录并获取权限, SSO集成可用, 审计日志完整 |
| E-commerce | 用户可完成下单支付, 库存同步准确, 退换货流程通畅 |
| Dashboard | 图表正确渲染, 数据实时刷新, 导出功能可用 |
| Notification | 通知及时送达, 用户可配置偏好, 多渠道正常发送 |
| User Mgmt | 用户CRUD正常, 角色权限控制正确, 邀请流程可用 |
| General/unclear | 功能按预期工作, 用户反馈良好, 性能达标 |

## 3. AskUserQuestion Call Specifications

**CRITICAL: Present ALL questions via AskUserQuestion tool calls with structured options. NEVER ask open-ended text questions.**

### Round 1: Core Dimensions (Q1-Q4)

Present up to 4 questions in a single AskUserQuestion call:

```
AskUserQuestion({
  questions: [
    {
      question: "核心问题或机会是什么？",
      header: "核心问题",
      options: [
        { label: "<inferred problem 1>", description: "<1-line explanation>" },
        { label: "<inferred problem 2>", description: "<1-line explanation>" },
        { label: "<inferred problem 3>", description: "<1-line explanation>" },
        { label: "Other (自定义)", description: "输入你自己的描述" }
      ],
      multiSelect: false
    },
    {
      question: "需要包含哪些核心能力？(可多选)",
      header: "核心能力",
      options: [
        { label: "<capability 1>", description: "<what it means>" },
        { label: "<capability 2>", description: "<what it means>" },
        { label: "<capability 3>", description: "<what it means>" },
        { label: "<capability 4>", description: "<what it means>" },
        { label: "Other (自定义)", description: "输入自定义能力" }
      ],
      multiSelect: true
    },
    {
      question: "实现深度？",
      header: "范围",
      options: [
        { label: "MVP", description: "核心功能 + 基础测试，快速可用" },
        { label: "Standard", description: "完整功能 + 全面的错误处理和测试" },
        { label: "Full-featured", description: "所有功能 + 性能优化 + 国际化 + 无障碍" }
      ],
      multiSelect: false
    },
    {
      question: "目标用户？(可多选)",
      header: "目标用户",
      options: [
        { label: "End users (终端用户)", description: "直接使用产品的人" },
        { label: "Admins (管理员)", description: "后台管理人员" },
        { label: "API consumers", description: "第三方开发者/集成方" },
        { label: "Internal team", description: "内部团队成员" }
      ],
      multiSelect: true
    }
  ]
})
```

**Conditional rules:**
- Q4 (Target Users): Skip if user type is obvious from context (e.g., "给管理员用的后台")
- Q2 option count: 4-8 based on domain, first option = most essential
- If input is very vague (<5 words), add an extra Q1 option like "我还没想清楚，帮我分析"

### Round 2: Refinement (Q5-Q7)

Based on Round 1 answers, present remaining dimensions:

```
AskUserQuestion({
  questions: [
    {
      question: "有哪些关键约束？(可多选)",
      header: "约束条件",
      options: [
        { label: "Technology (技术栈)", description: "必须使用特定技术或框架" },
        { label: "Timeline (时间)", description: "有明确的截止日期" },
        { label: "Team (团队)", description: "团队规模或技能限制" },
        { label: "Budget (预算)", description: "有成本限制" },
        { label: "Compliance (合规)", description: "法规或安全合规要求" }
      ],
      multiSelect: true
    },
    {
      question: "成功标准是什么？",
      header: "成功标准",
      options: [
        { label: "<inferred criterion 1>", description: "<measurable outcome>" },
        { label: "<inferred criterion 2>", description: "<measurable outcome>" },
        { label: "<inferred criterion 3>", description: "<measurable outcome>" },
        { label: "Other (自定义)", description: "输入自定义标准" }
      ],
      multiSelect: false
    },
    {
      question: "明确不做哪些？(可多选)",
      header: "排除项",
      options: [
        { label: "<excluded item 1>", description: "<reason>" },
        { label: "<excluded item 2>", description: "<reason>" },
        { label: "None — 全部都要", description: "不排除任何内容" }
      ],
      multiSelect: true
    }
  ]
})
```

**Conditional rules:**
- Q7 (Out-of-Scope): Skip if scope is clearly defined from Round 1
- Q6 options: Must be dynamically inferred from Q1+Q2 answers (see table in Section 2)
- If Round 1 answers cover everything, skip Round 2 entirely → go to final confirmation

### Round 3: Final Confirmation

After both rounds, synthesize a Requirements Memo and present:

```
AskUserQuestion({
  questions: [{
    question: "请确认以下需求备忘录是否正确？\n\n核心问题: ...\n核心能力: ...\n范围: ...\n目标用户: ...\n约束条件: ...\n成功标准: ...\n排除项: ...",
    header: "备忘录确认",
    options: [
      { label: "确认，开始规划", description: "需求已明确，进入 Step 1 分类阶段" },
      { label: "修改部分内容", description: "指定要修改的字段，回到对应问题" },
      { label: "重新开始", description: "清空备忘录，从头开始" }
    ],
    multiSelect: false
  }]
})
```

**On "修改部分内容"**: Ask which field to modify via AskUserQuestion with field names as options. After user provides new answer, re-synthesize and re-ask final confirmation.

## 4. Requirements Memo Format

### Template

```markdown
# Requirements Memo

## 核心问题 (Core Problem)
{From Q1 selection, or "Other" text}

## 核心能力 (Key Capabilities)
- {From Q2 selections}
- ...

## 范围 (Scope)
{Q3 selection: MVP / Standard / Full-featured}

## 目标用户 (Target Users)
- {From Q4 selections}
- ...

## 约束条件 (Constraints)
- {From Q5 selections}
- ...

## 成功标准 (Success Criteria)
{From Q6 selection}

## 排除项 (Out of Scope)
- {From Q7 selections}
- ...

## 补充 (Additional Notes)
{Any "Other" text or context from user input}
```

## 5. Turn Flow Example

```
Turn 1 (User): "我想规划一个统一认证管理平台"

Turn 2 (Agent — detects "规划" + "认证" → Phase 0, Auth domain):
  Text: "进入 Phase 0 需求梳理。检测到认证/权限相关需求，让我确认几个关键维度："

  AskUserQuestion({
    questions: [
      {
        question: "核心问题是什么？",
        header: "核心问题",
        options: [
          { label: "统一认证管理", description: "多系统登录分散，需要统一入口" },
          { label: "权限体系搭建", description: "角色权限模型缺失或不完善" },
          { label: "OAuth2/OIDC集成", description: "需要对接第三方认证" },
          { label: "安全合规要求", description: "满足等保/GDPR等合规审计需求" },
          { label: "Other (自定义)", description: "输入你自己的描述" }
        ],
        multiSelect: false
      },
      {
        question: "这套平台必须具备的核心能力是什么？(可多选)",
        header: "核心能力",
        options: [
          { label: "统一权限管理(RBAC)", description: "集中管理用户、角色、权限，支持RBAC模型" },
          { label: "安全审计日志", description: "完整的登录日志、操作审计、安全报告" },
          { label: "单点登录(SSO)", description: "用户登录一次即可访问所有系统" },
          { label: "安全策略/MFA", description: "密码策略、MFA、异常检测、账号锁定" },
          { label: "组织架构管理", description: "部门、团队、岗位的层级管理" },
          { label: "Other (自定义)", description: "输入自定义能力" }
        ],
        multiSelect: true
      },
      {
        question: "实现深度？",
        header: "范围",
        options: [
          { label: "MVP", description: "核心功能 + 基础测试，快速可用" },
          { label: "Standard", description: "完整功能 + 全面的错误处理和测试" },
          { label: "Full-featured", description: "所有功能 + 性能优化 + 国际化 + 无障碍" }
        ],
        multiSelect: false
      },
      {
        question: "目标用户？(可多选)",
        header: "目标用户",
        options: [
          { label: "End users (终端用户)", description: "直接使用产品的人" },
          { label: "Admins (管理员)", description: "后台管理人员" },
          { label: "API consumers", description: "第三方开发者/集成方" },
          { label: "Internal team", description: "内部团队成员" }
        ],
        multiSelect: true
      }
    ]
  })

Turn 3 (User selects):
  Q1 = "统一认证管理"
  Q2 = ["统一权限管理(RBAC)", "安全审计日志"]
  Q3 = "Standard"
  Q4 = ["End users", "Admins"]

Turn 4 (Agent — infers Q5-Q7 from answers):
  Text: "已记录核心需求。再确认几个维度："

  AskUserQuestion({
    questions: [
      {
        question: "有哪些关键约束？(可多选)",
        header: "约束条件",
        options: [
          { label: "Technology", description: "必须使用特定技术或框架" },
          { label: "Timeline", description: "有明确的截止日期" },
          { label: "Compliance", description: "法规或安全合规要求" }
        ],
        multiSelect: true
      },
      {
        question: "成功标准？",
        header: "成功标准",
        options: [
          { label: "用户可正常登录并获取权限", description: "RBAC权限控制正确运行" },
          { label: "审计日志完整可查", description: "登录和操作日志可追溯" },
          { label: "多系统统一登录", description: "一个账号访问所有系统" }
        ],
        multiSelect: false
      },
      {
        question: "明确不做哪些？(可多选)",
        header: "排除项",
        options: [
          { label: "SSO (本期不做)", description: "单点登录后续迭代" },
          { label: "MFA", description: "多因素认证本期不实现" },
          { label: "None — 全部都要", description: "不排除任何内容" }
        ],
        multiSelect: true
      }
    ]
  })

Turn 5 (User selects):
  Q5 = ["Compliance"]
  Q6 = "用户可正常登录并获取权限"
  Q7 = ["SSO"]

Turn 6 (Agent — synthesizes memo, final confirmation):
  Text: shows full Requirements Memo

  AskUserQuestion({
    questions: [{
      question: "请确认以上需求备忘录？",
      header: "备忘录确认",
      options: [
        { label: "确认，开始规划", description: "需求已明确，进入分类阶段" },
        { label: "修改部分内容", description: "指定要修改的字段" },
        { label: "重新开始", description: "清空备忘录，从头开始" }
      ],
      multiSelect: false
    }]
  })

Turn 7 (User selects "确认，开始规划") → enter Step 1
```

## 6. Transition Protocol

**Exit Phase 0 → Enter Step 1:**

1. The Requirements Memo becomes the primary input to Step 1 (Requirement Classification)
2. Classification reads from `核心问题` and `核心能力` fields
3. Context Discovery gets richer signals from `目标用户` and `约束条件`
4. Atomic Decomposition uses `范围边界` to determine task boundaries
5. Steps 2-7 operate identically — the memo enriches without changing the engine

**Input Priority:**
- If Requirements Memo exists → use memo as primary, raw input as supplementary
- If no memo → use raw input directly (backwards compatible)

## 7. Edge Cases

| Situation | Action |
|-----------|--------|
| User selects "Other" in Q1 | Accept free text as core problem, continue inferring domain from that text for Q2 |
| User selects "Other" in all questions | Parse each free-text answer, synthesize into memo |
| User dismisses/cancels AskUserQuestion | Use inferred defaults (first option in each question), generate memo, request confirmation |
| Input too vague to infer domain | Use "General" domain: Q1 = [效率提升, 流程自动化, 用户体验改善, Other] |
| User provides rich detail alongside selections | Merge selected options AND free text into memo |
| Round 1 answers cover all dimensions | Skip Round 2, go directly to final confirmation |
| Very simple item (<3 capability options) | Skip Q2, go straight to Q3 (scope) |
| Bilingual input | Keep memo in the same language as user's primary input |

### Skip Conditions for Individual Questions

| Question | Skip When |
|----------|-----------|
| Q4 (Target Users) | User type obvious from context (e.g., "给管理员用的后台") |
| Q7 (Out-of-Scope) | Scope clearly bounded by Q3 (MVP = minimal scope) |
| Round 2 entirely | Round 1 answers comprehensively cover all dimensions |
