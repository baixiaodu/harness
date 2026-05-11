---
title: "Harness CLI Project Structure"
description: "harness CLI 项目自身的代码结构：模块职责、关键文件、调用链路。用于 planning 时精准定位文件，减少 token 消耗。"
type: concept
tags: [harness, cli, project-structure, python, architecture]
sources: [harness/cli.py, harness/commands/, harness/wiki/, harness/discovery.py]
created: 2026-05-11
updated: 2026-05-11
related: [harness-workspace-template.md, harness-cli.md]
---

# Harness CLI 项目结构

> 本文档描述 **harness CLI 工具本身** 的代码结构，不是 workspace 模板。

## 顶层入口

| 文件 | 职责 |
|------|------|
| `harness/__main__.py` | `python -m harness` 入口 |
| `harness/cli.py` | Typer CLI 定义，所有 subcommands 注册点 |
| `harness/__init__.py` | 版本号 |

## 模块划分

### `harness/commands/` — CLI Subcommands

| 文件 | Command | 职责 |
|------|---------|------|
| `bootstrap.py` | `harness bootstrap` | Ralph 基础设施检查与修复 |
| `plan.py` | `harness plan` | 调用 universal-plan skill |
| `run.py` | `harness run` | 执行单个 Ralph story |
| `sync.py` | `harness sync` | workspace 模板同步到项目目录 |
| `dashboard.py` | `harness dashboard` | 启动 Vue dashboard 服务 |
| `wiki.py` | `harness wiki` | wiki 查询/ingest/lint/sync |
| `config.py` | `harness config` | 配置管理 |
| `audit.py` | `harness audit` | 审计检查 |
| `context.py` | `harness context` | 上下文监控 |
| `logs.py` | `harness logs` | 日志查看 |
| `common.py` | — | commands 共享工具函数 |

**Planning 原则**：改 CLI 命令 → 直接定位 `commands/<name>.py`；改命令注册 → 改 `cli.py`。

### `harness/wiki/` — Wiki 引擎

| 文件 | 职责 |
|------|------|
| `page.py` | WikiPage 模型、CRUD |
| `index.py` | index.md 生成与更新 |
| `lint.py` | wiki 健康检查（orphan/stale/broken-ref） |
| `sync.py` | git commit 后自动同步 wiki |
| `log.py` | wiki 操作日志 |
| `extract.py` | 从 source 文件提取实体生成 wiki page |

**Planning 原则**：改 wiki 页面格式 → `page.py`；改索引逻辑 → `index.py`；改 lint 规则 → `lint.py`。

### 其他核心模块

| 文件 | 职责 |
|------|------|
| `discovery.py` | 项目目录发现（workspace/templates/runtime 分离） |
| `skill_manager.py` | `.claude/skills/` 冲突检测、备份、恢复 |
| `context_monitor.py` | 会话上下文健康监控 |
| `executor.py` | CLI command 执行封装 |
| `logger.py` | 结构化 JSONL 日志 |
| `compile.py` | Cython 编译 `.ralph/lib/*.py` |
| `colors.py` | 终端颜色输出 |

## `harness/data/` — 静态资源与模板

| 目录 | 说明 |
|------|------|
| `data/workspace/` | **Workspace 模板** — `harness init` 时复制到用户项目。改这里 = 改所有新项目的初始模板 |
| `data/dashboard/dist/` | Vue dashboard 构建产物 |
| `data/compiled/` | Cython 编译后的 `.so` 文件（平台相关，不提交） |

**关键区分**：`data/workspace/` 是模板（静态），`.ralph/` 下的 runtime 文件是动态生成的。Planning 改 harness CLI 时通常不需要改 workspace 模板。

## 文件查找速查

| 需求 | 文件 |
|------|------|
| 新增 CLI 命令 | `cli.py` + `commands/<new>.py` |
| 改 Ralph prompt 组装 | `data/workspace/.ralph/lib/prompt_assembly.py` |
| 改 Ralph 状态管理 | `data/workspace/.ralph/lib/state.py` |
| 改 Ralph 约束系统 | `data/workspace/.ralph/constraints.yaml` |
| 改 Ralph 规则加载 | `data/workspace/.ralph/lib/rule_loader.py` |
| 改 Ralph 迭代逻辑 | `data/workspace/.ralph/lib/iteration.py` |
| 改 Ralph phase 流程 | `data/workspace/.ralph/ralph-phases.sh` |
| 改 dashboard API | `dashboard/src/api/client.ts` |
| 改 dashboard 页面 | `dashboard/src/views/` |
| 改 wiki 引擎 | `harness/wiki/*.py` |
| 改 universal-plan skill | `data/workspace/.claude/skills/universal-plan/` |
| 改 implement skill | `data/workspace/.claude/skills/implement/` |

## Token 优化建议

当对 harness CLI 做 planning 时：
1. **先读本 wiki 页面** → 定位到具体模块
2. **再读目标文件** → 不需要遍历整个项目
3. **workspace 模板文件（`data/workspace/`）** 通常是静态的，不需要在 planning 时读取，除非明确要改模板
