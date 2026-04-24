# Harness 架构设计

## 概述

Harness 是一个自主软件开发编排框架。它管理一个 AI agent 循环：读取 PRD（产品需求文档），迭代实现用户故事，从失败中恢复，并保持声明式目标与实际执行状态之间的一致性。

系统采用 **Python/Bash 混合架构**：Bash 提供外层编排循环（进程管理、超时、信号处理），Python 提供类型化的状态管理、验证和恢复逻辑。两层通过 JSON 文件 + POSIX 建议锁（fcntl.flock）进行通信。

---

## 架构层次

```
┌──────────────────────────────────────────────────────────┐
│             技能层（.claude/skills/）                      │
│  18 个 Claude Code 技能形成有向生命周期流水线：              │
│  规划 → 就绪 → 实施 → 合并                                 │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
│  │implement │ │ralph     │ │prd       │ │agent-browser │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │universal │ │merge-    │ │quality-  │ │ci-check      │ │
│  │-plan     │ │completed │ │gate      │ │              │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ │
│  skill_manager.py：冲突检测、用户级技能备份                  │
└──────────────────────┬───────────────────────────────────┘
                       │ 调用
┌──────────────────────────────────────────────────────────┐
│                     CLI（harness）                         │
│  Python CLI，子命令：status, init, resume 等               │
└──────────────────────┬───────────────────────────────────┘
                       │ 启动
┌──────────────────────▼───────────────────────────────────┐
│              Ralph 循环（ralph.sh / Bash）                  │
│  迭代编排、超时控制、Git 操作、预检、心跳监控                │
├──────────────────────────────────────────────────────────┤
│  ralph-state.sh  │  ralph-runner.sh  │  ralph-phases.sh   │
│ （状态操作）      │ （工具执行）       │ （多阶段）          │
└──────────┬────────┴────────┬────────┴─────────────────────┘
           │                  │
           │  cli.py 桥接     │  JSON IPC
           ▼                  ▼
┌──────────────────────────────────────────────────────────┐
│                  Python 库（lib/）                         │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐ │
│  │ state.py │ │recovery  │ │overseer  │ │ tool_audit   │ │
│  │          │ │ .py      │ │ .py      │ │ .py          │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │schemas   │ │workflow  │ │constraint│ │ handoff.py   │ │
│  │.py       │ │_guard.py │ │s.py      │ │              │ │
│  ├──────────┤ ├──────────┤ ├──────────┤ ├──────────────┤ │
│  │health.py │ │context   │ │prompt    │ │ tool_schemas │ │
│  │          │ │_history  │ │_assembly │ │ .py          │ │
│  └──────────┘ └──────────┘ └──────────┘ └──────────────┘ │
└──────────────────────────────────────────────────────────┘
```

### 第一层：Bash 编排（ralph.sh）

Bash 层是外层循环，负责：

- **进程生命周期**：超时控制、信号处理（EXIT 陷阱写入最终状态）、心跳监控
- **预检检查**：磁盘空间（最少 500MB）、内存（500MB 警告 / 100MB 失败）、Git 可用性、prd.json 的 JSON 合法性
- **迭代执行**：使用组装好的 prompt 运行 `claude --print` 或等效工具，捕获输出和退出码
- **Git 操作**：story 完成时自动提交、工作树 stash 快照、story 顺序强制执行
- **信号处理**：读取 overseer 操作信号文件（`.overseer-action`），响应暂停标记

关键设计决策：外层循环**刻意不解析模型输出结构**，仅识别 `<promise>COMPLETE</promise>`、`<handoff to="..." reason="..."/>` 和 `<tool_call>` XML 标签。结构化决策委托给 Python 层。

### 第二层：Python 逻辑（lib/）

Python 层提供类型化、可测试的逻辑：

- **Pydantic v2 模型**（`schemas.py`）：每个 JSON 状态文件对应一个模型——在 I/O 边界保证结构合法性
- **状态操作**（`state.py`）：接收/返回类型化模型的纯函数，使用原子 .tmp + rename 写入
- **恢复引擎**（`recovery.py`）：故障分类、退避链升级、超时管理
- **Overseer**（`overseer.py`）：健康监控、告警检测（卡死/空转/内存压力）、自动修复
- **约束引擎**（`constraints.py`）：YAML 驱动的行为约束加载、过滤和 Markdown 渲染
- **工具审计**（`tool_audit.py`）：针对模型报告的 tool call 的拒绝列表验证
- **工作流守卫**（`workflow_guard.py`）：会话状态机转换、顺序 story 执行验证
- **代理切换**（`handoff.py`）：通过 XML 标签实现的多 agent 编排
- **健康检查**（`health.py`）：跨平台磁盘/内存查询（macOS + Linux）

### 第三层：JSON IPC（cli.py 桥接）

一个薄 CLI 入口（`cli.py`）将 shell 命令翻译为 Python 函数调用，通过 stdin/stdout JSON 传递数据。这是 Bash 与 Python 之间的**唯一接口**——不能直接模块调用，不能为结构化数据共享环境变量。

```bash
# 示例：Bash 调用 Python 运行 overseer 检查
OVERSEER_CHECK=$(python3 "$RALPH_TEMPLATES_DIR/lib/cli.py" overseer_run_checks "$STATE_FILE" \
  --input "{\"prd_path\":\"$PRD_FILE\"}" 2>/dev/null || echo '{"alerts":[],"alert_count":0}')
```

---

## 核心循环：7 步 Agent 迭代

ralph.sh 的每次迭代遵循以下流程：

### 步骤 1：迭代前状态

- 读取 prd.json 找到第一个待处理的 story（顺序执行）
- 从 prd.json 或恢复覆盖中读取每个 story 的超时时间
- 通过 workflow_guard.enforce_sequential_execution() 验证 story 顺序
- 捕获 BEFORE_STORY_COMPLETED_IDS 用于检测新完成的 story

### 步骤 2：工具执行

- 构建 prompt（约束 + 上下文历史 + 恢复信息）
- 使用超时包装器运行 `claude --print`
- 捕获 stdout + 退出码

### 步骤 3：审计

- 从模型输出中解析 `<tool_call>` XML（tool_audit.parse_tool_calls）
- 针对拒绝列表进行验证（从 constraints.yaml + 内置默认值加载）
- 记录到 tool-audit.jsonl
- 检查 `<handoff to="..." reason="..."/>` XML 标签

### 步骤 4：完成检测

- 检查输出中是否包含 `<promise>COMPLETE</promise>`
- 如果找到且退出码为 0：将会话标记为完成
- 如果退出码为 124：handle_timeout——分类故障，写入故障快照
- 如果退出码非零：handle_crash——分类故障，尝试恢复

### 步骤 5：恢复 / 升级

- 读取 failure-snapshot.json
- 分类故障（超时、OOM、崩溃、缺少依赖等）
- 从退避链中解析恢复动作（按连续失败次数索引）
- 应用动作：增加超时、清除构建缓存、重新安装依赖等
- 将恢复记录写入 recovery-config.json

### 步骤 6：迭代后状态

- 运行 overseer 检查（卡死、空转、超时升级、内存压力）
- 使用迭代数据更新 session-state.json
- 对新完成的 story 自动提交 `feat(<id>): <title>`
- 通过 git stash 快照工作树
- 将上下文条目追加到 context-history.jsonl

### 步骤 7：循环决策

- 检查最大迭代次数 → 退出
- 检查所有 story 完成 → 退出
- 检查暂停标记 → 休眠 30 秒后重试
- 继续步骤 1

---

## 状态管理

### 双状态模型

系统维护两个状态视图，保持最终一致性：

| 文件 | 角色 | 模式 |
|------|------|------|
| `prd.json` | 声明式目标状态——存在哪些 story，哪些已完成 | JSON 数组，包含带 `passes` 和 `skipped` 标志的 userStories |
| `session-state.json` | 实际执行状态——agent 当前在做什么 | Pydantic `SessionState` 模型 |

**一致性机制**：
- `recovery.py` 和 `overseer.py` 中的 `skip_story` 原子地更新**两个**文件（先 prd.json，再 session-state.json）
- `init_state()` 读取 prd.json 来填充待处理/已完成列表
- `reset_for_phase()` 在推进阶段时从 prd.json 同步
- 尽力而为的兜底：如果一个文件损坏，另一个仍可驱动决策

### 状态机（workflow_guard.py）

会话状态转换形成一个经过验证的状态机：

```
running ──→ complete
running ──→ recovering ──→ running（恢复后）
running ──→ needs_review
running ──→ stopped_*（终端状态，无出站转换）
recovering ──→ running | needs_review | stopped_max_iterations
complete / needs_review / stopped_* = 终端状态（无出站转换）
```

非法转换会引发 ValueError。终端状态会阻止会话重启。

### 文件锁定

所有共享状态文件使用 POSIX 建议锁（`fcntl.flock`）：

- **线兼容** Python `fcntl.flock` 与 Bash `flock` CLI——Bash 和 Python 写入者在同一个 `.lock` 文件上协调
- **写入路径**：获取排他锁 → 写入 `.tmp` 文件 → 重命名覆盖目标文件（同文件系统原子操作）→ 释放锁
- **读取路径**：获取共享锁 → 读取 → 释放
- **失败处理**：任何写入错误时清理 `.tmp` 文件

### 文件布局

```
.ralph/
├── ralph.sh                    # 主编排循环
├── ralph-state.sh              # Bash 状态辅助函数（被 source）
├── ralph-runner.sh             # 工具执行
├── ralph-phases.sh             # 多阶段编排
├── lib/
│   ├── cli.py                  # JSON IPC 桥接
│   ├── schemas.py              # 所有 Pydantic v2 模型
│   ├── state.py                # 核心状态操作
│   ├── recovery.py             # 故障恢复引擎
│   ├── overseer.py             # 健康监控
│   ├── constraints.py          # 约束引擎
│   ├── tool_audit.py           # 工具调用拒绝列表
│   ├── workflow_guard.py       # 会话状态机 + story 顺序
│   ├── handoff.py              # Agent 切换检测
│   ├── health.py               # 系统资源检查
│   ├── context_history.py      # 跨迭代上下文
│   ├── prompt_assembly.py      # Prompt 构建
│   └── tool_schemas.py         # 工具模式定义
├── constraints.yaml            # SSOT 行为约束
├── prompts/                    # Agent 特定的 prompt 模板
├── session-state.json          # 执行状态（运行时）
├── recovery-config.json        # 恢复覆盖状态
├── overseer-status.json        # 健康监控状态
├── failure-snapshot.json       # 上次故障详情
├── progress.txt                # 人类可读的进度日志
├── context-history.jsonl       # 每次迭代的结构化记录
└── tool-audit.jsonl            # 每次迭代的工具审计跟踪
```

---

## 恢复系统

### 故障分类

通过退出码 + 输出模式匹配进行分类（`recovery.py:classify_failure`）：

| 故障类型 | 检测方式 | 主恢复动作 |
|---------|---------|-----------|
| `timeout` | 退出码 124 | 超时增加 50%（上限 3600s） |
| `oom_kill` | 退出码 137 | 清除构建缓存 |
| `crash` | 任何非零退出码 | 原样重试 |
| `missing_dependency` | 输出包含 "cannot find module"、"command not found" | 重新安装依赖 |
| `disk_full` | 输出包含 "disk full"、"no space left" | 清理构建产物 |
| `port_in_use` | 输出包含 "EADDRINUSE"、"port already in use" | 杀掉端口占用进程 |
| `permission_denied` | 输出包含 "Permission denied"、"EACCES" | 修复权限 |
| `idle_loop` | 来自空闲检测的显式覆盖 | 简化并提交 |
| `unknown` | 兜底 | 原样重试 |

### 退避链升级

每种故障类型都有一个恢复动作链，按该 story 的连续失败次数索引。链定义在 `_FALLBACK_CHAINS` 中：

```
timeout:         增加超时 → 简化并提交 → 跳过
oom_kill:        清除构建缓存 → 清理产物 → 简化并提交
crash:           原样重试 → 清除构建缓存 → 简化并提交
missing_dep:     重新安装依赖 → 清除构建缓存 → 简化并提交
disk_full:       清理产物 → 清除构建缓存 → 简化并提交
port_in_use:     杀掉端口占用 → 清除构建缓存 → 简化并提交
permission_denied:修复权限 → 简化并提交 → 跳过
idle_loop:       简化并提交 → 跳过
```

- `resolve_recovery_action()` 统计 session-state.json 中该 story 的历史失败次数，按链索引（上限为最后一项）
- 最大尝试检查：如果 `attempt_number >= max_recovery_attempts（默认 3）`，跳过 story
- `skip_story` 是终局动作——同时更新 prd.json（`skipped: true`）和 session-state.json

### 超时管理

- 基础超时：900 秒（15 分钟），US-FINAL 延长至 1200 秒
- 脚手架/初始化 story：通过标题启发式自动延长至 1800 秒
- 恢复覆盖：每次升级 +50%，上限 3600 秒（1 小时）
- 每个 story 最多 2 次超时覆盖，之后强制简化

### 工作树快照

每次迭代前，通过 git stash 快照工作树：

1. **确保 `.ralph/` 在 .gitignore 中**（避免将状态文件也 stash）
2. **检查未跟踪文件数**——如果 >200，回退到自动提交而非 stash（避免大型 node_modules 导致 OOM）
3. **将膨胀目录**（node_modules、.next、dist 等）不安全存在时添加到 .gitignore
4. **对有改动的脏工作树执行 `git stash push -u`**
5. **将快照记录**在 session-state.json 的 `recovery.snapshots[]` 中

故障恢复时，`restore_working_tree()` 弹出最近的 stash。

---

## 约束引擎

### SSOT：constraints.yaml

所有行为约束在单个 `constraints.yaml` 文件中声明。每个约束是一个（禁止，要求）对：

```yaml
- id: wd-cmd-location
  domain: working_directory
  name: "从项目目录运行命令"
  forbidden: "从工作区根目录运行 bash 命令"
  required: "在运行任何 bash 命令之前，务必加上 `cd \"$PROJECT_DIR\" &&`"
  severity: block
  critical: true
  agents: [coding, init, reviewer]
  audit:
    tool: Bash
    pattern: "git\\s+clone"
```

### 三路输出

约束引擎服务于三个独立的消费方：

1. **Prompt 注入**（`constraints.py:render_constraint_markdown`）：将（禁止，要求）对渲染为 Markdown，注入到模型的系统 prompt 中。关键规则在"关键规则提醒"尾部重复。

2. **工具审计拒绝列表**（`constraints.py:get_audit_rules` → `tool_audit.py:_load_deny_list`）：将 `audit_rules` 节 + 每个约束的 `audit` 定义编译成运行的拒绝列表。模型输出的每个 `<tool_call>` XML 都针对这些模式进行验证。

3. **Overseer 告警指导**（`constraints.py:get_suggested_action`）：将 overseer 告警类型（如 "stuck_story"）映射到 `recovery_strategy` 域中的约束 ID，在告警中提供上下文感知的"应该做"指导。

### 内置安全网

如果 `constraints.yaml` 丢失或损坏，`tool_audit.py` 回退到 11 条内置拒绝列表模式，覆盖：rm -rf .ralph/、force push、hard reset、输出压制、rm -rf /、JSON 状态文件截断、sudo、chmod 777、curl|sh、npm 全局安装、chown。

---

## Overseer

### 告警检测器

| 检测器 | 触发条件 | 响应 |
|-------|---------|------|
| `detect_stuck_story` | 同一 story 失败 ≥4 次或超时 ≥2 次 | 跳过 story，建议仅实现 P0 |
| `detect_spinning` | 连续 3+ 次空闲迭代（退出码 0，story 无进展，待处理数不变） | 建议做出决定性变更 |
| `detect_timeout_escalation` | story 首次超时 | 增加超时，建议简化 |
| `detect_phase_issue` | 会话完成但仍有待处理的 story | 建议提交部分进展 |
| `detect_memory_pressure` | 可用内存 <300MB（警告）、<150MB（暂停）、<100MB（危险） | 写入暂停标记，需手动恢复 |

### 自动修复动作

Overseer 可执行三种操作：

1. **skip_story**：原子地将 story 在 prd.json 和 session-state.json 中都标记为跳过
2. **clear_build_caches**：删除 .vite/、dist/、node_modules/.cache/、screenshots/
3. **信号文件**：写入 `.overseer-action` 供 ralph.sh 在下一次迭代时读取（TIMEOUT_OVERRIDE、SKIP_STORY 信号）

### 内存压力处理

跨平台（macOS + Linux），通过 `health.py` 实现：

- **警告（300MB）**：记录告警，不自动操作
- **暂停（150MB）**：写入 `.pause` 标记文件，迭代循环跳过，每 30 秒休眠重试，直到标记被移除
- **危险（100MB）**：紧急告警，需要手动干预

---

## Agent 切换

### XML 协议

模型通过在输出中的 XML 标签请求切换：

```xml
<handoff to="reviewer" reason="UI implementation complete, requesting code review"/>
```

### 验证

- 目标 agent 必须在 `VALID_AGENTS = {"coding", "init", "reviewer"}` 中
- 切换到当前 agent 本身的请求被静默忽略
- 未知 agent 被拒绝，返回包含列出有效选项的错误信息

### 状态追踪

- 切换历史记录在 session-state.json 的 `handoff_history[]` 中
- `current_agent` 字段决定下一次迭代使用哪个 prompt 模板
- 每种 agent 类型在 `prompts/{agent}.md` 中有自己的 prompt 文件

---

## 多阶段模式

对于大型项目，manifest.json 可以定义多个阶段，每个阶段有独立的 prd.json：

1. `ralph.sh` 检测到 `--manifest` 参数 → 委托给 `ralph-phases.sh`
2. `ralph-phases.sh` 遍历各阶段，生成阶段特定的 prd.json
3. 推进阶段时，`reset_for_phase()` 从新的 prd.json 同步会话状态
4. 阶段上下文（阶段编号、标题）通过 session-state.json 中的 `phase` 字段在重新初始化时保持

---

## 文件完整性与安全性

### 写入原子性

每次 Python 状态写入都遵循相同模式：

```python
tmp = path.with_suffix(path.suffix + ".tmp")
try:
    tmp.write_text(data)  # 写入临时文件
    tmp.rename(path)      # 原子重命名覆盖目标
except Exception:
    tmp.unlink(missing_ok=True)
    raise
```

### 崩溃恢复

- **心跳**：每次迭代写入 `/tmp/ralph-heartbeat-{project}`；如果超过 10 分钟未更新，则认为前一次运行已崩溃
- **EXIT 陷阱**：Bash `trap cleanup_on_exit EXIT` 在任何退出时写入终端会话状态（包括 macOS 上的 kill -9、OOM 杀死）
- **过期临时文件清理**：启动时清理 `/tmp/ralph-prompt-*.md`、`/tmp/ralph-iter-*.out` 和 `*.tmp` 文件

### 预检验证

在任何迭代运行之前：
1. 磁盘空间 ≥500MB
2. 内存 ≥100MB（失败）/ 500MB（警告）
3. prd.json 存在且为合法 JSON
4. Git 仓库可访问
5. Story 顺序正确（无跳过的 story）
6. 没有处于 `running` 或 `recovering` 状态的现有会话

---

## Git 集成

### 按 Story 提交

每个新完成的 story（通过比较 BEFORE/AFTER `passes: true` ID 检测）自动提交：

```
feat(<story-id>): <story title>
```

这创建了干净的、粒度细的提交历史，每次提交映射到恰好一个用户 story。

### 工作树快照

在提交之间，工作树在每次迭代结束时通过 `git stash push -u` 快照。这确保未提交的变更能在崩溃中存活。Stash 守卫防止过多的未跟踪文件（>200 文件 = 回退到自动提交）。

### 分支跟踪

- 当前分支从 prd.json 的 `branchName` 字段读取
- 分支变更时，前一次运行的产物归档到 `archives/{date}/{branch-name}/`
- `.last-branch` 文件跟踪前一个分支，用于变更检测

---

## 安全模型

### 危险操作预防

15 条审计规则（12 条来自 constraints.yaml + 3 条独有的内置默认值）在 tool call 层面阻止危险操作：

| 类别 | 规则 |
|------|------|
| **文件系统破坏** | rm -rf .ralph、rm -rf /、:> *.json、chmod 777、chown |
| **权限提升** | sudo |
| **远程执行** | curl | sh |
| **Git 完整性** | force push、hard reset |
| **系统污染** | npm 全局安装、pip 系统安装 |
| **安全压制** | > /dev/null \|\| true |

### 工具调用审计层

`tool_audit.py` 模块是一个**部分实现的步骤 3-5**——它无法拦截 `claude --print` 内部的 tool call（那是一个黑盒），但它可以：

1. 从模型输出中解析 `<tool_call>` XML 声明
2. 针对拒绝列表进行验证
3. 将结果记录到 `tool-audit.jsonl`
4. 标记带有 `block` 级别违例的迭代

### Agent 行为约束

通过 constraints.yaml 中的 25+ 个（禁止，要求）对来指导模型，覆盖：
- 工作目录纪律（始终 cd 到 PROJECT_DIR）
- 顺序 story 执行（一次迭代一个 story，不超前）
- 恢复策略（超时则简化，空闲则果断行动）
- 质量门（测试必须通过，在同一迭代中修复）
- UI 验证（对照设计参考的浏览器 QA）
- 自主性（从不询问用户下一步）

---

## 指标与可观测性

### 结构化日志

- **context-history.jsonl**：每次迭代的结构化记录（story、退出码、耗时、Git diff 摘要、关键决策）
- **tool-audit.jsonl**：每次迭代的工具调用声明和验证错误
- **故障历史**：session-state.json 中的结构化条目，包含时间戳、类型和恢复动作

### 聚合指标（harness status --metrics）

从上下文历史与会话状态计算得出：

| 指标 | 来源 |
|------|------|
| 迭代利用率 | currentIteration / maxIterations |
| 平均迭代耗时 | context-history.jsonl duration_seconds |
| Story 完成率 | completed / (completed + pending + skipped) |
| 平均 Story 耗时 | completedStories[].durationSeconds |
| 故障类型分布 | failureHistory[].failureType |
| Git 吞吐量 | 变更文件数、插入/删除行数 |
| 趋势迷你图 | 最近 10 次迭代的退出码 |

### 状态显示（harness status）

显示当前会话状态：项目、状态、会话 ID、当前 story（含尝试次数）、阶段进度和队列摘要（待处理/已完成/已跳过/失败数）。

---

## 技能系统

Harness 包含一个**基于技能的工作流系统**——18 个技能形成了从规划到部署的完整开发生命周期。技能是 Claude Code 的原生插件机制（SKILL.md 文件），通过冲突检测层增强，确保项目级技能优先于用户级技能。

### 技能生命周期

```
用户请求
    │
    ▼
技能选择 ─── 技能冲突检测器（skill_manager.py）
    │          检测用户级技能是否会截取项目级技能的路由。
    │          可选择将冲突的用户技能备份。
    ▼
技能执行
    │
    ▼
输出 / 副作用
```

技能通过描述文本匹配触发。`skill_manager.py` 维护一个域触发词映射表，检测用户级技能描述何时与项目技能域重叠（例如 "implement"、"prd"、"ralph"），并可将冲突的用户技能备份到 `~/.claude/skills/.harness-backup/`。

### 技能流水线

技能形成一个**有向生命周期流水线**：

```
用户需求
    │
    ├── /universal-plan     需求拆解、阶段规划
    ├── /strategic-proposal  架构与策略评审
    │
    ▼
    ├── /ready-state        编码前的预检检查
    ├── /bootstrap          初始化工作区、脚手架项目
    │
    ▼
    ├── /prd                从任务卡片创建 PRD
    ├── /ralph              将 PRD 转换为 prd.json
    │
    ▼
    ├── /implement          统一入口：检测 manifest/roadmap，启动 Ralph
    │   │
    │   ├── 适配器 A：manifest.json → 阶段计划 → prd.json → Ralph
    │   ├── 适配器 B：ROADMAP.md → 任务卡片 → /prd → /ralph → Ralph
    │   │
    │   ├── /agent-browser  Ralph 循环中的 UI 验证
    │   ├── /quality-gate   Ralph 循环中的提交前质量检查
    │   ├── /ci-check       Ralph 完成后的 CI 流水线检查
    │   └── /merge-completed 功能分支合并与部署
    │
    ▼
    ├── /backlog-rank       优先排列积压项
    ├── /issue-triage       缺陷和问题分类
    ├── /figma-ui-plan      设计到代码流水线（FigSpec → PRD）
    ├── /axure-ui-plan      Axure 原型 → 实现计划
    ├── /ci-status          快速 CI 状态检查
    ├── /strategy-review     代码评审与架构评估
    └── /create-project     脚手架新项目结构
```

### 关键技能详解

#### /implement — 统一实施入口

`/implement` 技能是所有实施工作的**主要入口**。它遵循 10 步流水线：

| 步骤 | 描述 |
|------|------|
| 0：引导 + 项目 + 就绪 | 解析 PROJECT_NAME，自动修复，运行就绪状态检查 |
| 1：同步脚本 | 将 `.ralph/` 从工作区同步到项目目录 |
| 2：守卫 — tmux 存活？ | 如果 Ralph 会话存在且为新状态 → 跳过 |
| 3：守卫 — 未合并分支？ | 存在 feat/* 分支 → 调用 `/merge-completed` |
| 4：检测输入源 | 适配器 A（manifest.json）或适配器 B（ROADMAP.md） |
| 5：验证 prd.json | JSON 合法性，故事数量 > 0 |
| 6：注入 US-FINAL | 幂等——如果已存在则跳过 |
| 7：评审审查 | manifest 模式自动跳过；roadmap 模式最多 2 轮 |
| 8：验证 CLAUDE.md 规则 | 必需段落存在 |
| 9：在 tmux 中启动 Ralph | 基于故事数量的动态迭代限制 |
| 10：记忆协议 | 保存进度到记忆，报告健康状态 |

**适配器 A（Manifest 模式）：** 当 `projects/.ralph/phases/manifest.json` 存在时触发。通过 `project.py:convert_plan_to_prd()` 读取阶段计划，生成多阶段 prd.json，启动 `ralph.sh --manifest`。

**适配器 B（Roadmap 模式）：** 当没有 manifest 时触发。选取 ROADMAP.md 中顶部的项，创建任务卡片，运行 `/prd` → `/ralph` → 生成 prd.json，直接启动 ralph.sh。

**动态迭代限制：**
- Manifest 模式：20 次迭代
- Roadmap 模式：10 次（≤4 个故事）、15 次（≤7 个）、20 次（8+ 个）

#### /ralph — PRD 到 prd.json 转换器

`/ralph` 技能将 Markdown PRD 转换为 `prd.json` 格式。强制执行：

- **合理粒度**：每个故事必须能在一次 Ralph 迭代（一个上下文窗口）内完成。经验法则：如果一个变更不能用 2-3 句话描述，就拆分故事。
- **依赖排序**：故事按优先级顺序执行；前面的故事不能依赖后面的故事（模式 → 后端 → UI → 聚合）。
- **可验证的验收标准**：每个标准必须是 Ralph 可以检查的（不能模糊）。每个故事必须包含"Typecheck passes"。UI 故事必须包含"使用 agent-browser 技能在浏览器中验证"。
- **US-FINAL 约定**：每个 prd.json 的最后一个故事创建功能分支、归档运行、写入 MERGE_REQUEST.md 并验证 CI 通过。

#### /agent-browser — UI 验证

集成到 Ralph 的内循环中用于 UI 故事。实现后，调用 agent-browser 技能导航到受影响的页面，截取屏幕截图，并对照设计参考验证视觉保真度。截图保存到 `$PROJECT_DIR/screenshots/<story-id>-qa.png`。

#### /prd — 任务卡片到 PRD

将任务卡片（`projects/$PROJECT_NAME/tasks/_backlog/`）转换为结构化的 PRD Markdown 文件。

### 可运行辅助工具

三个技能提供独立于 Ralph 循环的命令行工具：

- **`ci-status/ci-local.sh`** — 运行本地 CI 检查（lint、typecheck、test）并报告结果
- **`create-project/create-project.sh`** — 交互式项目脚手架
- **`figma-ui-plan/figma-export.sh`** — 导出 Figma 设计令牌用于代码生成
- **`figma-ui-plan/visual-qa-diff.py`** — 像素级截图对比，用于视觉回归测试

### 冲突检测

`skill_manager.py` 模块解决了 Claude Code 的一个具体行为：虽然项目级技能具有最高的**加载**优先级，但技能**选择**是基于描述的。一个描述宽泛的用户级技能可能会截取本应路由到项目级技能的调用。

检测器：
1. 扫描 `~/.claude/skills/` 查找用户级技能
2. 与项目技能（`workspace/.claude/skills/`）对比
3. 通过以下方式标记冲突：精确名称匹配，或者描述与域触发短语重叠
4. 可选择将冲突的用户技能备份到 `~/.claude/skills/.harness-backup/`

15 个域触发集合覆盖所有项目技能（universal-plan、prd、implement、ralph、agent-browser 等），包含多语言触发短语（英语 + 中文）。

---

## 测试理念

Python 层设计为可测试：

- **纯函数**：状态操作接收/返回类型化模型，所有 I/O 通过 Path 参数
- **无全局状态**：每个模块自包含，有惰性缓存，可在测试中失效
- **聚焦模式**：Pydantic v2 模型处理验证，减少业务逻辑中的样板代码

测试覆盖：审计规则、恢复退避链、双状态一致性、幂等性、指标格式化、工作树守卫、状态机转换和 PRD story 顺序验证。
