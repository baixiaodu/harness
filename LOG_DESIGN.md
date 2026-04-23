# Harness 日志系统设计

## 目标

1. **可排查**：Ralph 运行异常时，能回溯完整执行过程
2. **可分析**：结构化日志支持按会话/迭代/故事/级别查询
3. **可迭代**：通过日志分析发现瓶颈和模式，指导功能优化
4. **兼容现有**：progress.txt、session-state.json、tool-audit.jsonl 保持不动

## 日志目录结构

```
.ralph/
├── logs/
│   ├── harness-2026-04-23.jsonl       # 每日结构化日志（主日志）
│   ├── harness-2026-04-22.jsonl
│   ├── iterations/
│   │   ├── iter-001-20260423-103045.log   # 单次迭代的原始输出
│   │   ├── iter-002-20260423-104512.log
│   │   └── ...
│   └── sessions/
│       ├── ralph-myproject-20260423-103045/   # 单次会话的完整归档
│       │   ├── cli.log
│       │   ├── ralph.stdout.log
│       │   └── iterations/
│       └── ...
├── progress.txt                        # 现有：保持兼容
├── session-state.json                  # 现有：保持兼容
├── tool-audit.jsonl                    # 现有：保持兼容
└── .alerts                             # 现有：保持兼容
```

## 日志格式（JSON Lines）

每条日志是一个 JSON 对象：

```json
{
  "ts": "2026-04-23T10:30:45+08:00",
  "level": "INFO",
  "scope": "ralph",
  "event": "iteration_start",
  "session_id": "ralph-myproject-20260423-103045",
  "data": {
    "iteration": 1,
    "story_id": "US-001",
    "timeout": 900
  }
}
```

**字段说明：**
| 字段 | 类型 | 说明 |
|------|------|------|
| `ts` | string | ISO-8601 时间戳 |
| `level` | string | DEBUG / INFO / WARN / ERROR / CRITICAL |
| `scope` | string | 日志范围：cli / ralph / executor / audit / overseer / system |
| `event` | string | 事件类型标识符 |
| `session_id` | string | 会话标识（可选） |
| `data` | object | 事件具体数据 |

## 事件类型定义

### scope: cli
| event | 说明 | data 字段 |
|-------|------|-----------|
| `command_start` | CLI 命令开始 | `command`, `args`, `cwd` |
| `command_end` | CLI 命令结束 | `command`, `exit_code`, `duration_ms` |
| `command_error` | 命令异常 | `command`, `error`, `traceback` |

### scope: executor
| event | 说明 | data 字段 |
|-------|------|-----------|
| `subprocess_start` | 子进程启动 | `cmd`, `cwd`, `env_keys` |
| `subprocess_end` | 子进程结束 | `cmd`, `exit_code`, `duration_ms` |

### scope: ralph
| event | 说明 | data 字段 |
|-------|------|-----------|
| `session_init` | 会话初始化 | `project`, `tool`, `max_iterations` |
| `iteration_start` | 迭代开始 | `iteration`, `story_id`, `timeout` |
| `iteration_end` | 迭代结束 | `iteration`, `exit_code`, `duration_ms` |
| `story_complete` | 故事完成 | `story_id`, `exit_code`, `duration_ms` |
| `failure_recorded` | 失败记录 | `story_id`, `failure_type`, `attempt` |
| `recovery_triggered` | 恢复触发 | `story_id`, `action` |
| `handoff` | Agent 切换 | `from`, `to`, `reason` |
| `overseer_alert` | Overseer 告警 | `alert_type`, `target`, `detail` |

### scope: system
| event | 说明 | data 字段 |
|-------|------|-----------|
| `resource_check` | 资源检查 | `disk_free_mb`, `mem_free_mb` |
| `heartbeat` | 心跳 | `iteration`, `timestamp` |
| `snapshot` | Git stash 快照 | `story_id`, `stash_id`, `files_count` |

## 实现计划

### Phase 1: 核心日志模块
新建 `harness/logger.py`：
- `HarnessLogger` 类：单例模式，JSON Lines 输出
- 文件轮转：按天自动切分
- 级别过滤：默认 INFO，可通过环境变量 `HARNESS_LOG_LEVEL` 调整
- `session()` 上下文管理器：自动注入 session_id
- `tee_stdout_stderr()`：捕获子进程输出同时显示到终端

### Phase 2: CLI 侧埋点
修改 `harness/cli.py`：
- main() 入口自动记录 `command_start` / `command_end`
- 异常捕获记录 `command_error`

修改 `harness/executor.py`：
- `run_ralph()` 记录 `subprocess_start` / `subprocess_end`
- stdout/stderr 通过 tee 同时输出到终端和日志文件

### Phase 3: Ralph 侧埋点
修改 `ralph.sh`：
- 循环体内记录 `iteration_start` / `iteration_end`
- 失败时记录 `failure_recorded`
- overseer 告警直接写入结构化日志（而非仅 .alerts）

修改 `ralph-runner.sh`：
- `run_tool_iteration()` 将每次迭代的原始输出复制到 `logs/iterations/`

### Phase 4: 日志查询命令
增强 `harness logs`：
```bash
# 基础用法（保持兼容）
harness logs -n 50

# 按级别过滤
harness logs --level ERROR

# 按范围过滤
harness logs --scope ralph

# 按事件过滤
harness logs --event iteration_end

# 按会话过滤
harness logs --session ralph-myproject-20260423-103045

# 时间范围
harness logs --since 2026-04-23T10:00:00 --until 2026-04-23T11:00:00

# 原始 JSON
harness logs --json

# 跟随模式
harness logs -f

# 查看某次迭代的原始输出
harness logs --iteration 3
```

### Phase 5: 会话归档
每次 Ralph 会话结束后（正常或异常退出），自动归档：
- 合并该会话的所有日志到 `logs/sessions/{session_id}/cli.log`
- 复制迭代原始输出到 `logs/sessions/{session_id}/iterations/`
- 便于事后完整复盘单次运行

## 关键设计决策

1. **日志位置**：放在 `.ralph/logs/`（运行时目录），与 progress.txt 同目录，便于关联
2. **不替代现有文件**：progress.txt 面向人类阅读，JSONL 面向机器分析，互补关系
3. **tee 模式**：子进程输出同时显示终端 + 写文件，不破坏现有交互体验
4. **按需归档**：只有显式查询时才聚合会话日志，日常写入保持高效追加
5. **环境变量控制**：`HARNESS_LOG_LEVEL=DEBUG` 开启调试，`HARNESS_LOG_DISABLE=1` 关闭日志
