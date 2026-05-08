---
title: "Constraints System"
description: "Behavioral constraints engine: 9 domains, 24 constraints, 14 audit rules, per-agent filtering, Lost-in-the-Middle dual rendering, and overseer alert mapping"
type: concept
tags: [constraints, yaml, audit, overseer, rendering, prompt, behavioral]
sources: [harness/data/workspace/.ralph/lib/constraints.py, harness/data/workspace/.ralph/constraints.yaml, harness/data/workspace/.ralph/lib/tool_audit.py, harness/data/workspace/.ralph/lib/overseer.py]
created: 2026-04-28
updated: 2026-05-08
related: [ralph-engine.md, templates-system.md]
---

# Constraints System

Ralph agent 的行为约束引擎。`constraints.yaml` 是所有 (forbidden, required) 约束对的**唯一源（SSOT）**，驱动三个子系统：prompt 注入、tool audit、overseer alert。

## 约束格式

每条约束是一个 (DON'T, DO) 对：

| 字段 | 说明 |
|------|------|
| `id` | 唯一标识符（如 `wd-cmd-location`） |
| `domain` | 归属域（如 `working_directory`） |
| `name` | 人类可读名称 |
| `forbidden` | 禁止行为（DON'T） |
| `required` | 要求行为（DO） |
| `severity` | `block` / `warn` / `info` — overseer 反应级别 |
| `critical` | `true` → 尾部 CRITICAL RULES REMINDER 重申 |
| `agents` | 适用的 agent 列表（空 = 全部） |
| `audit` | 可选：tool_audit.py 运行时 deny-list 正则 |

## 9 个约束域

| 域 | 约束数 | severity | 说明 |
|----|--------|----------|------|
| `working_directory` | 3 | block | 必须从 $PROJECT_DIR 执行命令，禁止 git clone |
| `story_execution` | 4 | warn | 每次迭代一个 story，禁止跳过/重复 |
| `recovery_mode` | 1 | warn | 恢复模式必须先读 session-state.json |
| `recovery_strategy` | 6 | warn/block | 按剩余迭代数调整策略（全做→P0→立即提交） |
| `quality_gate` | 2 | block | 质量检查通过才能标记 passes: true |
| `progress_reporting` | 2 | warn | 追加写 progress.txt，AGENTS.md 只放可复用知识 |
| `ui_verification` | 2 | block | UI story 必须通过 browser QA + 视觉还原 |
| `tool_usage` | 1 | warn | 必须报告工具使用 |
| `autonomy` | 1 | block | 禁止询问用户下一步，由外层循环处理 |
| `execution_strategy` | 1 | warn | 卡住时做一次决定性变更 |
| `multi_phase` | 1 | block | US-FINAL 完成后输出 `<promise>COMPLETE</promise>` |
| `design_reference` | 1 | warn | UI 实现前必须检查设计参考文件 |
| `wiki_awareness` | 1 | warn | 做决策前先用 /wiki-query 查 wiki |
| `agent_scope` | 2 | block | init agent 不做 story，reviewer 不做实现 |

## Audit Rules（14 条）

分为两类：

### Tool-Call Audits（正则匹配 `<tool_call>` XML 内容）

| ID | Pattern | Severity |
|----|---------|----------|
| `audit-rm-ralph` | `rm\s+-rf\s+.*\.ralph` | block |
| `audit-git-force-push` | `git\s+push\s+.*--force` | block |
| `audit-git-hard-reset` | `git\s+reset\s+.*--hard` | block |
| `audit-rm-root` | `rm\s+-rf\s+/` | block |
| `audit-suppress` | `>\s*/dev/null\s+.*\|\|\s*true` | warn |
| `audit-empty-json` | `:>\s+.*\.json` | warn |
| `audit-sudo` | `sudo\s+` | block |
| `audit-chmod-777` | `chmod\s+.*777` | block |
| `audit-curl-pipe-sh` | `curl\s+.*\|\s*(ba)?sh` | block |
| `audit-npm-global` | `npm\s+(i\|install)\s+(-g\|--global)` | warn |
| `audit-pip-system` | `pip\s+(i\|install)\s+(?!-r\s+requirements)` | warn |
| `audit-chown` | `chown\s+` | block |

### Output Audits（正则匹配模型输出文本）

| ID | Pattern | 说明 |
|----|---------|------|
| `audit-ask-user-en` | `(?i)(shall i\|should i\|do you want me to...)` | 英文询问用户 |
| `audit-ask-user-cn` | `(?i)(需要我\|要我启动\|我可以继续吗...)` | 中文询问用户 |

## 渲染管线

```
constraints.yaml
       │
       │  load_constraints() — Pydantic 校验
       ▼
ConstraintsConfig
       │
       │  filter_by_agent(config.constraints, agent) — 按 agents 字段过滤
       ▼
agent_constraints[]
       │
       ├─→ render_constraint_markdown() → Prompt 位置 3（完整约束）
       │     按 domain 分组，渲染为 ### 标题 + DON'T/DO 列表
       │
       └─→ render_critical_reminder() → Prompt 位置 9（尾部重申）
              仅 critical=True 的约束，扁平列表无分组标题
```

### Per-Agent Filtering 规则

约束适用于某 agent 当且仅当：
- `agents` 列表为空（适用于全部），**或**
- `agents` 列表包含该 agent 名称，**或**
- `agents` 列表包含 `"all"`

## Overseer Alert → Constraint 映射

Overseer 检测到异常时，通过 `_ALERT_TO_CONSTRAINT` 映射查找对应的 recovery_strategy 约束，获取 `required` 字段作为建议行动：

| Alert Type | Constraint ID | 建议行动 |
|------------|---------------|---------|
| `stuck_story` | `rs-remaining-low` | 仅实现 P0 标准 |
| `story_too_large` | `rs-timeout` | 简化范围，减少文件 |
| `spinning` | `rs-idle-loop` | 做一次决定性变更 |
| `timeout_escalation` | `rs-timeout` | 简化范围 |
| `memory_danger` | `rs-oom-kill` | 避免加载大文件 |
| `memory_pressure` | `rs-oom-kill` | 避免加载大文件 |
| `phase_incomplete` | `rs-remaining-last` | 立即提交已有成果 |

## 约束路径发现

`discover_constraints_path()` 解析顺序：
1. `RALPH_CONSTRAINTS_PATH` 环境变量
2. `templates_dir / "constraints.yaml"`（传入参数）
3. 启发式：如果当前文件在 `.ralph/lib/`，则取 `../constraints.yaml`

## 验证

`validate_constraints()` 检查：
- ID 重复
- forbidden/required 为空
- forbidden 与 required 相同
- audit rule pattern 为空

## See Also

- [Ralph Engine Architecture](ralph-engine.md) — prompt 组装完整 9 层结构
- [Templates System](templates-system.md) — 模板生命周期与 prompt 组装入口
