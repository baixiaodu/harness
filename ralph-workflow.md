# Ralph 工作流完整流程图

## 一、启动阶段

```mermaid
flowchart TD
    A["ralph.sh 启动"] --> B["解析参数: --tool, --manifest, --phase, max_iterations"]
    B --> C{"manifest 模式?"}
    C -->|是| D["exec ralph-phases.sh"]
    C -->|否| E["resolve 目录<br/>RALPH_TEMPLATES_DIR + RALPH_RUNTIME_DIR"]
    E --> F["Pre-flight checks<br/>(Python IPC: preflight_run)"]
    F --> G{"preflight OK?"}
    G -->|否| H["输出失败原因 → exit 1"]
    G -->|是| I["导出 PROJECT_DIR, WORKSPACE_ROOT"]
    I --> J["统计故事: completed/pending"]
    J --> K["PID 文件检查"]
    K --> L{"PID 文件存在?"}
    L -->|是, 进程存活| M["ABORT: 已有实例运行 → exit 1"]
    L -->|是, 进程已死| N["清理旧 PID"]
    L -->|否| O["写入新 PID 文件"]
    N --> O
    O --> P{"session-state.json 存在?"}
    P -->|否| Q["state_init → status=ready"]
    P -->|是| R{"现有 status?"}
    R -->|running / recovering| S["恢复已有 session<br/>保留当前状态"]
    R -->|其他| T["state_init 新 session<br/>保留 phase context"]
    Q --> U["Post-recovery 验证<br/>(iteration_check_post_recovery)"]
    S --> U
    T --> U
    U --> V{"recovering → running"}
    V --> W["Heartbeat 检查 + 存档"]
    W --> X{"pending stories == 0?"}
    X -->|是| Y["mark_session_status(complete) → exit 0"]
    X -->|否| Z["计算 Story 迭代预算<br/>熵调整 + 约束衰减"]
    Z --> AA["Dashboard auto-start"]
    AA --> AB["插件 pipeline 初始化<br/>sandbox_setup"]
    AB --> MAIN["进入主循环"]
```

## 二、主循环（每次迭代）

```mermaid
flowchart TD
    LOOP_START["for i in 1..MAX_ITERATIONS"] --> PAUSE_CHECK["内存压力检查<br/>(iteration_check_pause)"]
    PAUSE_CHECK --> PAUSE_HALT{"should_halt?"}
    PAUSE_HALT -->|是| HALT_EXIT["stopped_memory_starvation → exit 1"]
    PAUSE_HALT -->|否| PAUSE_ACT{"should_pause?"}
    PAUSE_ACT -->|是| PAUSE_SLEEP["写 .pause → sleep 30 → continue"]
    PAUSE_ACT -->|否| CLEAR_PAUSE{"有 .pause 文件?"}
    CLEAR_PAUSE -->|是| RESUME_MSG["清除 .pause, 重置计数器"]
    CLEAR_PAUSE -->|否| SELF_HEAL["Self-heal 预检<br/>(state_self_heal)"]
    RESUME_MSG --> SELF_HEAL

    SELF_HEAL --> LIFECYCLE{"读取 .lifecycle 信号?"}
    LIFECYCLE -->|PAUSE_USER| LC_PAUSE["handle_lifecycle_pause_user<br/>status → paused_by_user<br/>轮询等待 RESUME/STOP"]
    LIFECYCLE -->|RESUME| LC_RESUME["handle_lifecycle_resume<br/>status → running"]
    LIFECYCLE -->|STOP_GRACEFUL| LC_STOP["handle_lifecycle_stop_graceful<br/>快照 → status → stopped_graceful → exit 0"]
    LIFECYCLE -->|RETRY_STORY| LC_RETRY["handle_lifecycle_retry_story<br/>恢复 pre-story stash → 重试"]
    LIFECYCLE -->|ROLLBACK_STORY| LC_ROLL["handle_lifecycle_rollback<br/>恢复 stash → 标记 pending → 下一个"]
    LIFECYCLE -->|RESET| LC_RESET["handle_lifecycle_reset<br/>清空 state → git checkout → exit 0"]
    LIFECYCLE -->|无信号| CONCURRENCY["并发检查<br/>(check_concurrency)"]

    LC_PAUSE --> CONCURRENCY
    LC_RESUME --> CONCURRENCY
    LC_RETRY --> CONCURRENCY
    LC_ROLL --> CONCURRENCY

    CONCURRENCY --> CONC_HIGH{"claude 进程 >= 阈值?"}
    CONC_HIGH -->|是| CONC_SLEEP["sleep 60 → 重新检查"]
    CONC_SLEEP --> CONC_STILL{"仍然过多?"}
    CONC_STILL -->|是| CONC_SKIP["continue"]
    CONC_STILL -->|否| GET_STORY
    CONC_HIGH -->|否| GET_STORY["获取当前 Story<br/>PRD 中第一个 pass=false"]

    GET_STORY --> PRE_SNAP{"新 story?<br/>(!= LAST_SNAPSHOTTED_STORY)"}
    PRE_SNAP -->|是| DO_SNAP["state_snapshot_pre_story<br/>git stash pre-story"]
    PRE_SNAP -->|否| TIMEOUT_RESOLVE["Timeout 解析<br/>(iteration_resolve_timeout)"]
    DO_SNAP --> TIMEOUT_RESOLVE

    TIMEOUT_RESOLVE --> ORDER_CHECK["工作流守卫: Story 顺序验证"]
    ORDER_CHECK --> ORDER_OK{"ok?"}
    ORDER_OK -->|否| ORDER_FAIL["needs_review → exit 1"]
    ORDER_OK -->|是| RISK["风险评估<br/>(overseer_predict_story_risk)"]
    RISK --> VIABILITY["可行性门禁<br/>(viability_gate)"]
    VIABILITY --> VIA_RC{"返回值?"}
    VIA_RC -->|1=abort| VIA_ABORT["sleep → continue"]
    VIA_RC -->|2=skip| VIA_SKIP["continue"]
    VIA_RC -->|0=ok| APPROVAL{"ENABLE_STORY_APPROVAL?"}

    APPROVAL -->|是| REQ_APPROVAL["request_story_approval"]
    REQ_APPROVAL --> APP_OK{"批准?"}
    APP_OK -->|否| SKIP_STORY["signal_skip_story → continue"]
    APP_OK -->|是| OVERSEER_SIG
    APPROVAL -->|否| OVERSEER_SIG{"Overseer skip 信号?"}

    OVERSEER_SIG -->|SKIP_STORY| OV_SKIP["signal_skip_story → continue"]
    OVERSEER_SIG -->|TIMEOUT_OVERRIDE| OV_TIMEOUT["更新超时"]
    OVERSEER_SIG -->|无| SKIP_GUARD{"当前 story 已 skip?"}
    OV_TIMEOUT --> SKIP_GUARD

    SKIP_GUARD -->|是| ADVANCE["推进到下一个 story → continue"]
    SKIP_GUARD -->|否| RUN["▶ run_tool_iteration<br/>执行 Claude/Amp"]

    RUN --> AUDIT["审计工具调用<br/>(audit_tools)"]
    AUDIT --> HANDOFF{"检测到 handoff?"}
    HANDOFF -->|是| APPLY_HANDOFF["切换 agent"]
    HANDOFF -->|否| OVERSEER_RUN["Overseer 运行检查<br/>(stuck/memory/timeout)"]
    APPLY_HANDOFF --> OVERSEER_RUN

    OVERSEER_RUN --> IDLE["handle_idle_loop"]
    IDLE --> COMPLETION["check_completion"]
    COMPLETION --> EXIT_ANALYSIS{"EXIT_CODE?"}

    EXIT_ANALYSIS -->|124 timeout| HANDLE_TIMEOUT["handle_timeout<br/>诊断转储 + 恢复"]
    EXIT_ANALYSIS -->|非0 crash| HANDLE_CRASH["handle_crash<br/>诊断转储 + 恢复"]
    EXIT_ANALYSIS -->|0 success| HANDLE_SUCCESS["重置计数器<br/>记录恢复结果"]
    HANDLE_TIMEOUT --> POST_SIGNAL
    HANDLE_CRASH --> POST_SIGNAL
    HANDLE_SUCCESS --> POST_SIGNAL

    POST_SIGNAL{"Overseer 后置信号?"} -->|SKIP_STORY| POST_SKIP["signal_skip_story → 推进"]
    POST_SIGNAL -->|无| PRD_CHECK["PRD 完整性验证<br/>(workflow_validate_prd)"]

    POST_SKIP --> PRD_CHECK
    PRD_CHECK --> PRD_OK{"ok?"}
    PRD_OK -->|否| PRD_FAIL["needs_review → exit 1"]
    PRD_OK -->|是| STATE_UPDATE["state_update_iteration<br/>写迭代状态"]

    STATE_UPDATE --> CONTEXT["持久化迭代上下文<br/>(append_context)"]
    CONTEXT --> ENTROPY["更新跨 Story 熵状态"]
    ENTROPY --> AUTO_COMMIT{"有新完成的 story?"}

    AUTO_COMMIT -->|是| QUALITY_GATE["质量门禁<br/>(quality_check)"]
    QUALITY_GATE --> QG_OK{"通过?"}
    QG_OK -->|否| ROLLBACK_PASS["回滚 story pass=false → continue"]
    QG_OK -->|是| LAYER_CHECK["层合规检查<br/>(layer_check)"]
    LAYER_CHECK --> LC_OK{"clean?"}
    LC_OK -->|否| ROLLBACK_LAYER["回滚 story → continue"]
    LC_OK -->|是| COMMIT_APPROVAL{"ENABLE_COMMIT_APPROVAL?"}
    COMMIT_APPROVAL -->|是, 被拒| STASH_ROLLBACK["stash + 回滚 → continue"]
    COMMIT_APPROVAL -->|否/通过| GIT_COMMIT["git_auto_commit"]
    GIT_COMMIT --> COMMIT_OK{"committed?"}
    COMMIT_OK -->|是| DISCARD_SNAP["丢弃 pre-story snapshot<br/>wiki 健康检查"]
    COMMIT_OK -->|否, 无变更| ROLLBACK_NOCHANGE["回滚 pass=false"]
    AUTO_COMMIT -->|否| NO_CHANGE_CHECK["handle_no_changes"]
    DISCARD_SNAP --> NO_CHANGE_CHECK
    ROLLBACK_NOCHANGE --> NO_CHANGE_CHECK

    NO_CHANGE_CHECK --> SNAPSHOT["工作树快照<br/>(state_snapshot_working_tree)"]
    SNAPSHOT --> VERIFY["self_heal_state 验证"]
    VERIFY --> SLEEP["sleep 2"]
    SLEEP --> LOOP_END{"i < MAX_ITERATIONS?"}
    LOOP_END -->|是| LOOP_START
    LOOP_END -->|否| MAX_EXIT["归档 → exit 1"]
```

## 三、会话状态机

```mermaid
stateDiagram-v2
    [*] --> ready : state_init()

    ready --> running : wake_up_session() / start

    running --> complete : 所有 story 完成
    running --> recovering : timeout / crash (update_iteration)
    running --> stopped : exit_code=1
    running --> stopped_max_iterations : 达到最大迭代数
    running --> stopped_all_skipped : 所有故事被跳过
    running --> stopped_empty_run : 无故事可执行
    running --> stopped_memory_starvation : 内存耗尽
    running --> stopped_death_loop : 连续相同错误
    running --> timed_out : cleanup_on_exit (exit=124)
    running --> crashed : cleanup_on_exit (未处理异常)
    running --> needs_review : skip_story / PRD违规
    running --> paused_by_user : .lifecycle PAUSE_USER
    running --> stopped_graceful : .lifecycle STOP_GRACEFUL

    recovering --> running : 恢复成功
    recovering --> complete : 全部完成
    recovering --> needs_review : 需审查
    recovering --> stopped_max_iterations : 达到上限
    recovering --> stopped : 手动停止
    recovering --> paused_by_user : 用户暂停
    recovering --> stopped_graceful : 优雅停止

    paused_by_user --> running : .lifecycle RESUME
    paused_by_user --> stopped_graceful : .lifecycle STOP_GRACEFUL
    paused_by_user --> unrecoverable : 无法恢复的错误

    complete --> [*]
    stopped --> [*]
    stopped_max_iterations --> [*]
    stopped_all_skipped --> [*]
    stopped_empty_run --> [*]
    stopped_memory_starvation --> [*]
    stopped_death_loop --> [*]
    timed_out --> [*]
    crashed --> [*]
    needs_review --> [*]
    stopped_graceful --> [*]
    unrecoverable --> [*]

    note right of ready : 初始状态，等待启动
    note right of paused_by_user : 用户暂停，可恢复
    note right of stopped_graceful : 优雅停止，可通过 /start 恢复
```

## 四、Cleanup on Exit（trap EXIT）

```mermaid
flowchart TD
    TRAP["trap cleanup_on_exit<br/>EXIT SIGTERM SIGINT"] --> TEARDOWN["sandbox_teardown"]
    TEARDOWN --> SESSION_END["plugins_event session_end"]
    SESSION_END --> CRYSTALLIZE["crystallize_batch 错误模式"]
    CRYSTALLIZE --> KILL_CHILDREN["_cleanup_children"]
    KILL_CHILDREN --> STATE_FILE{"state file 存在?"}
    STATE_FILE -->|否| CLEAN_FILES["rm PID + heartbeat"]
    STATE_FILE -->|是| CHECK_STATUS{"当前 status?"}
    CHECK_STATUS -->|running/recovering<br/>paused_by_user/ready| WRITE_STATUS["写终态:<br/>exit=0 → complete<br/>exit=124 → timed_out<br/>exit=1 → stopped<br/>other → crashed"]
    CHECK_STATUS -->|终态| SKIP["跳过 — 不覆盖"]
    WRITE_STATUS --> CLEAN_FILES
    SKIP --> CLEAN_FILES
    CLEAN_FILES --> DONE["进程退出"]
```

## 五、Lifecycle 控制信号流

```mermaid
flowchart LR
    subgraph 信号源
        CLI["harness CLI<br/>(lifecycle.py)"]
        DASHBOARD["Dashboard API<br/>(dashboard.py)"]
    end

    subgraph 信号文件
        SIGFILE[".lifecycle 文件<br/>RALPH_RUNTIME_DIR/state/"]
    end

    subgraph 主循环处理
        READ["_ralph_read_signal<br/>原子读取+清除"]
        DISPATCH{"COMMAND 路由"}
    end

    subgraph 处理函数
        P["PAUSE_USER<br/>→ paused_by_user<br/>轮询等待"]
        R["RESUME<br/>→ running<br/>继续循环"]
        SG["STOP_GRACEFUL<br/>→ stopped_graceful<br/>快照+退出"]
        RT["RETRY_STORY<br/>→ 恢复pre-story stash<br/>重试当前story"]
        RB["ROLLBACK_STORY<br/>→ 恢复stash<br/>标记pending→下一个"]
        RS["RESET<br/>→ 清空state<br/>git checkout → exit"]
    end

    CLI --> SIGFILE
    DASHBOARD --> SIGFILE
    SIGFILE --> READ
    READ --> DISPATCH
    DISPATCH --> P
    DISPATCH --> R
    DISPATCH --> SG
    DISPATCH --> RT
    DISPATCH --> RB
    DISPATCH --> RS
```

## 六、关键决策点总结

| 阶段 | 检查点 | 失败处理 |
|------|--------|---------|
| 启动 | Preflight | exit 1 |
| 启动 | PID 冲突 | exit 1 |
| 启动 | pending=0 | complete → exit 0 |
| 每轮迭代 | 内存压力 | 暂停/停止 |
| 每轮迭代 | Self-heal | 自动修复 |
| 每轮迭代 | Lifecycle 信号 | 暂停/恢复/停止/重试/回滚/重置 |
| 每轮迭代 | 并发 Claude 进程 | sleep+重试/skip |
| Story 开始 | 顺序验证 | needs_review → exit 1 |
| Story 开始 | 可行性门禁 | abort/skip |
| Story 开始 | 人工审批(可选) | skip story |
| Story 开始 | Overseer skip 信号 | skip story |
| 执行后 | Timeout | 诊断+恢复+自动重试 |
| 执行后 | Crash | 诊断+恢复+自动重试 |
| 执行后 | Idle loop | skip story |
| 执行后 | PRD 完整性 | needs_review → exit 1 |
| 提交前 | 质量门禁 | 回滚 pass=false |
| 提交前 | 层合规 | 回滚 pass=false |
| 提交前 | 无代码变更 | 回滚 pass=false |
| 退出 | cleanup_on_exit | 写终态 |
