# Ralph 观测监管机制：高可用重启方案

> **Status**: Implemented (2026-04-15)

## 现状分析

### 现有组件及职责

| 组件 | 职责 | 部署位置 | 问题 |
|------|------|---------|------|
| `ralph.sh` | 主循环，单次迭代调用 Claude | `workspace/.ralph/` (templates) + `project/.ralph/` (runtime) | 无自我重启能力 |
| `ralph-overseer.sh` | 后台守护进程，检测 stuck/spinning/timeout | tmux 独立 pane | 与 Ralph 共生命周期——tmux 崩溃时 overseer 也消失 |
| `ralph-watchdog.sh` | 按需健康检查 | 脚本，非守护 | 需要外部触发器 |
| `ralph-recovery.sh` | 失败诊断+恢复 | 纯脚本，被调用 | 只做恢复，不处理重启 |
| `ralph-resume.sh` | 重连死掉的 tmux session | 脚本 | 仅检查 multi-phase manifest，忽略单项目模式 |
| `session-state.json` | 运行时状态 | `project/.ralph/` | 已有，但未被外部可靠读取 |
| `heartbeat file` | 每次迭代写入 | `/tmp/ralph-heartbeat-<project>` | tmpfs 可能重启后消失 |
| `heartbeats.conf` | 心跳调度器 | 每 2h 触发 implement | 频率低，不覆盖崩溃场景 |

### 核心问题

1. **Overseer 与 Ralph 同生共死**：两者在同一 tmux session 里，tmux 挂了两个都没了
2. **Watchdog 没有触发机制**：脚本存在但没人定期调用
3. **resume.sh 覆盖面不完整**：只看 multi-phase 项目，不看单项目 Ralph
4. **状态检测依赖分散**：tmp 文件 + state.json + progress.txt 三者不一致
5. **没有指数退避**：崩溃后无限重启可能导致资源耗尽
6. **缺少崩溃隔离**：连续崩溃无上限，故事级 skip 策略不完善
7. **空闲检测只看时间不看产出**：Agent 可以在 59s 内做无意义操作，永远不会触发 idle 检测
8. **Recovery 可能无限循环**：recovery → restart → 同样失败 → 无限循环
9. **Skip 导致假完成**：所有故事被 skip 后 Ralph 输出 COMPLETE，实际零产出
10. **Overseer 永不过期**：`while true` 循环无最大运行时间限制

---

## 方案设计：三层监管架构

```
┌─────────────────────────────────────────────────────────────┐
│  Layer 3: External Guardian (cron / launchd / systemd)      │
│  ┌───────────────────────────────────────────────────────┐  │
│  │  ralph-guardian.sh (lightweight, idempotent)          │  │
│  │  • 每 3 分钟检查所有项目                               │  │
│  │  • 读取 session-state.json + heartbeat                 │  │
│  │  • 决策：healthy / stale / dead / never-started       │  │
│  │  • 调用 ralph-resume.sh 重启                           │  │
│  └───────────────────────────────────────────────────────┘  │
│                      ▲ 调用                                   │
├──────────────────────┼───────────────────────────────────────┤
│  Layer 2: Resume Manager                                     │
│  │                                                            │
│  • ralph-resume.sh —— 增强版（已存在，需改造）                │
│  • 扫描所有有 session-state.json 且 status=running 的项目     │
│  • 指数退避 + 最大重试上限                                    │
│  • 快照恢复 → 重建 tmux session                               │
│  └── 调用 ralph-recovery.sh（分类失败原因）                   │
│                      ▲ 运行于                                 │
├──────────────────────┼───────────────────────────────────────┤
│  Layer 1: In-Session Overseer (已有)                         │
│  │                                                            │
│  • ralph-overseer.sh —— 运行时监控                            │
│  • 检测 spinning / stuck / timeout / memory                  │
│  • 自动 skip story + 超时升级                                 │
│  • 与 ralph.sh 通过 .overseer-action 信号文件通信            │
│                      ▲ 运行于 tmux session 内                 │
├──────────────────────┼───────────────────────────────────────┤
│  Layer 0: Ralph Main Loop                                    │
│  │                                                            │
│  • ralph.sh / ralph-phases.sh                                │
│  • 每次迭代写 heartbeat + state                              │
│  • 空闲检测 + 超时处理                                        │
│  • 退出前写最终状态                                           │
└──────────────────────┴───────────────────────────────────────┘
```

---

## 改造清单

### 改造 1: `ralph-resume.sh` —— 增强为全局 Resume Manager

**当前问题**：只检查 multi-phase manifest，忽略单项目模式。

**改造内容**：

```bash
# 扫描策略：覆盖三种 Ralph 启动模式
scan_all_projects() {
  # 1. 单项目模式：project/.ralph/prd.json 存在但无 manifest
  # 2. 多项目模式：project/.ralph/phases/manifest.json 存在
  # 3. 嵌套模式：workspace/.ralph/ 下直接运行（当前工作区）

  for candidate in "$WORKSPACE_ROOT"/projects/*/; do
    [ -d "$candidate/.ralph" ] || continue
    local ralph_dir="$candidate/.ralph"
    local state_file="$ralph_dir/session-state.json"

    # 有 session-state 说明曾经启动过
    [ -f "$state_file" ] || continue

    # 检查是否需要恢复
    should_resume "$ralph_dir" "$state_file" || continue

    # 执行恢复
    resume_project_from_state "$candidate" "$ralph_dir" "$state_file"
  done
}

should_resume() {
  local ralph_dir="$1" state_file="$2"
  local project_name
  project_name=$(basename "$(dirname "$ralph_dir")")
  local session="ralph-${project_name}"

  # tmux session 活着 → 不需要恢复
  tmux has-session -t "$session" 2>/dev/null && return 1

  # 检查 session 状态
  local status
  status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null)

  case "$status" in
    running|recovering)
      # 之前正在运行但 session 没了 → 中断，需要恢复
      return 0 ;;
    complete)
      # 已完成 → 检查是否有未完成的 phase
      return 0 ;;  # 让 manifest 检查决定
    stopped_max_iterations|failed)
      # 明确终止 → 不恢复
      return 1 ;;
    *)
      # 未知状态，检查 heartbeat 年龄
      check_heartbeat_stale "$ralph_dir" ;;
  esac
}
```

**指数退避机制**（新增 `recovery-config.json` 字段）：

```json
{
  "version": 1,
  "project": "UI",
  "storyTimeoutOverrides": {},
  "globalTimeoutMultiplier": 1.0,
  "totalRecoveryCount": 0,
  "crashHistory": [
    {
      "timestamp": "2026-04-15T14:30:00+08:00",
      "storyId": "US-001",
      "failureType": "timeout",
      "resumeAttempt": 1
    }
  ],
  "resumeBackoff": {
    "consecutiveResumes": 2,
    "lastResumeAt": "2026-04-15T14:30:00+08:00",
    "nextAllowedAt": "2026-04-15T14:35:00+08:00",
    "maxConsecutiveResumes": 5
  }
}
```

退避规则：
- 第 1 次：立即重启
- 第 2 次：等待 5 分钟
- 第 3 次：等待 15 分钟
- 第 4 次：等待 30 分钟
- 第 5 次：标记为 `unrecoverable`，写入 `.alerts`，停止恢复

### 改造 2: 新增 `ralph-guardian.sh` —— 外部监管守护

**定位**：超轻量脚本，唯一职责是"发现死 session 并拉起"。
**触发**：`heartbeats.conf` 每 3 分钟 cron 调度，或 `launchd` / macOS `cron`。
**设计原则**：无状态、幂等、< 50 行、不依赖任何运行中进程。

```bash
#!/bin/bash
# ralph-guardian.sh — External guardian: detect dead Ralph sessions
# and trigger auto-resume. Designed for cron (every 3 min).
#
# Usage: bash ralph-guardian.sh [--workspace /path]
set -e

WORKSPACE="${1:-.}"
STATE_MARKER="$WORKSPACE/.ralph/.guardian-last-check"

# Update guardian marker (watchdog liveness proof)
date +%s > "$STATE_MARKER"

# Scan all projects with .ralph/session-state.json
for state_file in "$WORKSPACE"/projects/*/.ralph/session-state.json; do
  [ -f "$state_file" ] || continue

  project_dir=$(dirname "$(dirname "$state_file")")
  project_name=$(basename "$project_dir")
  session="ralph-${project_name}"
  ralph_dir="$project_dir/.ralph"

  # Skip if tmux session is alive
  tmux has-session -t "$session" 2>/dev/null && continue

  # Check if session was running (not complete/failed)
  status=$(jq -r '.session.status // "unknown"' "$state_file" 2>/dev/null)
  [[ "$status" == "running" || "$status" == "recovering" ]] || continue

  # Check heartbeat staleness (if available)
  hb_file="/tmp/ralph-heartbeat-${project_name}"
  if [ -f "$hb_file" ]; then
    hb_age=$(( $(date +%s) - $(stat -f %m "$hb_file" 2>/dev/null || echo 0) ))
    [ "$hb_age" -lt 600 ] && continue  # still fresh, tmux just died
  fi

  echo "[guardian] Dead session detected: $session (status=$status)"

  # Trigger resume (uses exponential backoff internally)
  bash "$WORKSPACE/.ralph/ralph-resume.sh" "$project_name"
done
```

### 改造 3: `ralph.sh` —— 优雅退出写最终状态

**当前问题**：被 kill 时没有机会写 final state。

**改造**：添加 trap 处理：

```bash
# At the top of ralph.sh, after state initialization:

cleanup_on_exit() {
  local exit_code=$?
  if [ -f "$STATE_FILE" ]; then
    local tmp="${STATE_FILE}.tmp"
    jq --arg ec "$exit_code" --arg now "$(date -u +%Y-%m-%dT%H:%M:%S+08:00)" \
      '.session.status = (if $ec == "0" then "complete" elif $ec == "124" then "timed_out" else "crashed" end) |
       .session.lastIterationEnd = $now' \
      "$STATE_FILE" > "$tmp" 2>/dev/null && mv "$tmp" "$STATE_FILE"
  fi
  rm -f "$HEARTBEAT_FILE"
}
trap cleanup_on_exit EXIT
```

**效果**：无论是 `kill`、`timeout`、OOM kill 还是正常退出，`session-state.json` 都会被更新为最终状态，Guardian 可以据此判断是否需要恢复。

### 改造 4: 心跳文件持久化

**当前问题**：heartbeat 写在 `/tmp/`，系统重启后丢失。

**改造**：双写策略：

```bash
# In ralph.sh heartbeat write section:
HEARTBEAT_FILE="/tmp/ralph-heartbeat-${PROJECT_NAME}"
HEARTBEAT_PERSISTENT="$RALPH_RUNTIME_DIR/.heartbeat"

write_heartbeat() {
  echo "$i" > "$HEARTBEAT_FILE"
  echo "$i|$(date +%s)" > "$HEARTBEAT_PERSISTENT"
}
```

Guardian 优先读 `/tmp/`（更快），fallback 读 `.ralph/.heartbeat`（持久）。

### 改造 5: Heartbeat 调度集成

在 `heartbeats.conf` 新增 Guardian 调度：

```
*/3 * * * * | heartbeats/ralph-guardian.md | claude | 0-23
```

对应 `heartbeats/ralph-guardian.md`：

```markdown
# Ralph Guardian Heartbeat

Run `bash .ralph/ralph-guardian.sh` to check all Ralph sessions.
If any session is dead with status=running/recovering, auto-resume it.

## Tasks
1. Run `bash .ralph/ralph-guardian.sh` from workspace root
2. If output shows no dead sessions → `HEARTBEAT_OK`
3. If resume triggered → log project name, session, reason
4. Append summary to `memory/YYYY-MM-DD.md`
```

---

## 恢复决策矩阵

| 检测条件 | session-status | heartbeat-age | tmux-alive | 动作 |
|---------|---------------|---------------|------------|------|
| 正常运行 | running | < 10min | yes | 无操作 |
| 刚挂掉 | running | > 10min | no | 快照 → recovery → resume |
| 超时退出 | running | > 10min | no | recovery（增大超时）→ resume |
| 已完成 | complete | N/A | no | 检查下一 phase → 有则 resume |
| 达到上限 | stopped_max_iterations | N/A | no | 不恢复，写总结 |
| 从未启动 | 文件不存在 | N/A | no | 不恢复 |
| 连续崩溃 5 次 | crashed | N/A | no | 标记 unrecoverable，告警 |

---

## 文件变更总结

| 文件 | 变更类型 | 改动 |
|------|---------|------|
| `.ralph/ralph.sh` | 改造 | EXIT trap + 心跳双写 + git diff 验证 + 故事预算 + 假完成检测 + 启动预检 + 恢复后验证 |
| `.ralph/ralph-resume.sh` | 改造 | 单项目模式 + 指数退避 + unrecoverable 标记 |
| `.ralph/ralph-guardian.sh` | **新增** | 外部监管守护（<50 行） |
| `.ralph/ralph-overseer.sh` | 改造 | 最大生命周期 + Ralph 存活检查 |
| `.ralph/ralph-watchdog.sh` | 适配 | 更新目录引用为 `RALPH_RUNTIME_DIR` |
| `heartbeats/ralph-guardian.md` | **新增** | Guardian 心跳任务定义 |
| `heartbeats.conf` | 改造 | 新增 Guardian 调度（每 3 分钟） |

---

## 防空跑 & 防死循环机制

> 这是监管机制的核心——不仅要能重启，还要确保重启后不浪费资源。

### 现有防护漏洞分析

| 漏洞 | 当前实现 | 为什么不够 |
|------|---------|-----------|
| **空闲检测只看时间** | 60s 阈值，3 次连续 → recovery | Agent 可以在 59s 内做无意义的 read-only 操作（只读文件、只打印），永远不会触发 |
| **无故事级迭代预算** | 全局 `MAX_ITERATIONS=15` | 一个不可能完成的故事可以耗尽所有迭代，后面的故事没机会 |
| **Recovery 无限循环** | recovery → restart → 同样失败 → recovery | 没有 recovery 次数上限和退避，可能无限循环 |
| **Skip 导致假完成** | skip 设置 `passes: true` | 所有故事都被 skip 后，Ralph 输出 `<promise>COMPLETE</promise>`，实际零产出 |
| **Overseer 永不过期** | `while true; sleep 30` | 如果 Ralph 卡住，overseer 无限期运行并持续发送 skip 信号 |
| **启动前无预检** | 直接进循环 | prd.json 所有故事已完成但 Ralph 仍启动 → 空跑一次 Claude 调用 |
| **恢复后无进展验证** | recovery 后直接重启 | 不验证恢复是否有效，可能恢复到一个仍然会失败的状态 |

### 防护层 1: Git Diff 验证（防空跑）

**问题**：当前 idle 检测只看执行时间，不看实际产出。

**方案**：每次迭代结束时，用 git diff 验证是否有任何变化。

```bash
# 在 ralph.sh 主循环末尾添加（state_update_iteration 之前）：

# --- Progress verification: did the iteration produce real changes? ---
if [ -d "$PROJECT_DIR/.git" ]; then
  CHANGES_THIS_ITER=$(git diff --stat HEAD -- . 2>/dev/null | tail -1 | grep -oE '[0-9]+ insertion|[0-9]+ deletion' | wc -l)
  NEW_COMMITS_THIS_ITER=0
  if [ -f "$LAST_COMMIT_HASH" ]; then
    PREV_HASH=$(cat "$LAST_COMMIT_HASH")
    CURR_HASH=$(git rev-parse HEAD 2>/dev/null || echo "")
    if [ "$PREV_HASH" != "$CURR_HASH" ] && [ -n "$CURR_HASH" ]; then
      NEW_COMMITS_THIS_ITER=1
    fi
    echo "$CURR_HASH" > "$LAST_COMMIT_HASH"
  else
    git rev-parse HEAD > "$LAST_COMMIT_HASH" 2>/dev/null
  fi

  # 连续 N 次迭代既无代码变更也无新提交 → 确认空跑
  if [ "$CHANGES_THIS_ITER" -eq 0 ] && [ "$NEW_COMMITS_THIS_ITER" -eq 0 ]; then
    CONSECUTIVE_NO_CHANGES=$((CONSECUTIVE_NO_CHANGES + 1))
  else
    CONSECUTIVE_NO_CHANGES=0
  fi

  if [ "$CONSECUTIVE_NO_CHANGES" -ge 5 ]; then
    echo "CRITICAL: $CONSECUTIVE_NO_CHANGES iterations with zero code changes — confirmed empty run"
    state_mark_session_status "$STATE_FILE" "stopped_empty_run"
    exit 1  # 立即终止，不浪费 Claude 调用
  fi
fi
```

**与现有 idle 检测的关系**：互补而非替代。
- Idle 检测（60s 时间阈值）→ 捕捉快速空转
- Git diff 检测（零变更计数）→ 捕捉慢速空转（Agent 花 5 分钟但最终没改任何东西）

### 防护层 2: 故事级迭代预算

**问题**：一个故事耗尽所有迭代。

**方案**：单个故事最多占用 `ceil(MAX_ITERATIONS * 0.4)` 次迭代（默认 15 * 0.4 = 6 次）。

```bash
# 在 ralph.sh 主循环开头添加（迭代计数之后）：

# --- Story-level iteration budget ---
STORY_MAX_ITERATIONS=$(( (MAX_ITERATIONS * 4 + 9) / 10 ))  # ceil(40%)
if [ -n "$CURRENT_STORY_ID" ]; then
  STORY_ITER_COUNT=$(jq --arg sid "$CURRENT_STORY_ID" \
    '[.failureHistory[] | select(.storyId == $sid)] | length' "$STATE_FILE" 2>/dev/null || echo "0")
  # Also count completed story time from session state
  if [ "$STORY_ITER_COUNT" -ge "$STORY_MAX_ITERATIONS" ]; then
    echo "WARNING: Story $CURRENT_STORY_ID consumed $STORY_ITER_COUNT iterations (limit: $STORY_MAX_ITERATIONS)"
    echo "  → Marking as skipped and moving to next story"

    # Force skip via recovery
    SKIP_TMP="$RALPH_RUNTIME_DIR/failure-snapshot.json"
    cat > "$SKIP_TMP" << SKIP_EOF
{
  "version": 1, "storyId": "$CURRENT_STORY_ID", "storyTitle": "$CURRENT_STORY_TITLE",
  "iteration": $i, "attemptNumber": $STORY_ITER_COUNT, "exitCode": 1,
  "failureType": "budget_exhausted", "timeoutSeconds": 0, "durationSeconds": 0,
  "timestamp": "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")",
  "lastOutputLines": ["Story exceeded iteration budget of $STORY_MAX_ITERATIONS"],
  "diagnosis": {"category": "budget_exhausted", "details": "Story consumed $STORY_ITER_COUNT/$STORY_MAX_ITERATIONS iterations"}
}
SKIP_EOF

    bash "$RALPH_TEMPLATES_DIR/ralph-recovery.sh" "$RALPH_RUNTIME_DIR" "$PROJECT_DIR"
    CONSECUTIVE_TIMEOUTS=0
    CONSECUTIVE_IDLE=0
    CONSECUTIVE_NO_CHANGES=0
  fi
fi
```

### 防护层 3: Recovery 退避 + 上限

**问题**：Recovery → restart → 同样失败 → 无限循环。

**方案**：在 `recovery-config.json` 中维护 `resumeBackoff`，每次重启检查是否允许。

```bash
# 在 ralph-resume.sh 的 resume_project 函数中添加：

check_backoff() {
  local ralph_dir="$1"
  local recovery_file="$ralph_dir/recovery-config.json"
  [ -f "$recovery_file" ] || return 0  # 无配置文件，允许恢复

  local backoff
  backoff=$(jq '.resumeBackoff // null' "$recovery_file" 2>/dev/null || echo "null")
  [ "$backoff" = "null" ] && return 0

  local consecutive
  consecutive=$(echo "$backoff" | jq -r '.consecutiveResumes // 0')
  local max_resumes=$(echo "$backoff" | jq -r '.maxConsecutiveResumes // 5')
  local next_allowed=$(echo "$backoff" | jq -r '.nextAllowedAt // "now"')
  local now_epoch
  now_epoch=$(date +%s)
  local next_epoch
  next_epoch=$(date -j -f "%Y-%m-%dT%H:%M:%S+08:00" "$next_allowed" +%s 2>/dev/null || date -d "$next_allowed" +%s 2>/dev/null || echo 0)

  # 超过最大恢复次数 → 标记 unrecoverable
  if [ "$consecutive" -ge "$max_resumes" ]; then
    echo "[resume] UNRECOVERABLE: $consecutive consecutive resumes (max: $max_resumes)"
    echo "[resume] Manual intervention required. Check $ralph_dir/.alerts"
    echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|unrecoverable|session|$consecutive resumes exceeded|$(date +%s)" >> "$ralph_dir/.alerts"

    # 更新 session 状态，防止 Guardian 再次尝试
    local state_file="$ralph_dir/session-state.json"
    if [ -f "$state_file" ]; then
      local tmp="${state_file}.tmp"
      jq '.session.status = "unrecoverable"' "$state_file" > "$tmp" 2>/dev/null && mv "$tmp" "$state_file"
    fi
    return 1
  fi

  # 未到允许时间 → 跳过
  if [ "$now_epoch" -lt "$next_epoch" ]; then
    local wait=$((next_epoch - now_epoch))
    echo "[resume] Backoff active: waiting ${wait}s before next resume attempt ($consecutive/$max_resumes)"
    return 1
  fi

  return 0
}

# 计算下次退避等待时间
update_backoff() {
  local ralph_dir="$1"
  local recovery_file="$ralph_dir/recovery-config.json"
  local consecutive="$2"

  # 退避序列: 0s, 300s, 900s, 1800s, 3600s → unrecoverable
  local wait_times=(0 300 900 1800 3600)
  local idx=$consecutive
  [ "$idx" -ge "${#wait_times[@]}" ] && idx=$((${#wait_times[@]} - 1))
  local wait=${wait_times[$idx]}
  local next_at
  next_at=$(date -u +"%Y-%m-%dT%H:%M:%S+08:00" -v+${wait}S 2>/dev/null || date -u +"%Y-%m-%dT%H:%M:%S+08:00" -d "+${wait} seconds" 2>/dev/null)

  local tmp="${recovery_file}.tmp"
  jq \
    --argjson c "$((consecutive + 1))" \
    --arg next "$next_at" \
    --arg now "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")" \
    '.resumeBackoff = {
      consecutiveResumes: $c,
      lastResumeAt: $now,
      nextAllowedAt: $next,
      maxConsecutiveResumes: 5
    }' "$recovery_file" > "$tmp" 2>/dev/null && mv "$tmp" "$recovery_file"
}
```

### 防护层 4: 假完成检测

**问题**：所有故事都被 skip 后 Ralph 输出 COMPLETE。

**方案**：在 `ralph.sh` 的 COMPLETE 处理中添加验证：

```bash
# 在 ralph.sh 的 COMPLETE 处理块中（grep COMPLETE 之后）：

# --- False-complete guard: verify real work was done ---
TOTAL=$(jq '.userStories | length' "$PRD_FILE" 2>/dev/null || echo "0")
SKIPPED=$(jq '[.userStories[] | select(.skipped == true)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
REAL_COMPLETED=$((TOTAL - SKIPPED - PENDING_STORIES))

if [ "$SKIPPED" -eq "$TOTAL" ]; then
  echo "CRITICAL: All $TOTAL stories were skipped — this is a false complete"
  state_mark_session_status "$STATE_FILE" "stopped_all_skipped"
  echo "$(date -u +"%Y-%m-%dT%H:%M:%S+08:00")|false_complete|all_stories_skipped|$SKIPPED/$TOTAL skipped|$(date +%s)" >> "$RALPH_RUNTIME_DIR/.alerts"
  rm -f "$HEARTBEAT_FILE"
  exit 1  # 非零退出，Guardian 不会尝试恢复
elif [ "$SKIPPED" -gt 0 ]; then
  echo "WARNING: $SKIPPED/$TOTAL stories were skipped. Only $REAL_COMPLETED completed with real work."
fi
```

### 防护层 5: Overseer 生命周期限制

**问题**：Overseer `while true` 永不过期。

**方案**：添加最大运行时间和心跳检查：

```bash
# 在 ralph-overseer.sh 的主循环开头添加：

OVERSEER_MAX_SECONDS=7200  # 2 小时最大运行时间
OVERSEER_START=${OVERSEER_START:-$(date +%s)}
NOW=$(date +%s)
ELAPSED=$((NOW - OVERSEER_START))

if [ "$ELAPSED" -ge "$OVERSEER_MAX_SECONDS" ]; then
  log "Overseer reached max lifetime (${ELAPSED}s / ${OVERSEER_MAX_SECONDS}s) — exiting"
  print_status
  rm -f "$ACTION_SIGNAL"
  exit 0
fi

# 同时检查 Ralph 是否还活着（防止 Ralph 退出后 overseer 空跑）
if ! tmux has-session -t "ralph-${PROJECT_NAME}" 2>/dev/null; then
  # Ralph session 没了，但等 60s 确认（可能是短暂重启）
  sleep 60
  if ! tmux has-session -t "ralph-${PROJECT_NAME}" 2>/dev/null; then
    log "Ralph session gone for 60s — overseer exiting"
    exit 0
  fi
fi
```

### 防护层 6: 启动预检（防无效启动）

**问题**：所有故事已完成但仍启动 Ralph，浪费一次 Claude 调用。

**方案**：在 `ralph.sh` 的主循环之前添加：

```bash
# 在 ralph.sh 的 "Starting Ralph" 输出之后，for 循环之前：

# --- Pre-flight: verify there's actually work to do ---
PENDING=$(jq '[.userStories[] | select(.passes == false)] | length' "$PRD_FILE" 2>/dev/null || echo "0")
if [ "$PENDING" -eq 0 ]; then
  echo "All stories already complete — no work to do. Exiting."
  state_mark_session_status "$STATE_FILE" "complete" 2>/dev/null || true
  rm -f "$HEARTBEAT_FILE"
  exit 0
fi
```

### 防护层 7: 恢复后进展验证

**问题**：Recovery 后 Ralph 重启，但不验证恢复是否有效。

**方案**：在 `ralph.sh` 启动时检测是否是从恢复中启动：

```bash
# 在 ralph.sh session 初始化之后添加：

# --- Post-recovery progress verification ---
if [ -f "$STATE_FILE" ]; then
  PREV_STATUS=$(jq -r '.session.status // ""' "$STATE_FILE" 2>/dev/null || echo "")
  if [ "$PREV_STATUS" = "recovering" ]; then
    echo "[post-recovery] Verifying recovery effectiveness..."

    # 检查是否在同一故事上已经连续失败 N 次
    CURRENT_STORY=$(jq -r '.currentStory.id // ""' "$STATE_FILE" 2>/dev/null || echo "")
    FAILURE_COUNT=$(jq --arg sid "$CURRENT_STORY" \
      '[.failureHistory[] | select(.storyId == $sid)] | length' "$STATE_FILE" 2>/dev/null || echo "0")

    if [ "$FAILURE_COUNT" -ge 4 ]; then
      echo "[post-recovery] Story $CURRENT_STORY has $FAILURE_COUNT failures — forcing skip"
      # 直接 skip 这个故事，不浪费新一轮迭代
      jq --arg sid "$CURRENT_STORY" '
        .userStories |= map(if .id == $sid then . + {skipped: true, skipReason: "Post-recovery: too many failures", passes: true} else . end)
      ' "$PRD_FILE" > "${PRD_FILE}.tmp" && mv "${PRD_FILE}.tmp" "$PRD_FILE"
    fi
  fi
fi
```

---

## 完整防护矩阵

| 场景 | 检测层 | 触发条件 | 动作 |
|------|-------|---------|------|
| **快速空转** | Layer 0: idle 检测 | 3 次 < 60s 迭代 | Recovery |
| **慢速空转** | Layer 0: git diff | 5 次零变更迭代 | 终止 + 标记 empty_run |
| **故事耗尽预算** | Layer 0: 故事预算 | 单故事 > 40% 总迭代 | 自动 skip 该故事 |
| **连续超时** | Layer 0: timeout | 3 次连续超时 | 终止（exit 1） |
| **全部被 skip** | Layer 0: 假完成 | COMPLETE 时 skip_count == total | 终止（exit 1），不恢复 |
| **Recovery 循环** | Layer 2: 退避 | 5 次连续恢复 | 标记 unrecoverable |
| **Overseer 永驻** | Layer 1: 生命周期 | 运行 > 2h 或 Ralph 已死 | Overseer 自动退出 |
| **无效启动** | Layer 0: 预检 | 无 pending stories | 直接退出 |
| **恢复无效** | Layer 0: 后验证 | 恢复后同故事失败 ≥ 4 次 | 直接 skip |
| **Session 死亡** | Layer 3: Guardian | tmux dead + status=running | 指数退避重启 |

---

## 不引入的复杂度

- **不使用 systemd/launchd**：已有 heartbeat 调度器，不需要额外守护进程管理器
- **不重写 overseer**：overseer 在 session 内的实时检测职责不变，只补充 session 外的 Guardian
- **不改变 Ralph 主循环逻辑**：通过 trap 和双写补充，不修改迭代逻辑
- **不引入外部依赖**：纯 bash + jq + tmux，与现有栈一致
