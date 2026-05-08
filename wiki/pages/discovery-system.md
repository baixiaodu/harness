---
title: "Discovery System"
description: "Auto-discovery of workspace, projects, templates dirs, and runtime dirs via environment variables and directory walk algorithms"
type: concept
tags: [discovery, workspace, project, templates, runtime, env-vars, directory-walk]
sources: [harness/discovery.py, harness/data/workspace/.ralph/lib/cli.py]
created: 2026-04-28
updated: 2026-05-08
related: [templates-system.md, harness-cli.md, ralph-engine.md]
---

# Discovery System

`harness/discovery.py` 提供所有路径自动发现逻辑。几乎所有命令都依赖此模块定位 workspace、项目、模板目录和运行时目录。

## 核心环境变量

| 变量 | 用途 | 优先级 |
|------|------|--------|
| `HARNESS_WORKSPACE` | 直接指定 workspace 根目录，跳过所有目录遍历 | 最高 |
| `HARNESS_PROJECTS_DIR` | 覆盖 projects 目录（默认 `<workspace>/projects`） | 中 |
| `HARNESS_PROJECT_NAME` | 默认项目名（从 `.env.harness` 读取） | 低 |

## 发现函数

### `find_workspace()` — 查找 workspace 根

判定条件：目录含 `.ralph/`（含 `ralph-state.sh`）+ `IDENTITY.md`

1. `HARNESS_WORKSPACE` 设置 → 直接返回（不遍历）
2. 从 CWD 向上最多 6 层，找满足条件的目录
3. 未找到 → 返回 `None`

### `find_templates_dir()` — 查找 `.ralph/` 模板目录

**被调用方**: run、bootstrap、implement、audit、logs、recover、status、doctor、context_monitor

1. `HARNESS_WORKSPACE` 设置 → 检查 `<workspace>/.ralph/`（含 `ralph-state.sh`）
2. 从 CWD 向上最多 6 层，找含 `ralph-state.sh` **和** `lib/cli.py` 的 `.ralph/`
3. 降级：从 CWD 再次向上 6 层，找仅含 `ralph-state.sh` 的 `.ralph/`
4. 未找到 → 返回 `None`

步骤 2 要求 `lib/cli.py` 存在，确保找到的是完整的运行时基础设施。步骤 3 降级兼容只有基础脚本的场景。

### `find_runtime_dir()` — 查找运行时状态目录

运行时状态位于 `workspace/.ralph/projects/<name>/`。

1. 若 `project_name` 给定：从 CWD 向上找 workspace，然后返回 `workspace/.ralph/projects/<name>/`
2. 若无 `project_name`：遍历 workspace 的 projects/ 目录，尝试匹配 CWD 路径
3. Fallback：返回第一个含 `prd.json` 的项目目录

### `find_project_dir()` — 查找项目代码根

从 CWD 向上最多 6 层，匹配以下任一标志：
- `.git/` 目录
- `package.json` 文件
- `backend/` 或 `frontend/` 目录

### `find_project()` — 按名称或上下文解析项目路径

1. 若 name 给定 → 在 `projects/<name>/` 下查找
2. 否则从 CWD 推断：解析 CWD 相对于 `projects/` 的路径

### `get_default_project()` — 读取默认项目名

从 `.env.harness` 读取 `HARNESS_PROJECT_NAME`，fallback 到同名环境变量。

### `find_workspace_root()` — 从运行时目录反推 workspace

1. `HARNESS_WORKSPACE` 设置 → 直接返回
2. 若 `runtime_dir` 给定：向上 3 级 (`runtime_dir → projects/ → .ralph/ → workspace/`)
3. 从 CWD 向上找含 `.ralph/` + `IDENTITY.md` 的目录

## 目录遍历算法模式

所有 `find_*` 函数共享同一模式：

```python
start = cwd or Path.cwd()
for _ in range(6):
    if <condition_met>(start):
        return start
    start = start.parent
return None  # 或 fallback
```

- 最多向上 6 层（平衡性能与覆盖范围）
- 环境变量优先（零遍历开销）
- 条件不满足时逐步降级

## 使用者映射

| 函数 | 主要调用方 |
|------|-----------|
| `find_workspace()` | init、sync、sync-skills、new、doctor、config |
| `find_templates_dir()` | run、bootstrap、implement、audit、logs、recover、status、doctor、context_monitor |
| `find_runtime_dir()` | run、implement、status、logs |
| `find_project_dir()` | executor（设置 PROJECT_DIR 环境变量） |
| `find_project()` | new、common.resolve_project |
| `get_default_project()` | executor（默认项目名解析） |
| `find_workspace_root()` | prompt_assembly（注入 WORKSPACE_ROOT） |

## 路径解析全链路（以 `harness run` 为例）

```
harness run my-app
  │
  ├─ find_templates_dir() → /workspace/.ralph/  (设置 RALPH_TEMPLATES_DIR)
  ├─ find_runtime_dir("my-app") → /workspace/.ralph/projects/my-app/  (设置 RALPH_RUNTIME_DIR)
  ├─ find_project_dir() → /workspace/projects/my-app/  (设置 PROJECT_DIR)
  └─ find_workspace_root() → /workspace/  (设置 WORKSPACE_ROOT)
        │
        ▼
  ralph.sh → lib/cli.py assemble_prompt → claude --print
```

## See Also

- [Templates System](templates-system.md) — 模板目录结构与内容
- [Harness CLI Commands](harness-cli.md) — 各命令如何使用发现结果
- [Ralph Engine Architecture](ralph-engine.md) — 运行时状态文件详解
