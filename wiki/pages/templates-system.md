---
title: "Templates System"
description: "Runtime infrastructure template (.ralph/) with init/sync lifecycle and prompt assembly engine"
type: concept
tags: [template, init, sync, ralph, prompt-assembly, discovery]
sources: [harness/data/workspace/.ralph/lib/prompt_assembly.py, harness/data/workspace/.ralph/lib/cli.py, harness/data/workspace/.ralph/ralph.sh, harness/data/workspace/.ralph/ralph-runner.sh, harness/data/workspace/.ralph/constraints.yaml]
created: 2026-04-28
updated: 2026-05-08
related: [ralph-engine.md, harness-cli.md, discovery-system.md, constraints-system.md]
---

# Templates System

Harness 的模板系统指运行时基础设施模板 (`.ralph/`)，由 `harness init` 复制到每个 workspace，通过 `harness sync` 增量更新。

## 运行时基础设施模板 (`.ralph/`)

**路径**: `harness/data/workspace/.ralph/`

Ralph agent 系统的完整运行时基础设施，被复制到每个 workspace 中。

### 核心文件

| 文件 | 用途 |
|------|------|
| `ralph.sh` | Agent 主循环 shell 脚本 |
| `ralph-state.sh` | 引导与状态管理 |
| `ralph-phases.sh` | 多阶段执行 |
| `ralph-recovery.sh` | 恢复模式触发器 |
| `ralph-overseer.sh` | 监控守护进程 |
| `ralph-runner.sh` | Runner 脚本 |
| `ralph-watchdog.sh` | Watchdog 进程 |
| `ralph-resume.sh` | 会话恢复 |
| `ralph-loop-handlers.sh` | 循环事件处理器 |
| `VERSION` | 模板版本号（用于增量同步） |
| `CLAUDE.md` | AI agent 项目规范 |
| `constraints.yaml` | 行为约束 SSOT |
| `prompt.md` | 默认 prompt 模板 |

### Agent Prompt 模板 (`prompts/`)

| 文件 | Agent |
|------|-------|
| `prompts/coding.md` | 主编码 agent |
| `prompts/init.md` | 初始化 agent |
| `prompts/reviewer.md` | 代码审查 agent |

选择逻辑：`prompts/<agent>.md` 存在则用，否则 fallback 到 `prompt.md`。

### Python 运行时库 (`lib/`)

| 模块 | 用途 |
|------|------|
| `prompt_assembly.py` | 组装完整 prompt（9 层拼接） |
| `constraints.py` | 加载/过滤/渲染 constraints.yaml |
| `cli.py` | Bash ↔ Python 桥梁，包含 `resolve_templates_dir` 和 `assemble_prompt` |
| `state.py` / `schemas.py` / `project.py` | 状态管理与数据模型 |

## 模板生命周期

```
[内置包数据] harness/data/workspace/
       │
       │  harness init
       ▼
[Workspace 磁盘] <workspace>/.ralph/  (完整复制，含 VERSION)
       │
       │  harness sync [--force-template]
       ▼
[版本同步] 比较 .ralph/VERSION (内置 vs workspace)
          内置版本更新 → 增量同步（跳过 projects/ 保留运行状态）
       │
       │  harness run / implement
       ▼
[运行时] ralph.sh → lib/cli.py assemble_prompt → claude --print
```

### Init 阶段 (`harness init`)

- `_get_builtin_template()`: 返回 `Path(__file__).parent.parent / "data" / "workspace"`
- `_copy_template()`: 递归复制，支持 `--force` 覆盖和 merge 模式（跳过已有文件）
- 复制内容包括 `.ralph/`、`.claude/`、markdown 文件
- 支持 `--template` 自定义 workspace 源目录

### Sync 阶段 (`harness sync`)

- 比较内置 `.ralph/VERSION` 与 workspace `.ralph/VERSION`
- 内置版本更新时执行增量同步
- 关键保护：跳过 `projects/` 子目录，保留运行时状态
- `--force-template` 强制同步，`--no-template-update` 跳过

### Sync-Skills 阶段 (`harness sync-skills`)

- 从内置 `harness/data/workspace/.claude/skills/` 复制到 workspace `.claude/skills/`

## Prompt 组装引擎

**核心**: `lib/prompt_assembly.py:assemble_prompt()`

无传统模板引擎（Jinja2/Mako），纯 Python 文件拼接 + f-string：

9 层组装顺序（Lost-in-the-Middle 优化）：

| Pos | 内容 | 策略 |
|-----|------|------|
| 1 HEAD | 项目上下文（env vars） | ~50 tokens |
| 2 HEAD | CLAUDE.md | ~400 tokens |
| 3 HEAD | constraints.yaml 全量规则 | ~800 tokens |
| 4 MID | Agent prompt (coding/init/reviewer) | ~500-1000 tokens |
| 5 MID | Tool schemas | ~600 tokens |
| 6 HEAD | progress.txt（Codebase Patterns + 迭代日志） | ⚠️ 无上限 |
| 7 HEAD | Wiki hint（页数 + tags + /wiki-query） | ~50 tokens |
| 8 MID | context-history（最近 3 条） | ~300 tokens |
| 9 TAIL | CRITICAL constraints reminder | ~200 tokens |

关键约束在位置 3（完整上下文）和位置 9（尾部重申）各出现一次，最大化模型记忆概率。

## 关键环境变量

| 变量 | 用途 |
|------|------|
| `HARNESS_WORKSPACE` | 直接指定 workspace 根目录，跳过目录遍历 |
| `RALPH_TEMPLATES_DIR` | 运行时由 executor 设置，指向 workspace `.ralph/` |
| `RALPH_RUNTIME_DIR` | 运行时指向 `.ralph/projects/<name>/` |

## 打包

`pyproject.toml` 中 `harness = ["data/**/*"]` 确保所有模板数据文件包含在包中。`MANIFEST.in` 显式包含 `.claude/**/*` 和 `.ralph/**/*`。

## See Also

- [Ralph Engine Architecture](ralph-engine.md) — prompt assembly 详细层析与状态文件
- [Harness CLI Commands](harness-cli.md) — 命令参考
- [Discovery System](discovery-system.md) — 模板目录自动发现机制
- [Constraints System](constraints-system.md) — constraints.yaml 结构与渲染
