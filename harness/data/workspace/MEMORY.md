# MEMORY.md — Long-Term Memory

<!--
  Curated, durable memories across sessions. Read at session start.
  Daily logs: memory/YYYY-MM-DD.md (append-only).
  Distill daily logs here during heartbeats.
-->

## Lessons Learned

### Ralph 工作流

#### eslint-10-flat-config
- **date**: 2026-04-12
- **category**: ci-toolchain
- **content**: ESLint 10 默认 flat config 但项目用 `.eslintrc.*`。CI 脚本必须设 `ESLINT_USE_FLAT_CONFIG=false`，否则 eslint 静默忽略配置文件。
- **apply**: 所有涉及 ESLint 的 CI 脚本、Dockerfile、Makefile 中都要检查此标志。

#### frontend-lint-directory
- **date**: 2026-04-12
- **category**: ci-toolchain
- **content**: `eslint .` 扫描整个项目根目录（dist/、node_modules/、生成文件）导致 30+ 分钟挂起。必须限定为 `eslint src/` 并在 ignorePatterns 排除 node_modules/ 和 dist/。
- **apply**: 新建前端项目或修改 lint 脚本时，始终 scope 到 `src/`。

#### design-reference-protocol
- **date**: 2026-04-12
- **category**: ralph
- **content**: Ralph 自报 "passes: true" ≠ 视觉一致。根因：PRD 没有设计参考映射，Ralph 只看 typecheck/lint。
- **apply**: PRD skill 强制 Design Reference 章节 + US-000 设计提取；Ralph CLAUDE.md 注入 Visual Fidelity Checklist；每个 UI story 必须引用具体 Axure HTML 文件并逐字匹配文本内容。

#### task-interruption-detection
- **date**: 2026-04-12
- **category**: ralph
- **content**: `|| true` 吞掉所有退出码（崩溃/OOM/网络错误）。gtimeout 124 无法区分。
- **apply**: 捕获 exit code（124=超时, 其他=崩溃），pre-flight 检查（磁盘≥500MB、内存、JSON校验），心跳监控，连续 3 次超时停止。默认超时 600s。

#### archive-path-format
- **date**: 2026-04-08
- **category**: ralph
- **content**: ralph.sh 只在分支切换时归档，完成后不归档。
- **apply**: COMPLETE 信号和 max-iteration 退出都归档。路径 `.ralph/archives/YYYY-MM-DD/<feature>/` 日期和功能名分开。

#### ralph-zero-commit-root-cause
- **date**: 2026-04-13
- **category**: ralph
- **content**: Ralph 15 轮迭代 0 提交，根因有两个：(1) `projects/.ralph/CLAUDE.md` 使用 `$PROJECT_NAME` shell 变量但 Ralph 运行在 `--print` 模式下不会展开，导致 Ralph 不知道实际项目目录；(2) `ralph.sh` 的 WORKSPACE_ROOT 是 `workspace/` 但 CLAUDE.md 指令说在项目目录工作，目录不一致。结果：Ralph 没有写入任何文件。
- **apply**: (1) implement skill 复制脚本后必须注入实际 PROJECT_NAME 和绝对路径到 CLAUDE.md 顶部；(2) ralph.sh 启动时自动检测项目目录并 cd 进去；(3) ralph.sh 的 claude prompt  prepend 项目上下文。基础设施阶段迭代数从 15 提升到 25（需要 npm install）。

## Triage History

<!-- Populated by /implement and /merge-completed skills. -->
