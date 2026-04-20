# 本地 Git 工作流参考

> 完全移除 GitHub 依赖的纯本地开发工作流

## 核心变更对照表

| 原 GitHub 工作流 | 新本地 Git 工作流 |
|-----------------|------------------|
| GitHub Issues | `projects/$PROJECT_NAME/tasks/` 目录 + Markdown 任务卡 |
| GitHub PRs | `MERGE_REQUEST.md` + feature branch |
| GitHub Actions CI | `./scripts/ci-local.sh` |
| Pinned Roadmap Issue | `ROADMAP.md` 文件 |
| `gh issue create` | 创建任务卡文件 |
| `gh pr create --draft` | 创建 `MERGE_REQUEST.md` |
| `gh run watch` 轮询 CI | `./scripts/ci-local.sh` 一键检查 |

---

## 目录结构

```
workspace/
├── projects/$PROJECT_NAME/
│   ├── tasks/
│   │   ├── _backlog/           # 待办任务
│   │   │   ├── TEMPLATE.md     # 任务卡模板
│   │   │   └── 001-*.md        # 具体任务
│   │   ├── _in-progress/       # 进行中（有对应 branch）
│   │   └── _done/              # 已完成（branch 已 merge）
├── scripts/
│   └── ci-local.sh         # 本地 CI 检查脚本
├── ROADMAP.md              # 产品路线图
├── MERGE_REQUEST.md        # Merge Request 文档（每个 feature branch 创建）
└── .claude/skills/
    ├── implement/          # 已改造为本地工作流
    ├── ci-status/          # 已改造为本地 CI
    └── issue-triage/       # 已改造为本地任务分类
```

---

## 任务卡格式

```markdown
---
id: 001
title: 添加用户认证系统
priority: high        # critical | high | medium | low
category: feature     # feature | bug | task | refactor
status: pending       # pending | in-progress | review | done
branch: feat/001-user-auth
created: 2026-04-11
---

## 描述
As a [user], I want [feature] so that [benefit].

## 验收标准
- [ ] 验收标准 1
- [ ] 验收标准 2
- [ ] typecheck 通过
- [ ] 测试通过

## 路线图上下文
- Rank: N
- Category: <category>
- Signal: <信号来源>
```

---

## Branch 命名规范

```bash
feat/<id>-<shortdesc>    # 新功能 (feat/001-user-auth)
fix/<id>-<shortdesc>     # Bug 修复 (fix/042-login-bug)
refactor/<area>-<desc>   # 重构 (refactor/auth-module)
chore/<desc>             # 杂务 (chore/update-deps)
```

---

## 工作流程

### 1. 任务发现

```bash
# 查看待办任务
ls -1 projects/$PROJECT_NAME/tasks/_backlog/*.md

# 查看进行中任务
ls -1 projects/$PROJECT_NAME/tasks/_in-progress/*.md
```

### 2. 启动实现

```bash
# /implement 技能会自动：
# 1. 读取 ROADMAP.md 选择最高优先级任务
# 2. 检查 guard（无 Ralph 会话、无未合并 branch）
# 3. 创建任务卡（如不存在）
# 4. 生成 PRD → 转换为 prd.json
# 5. Critic 审查 PRD
# 6. 注入 US-FINAL + 启动 Ralph (tmux)
```

### 3. Ralph 循环

Ralph 在 tmux 中运行，每个 iteration 完成一个 user story：
- 实现功能
- 运行质量检查（lint, format, typecheck, test）
- commit
- 更新 `.ralph/prd.json` 中的 `passes: true`

### 4. 完成与 Merge 准备

Ralph 完成所有 stories 后（US-FINAL）：
1. 归档 `.ralph/prd.json` 和 `progress.txt` 到 `.ralph/archives/`
2. 创建 feature branch: `git checkout -b feat/<id>-<shortdesc>`
3. 创建 `MERGE_REQUEST.md`
4. 移动任务卡：`projects/$PROJECT_NAME/tasks/_backlog/` → `projects/$PROJECT_NAME/tasks/_in-progress/`
5. 运行 `./scripts/ci-local.sh`

### 5. Merge 到主分支

```bash
# 切换到主分支
git checkout agent/nestjs-vue

# Merge feature branch
git merge --no-ff feat/<id>-<shortdesc>

# 移动任务卡到完成
mv projects/$PROJECT_NAME/tasks/_in-progress/<id>-*.md projects/$PROJECT_NAME/tasks/_done/

# 清理 branch
git branch -d feat/<id>-<shortdesc>
```

---

## CI 检查脚本

### 运行方式

```bash
./scripts/ci-local.sh
```

### 检查步骤

| Step | 命令 | 说明 |
|------|------|------|
| 1 | `npm run lint` | ESLint 规则检查 |
| 2 | `npm run format:check` | Prettier 格式检查 |
| 3 | `npm run type-check` | TypeScript 编译检查 |
| 4 | `npx prisma generate` | Prisma client 生成 |
| 5 | `npm run build` | 完整构建 |
| 6 | `npm test` | 测试套件 |

### 日志文件

| 文件 | 内容 |
|------|------|
| `/tmp/ci-lint.log` | ESLint 输出 |
| `/tmp/ci-format.log` | Prettier 检查输出 |
| `/tmp/ci-typecheck.log` | TypeScript 错误 |
| `/tmp/ci-prisma.log` | Prisma 生成输出 |
| `/tmp/ci-build.log` | 构建错误 |
| `/tmp/ci-test.log` | 测试失败详情 |

---

## MERGE_REQUEST.md 格式

```markdown
# Merge Request

**Closes:** `projects/$PROJECT_NAME/tasks/_backlog/001-user-auth.md`

## Branch
- `feat/001-user-auth` → `agent/nestjs-vue`

## What
<!-- 所有 stories 的变更摘要 -->

## Why
<!-- 动机和信号来源 -->

**Signal:** 

## How
<!-- 实现方法和架构决策 -->

## Manual Review Steps
<!-- 人工验证步骤 -->

1. 
2. 
3. 

## Quality Checklist
- [ ] Lint passed
- [ ] Format passed
- [ ] Typecheck passed
- [ ] Prisma generate passed
- [ ] Build passed
- [ ] Tests passed
- [ ] CI local passed

## Roadmap Context
- **Rank:** N
- **Category:** <category>
- **Signal:** <signal source>
```

---

## 常用命令

```bash
# 查看待办任务
ls -1 projects/$PROJECT_NAME/tasks/_backlog/*.md

# 查看 feature branches
git branch --list 'feat/*'

# 检查未合并的 branches
for branch in $(git branch --list 'feat/*' --format='%(refname:short)'); do
  git branch -a --contains "$branch" | grep -q 'agent/nestjs-vue$' || echo "$branch"
done

# 运行本地 CI
./scripts/ci-local.sh

# 快速质量检查（单个项目）
cd projects/nestjs-vue
npm run lint --fix
npm run format
npm run type-check
```

---

## 技能改造清单

| 技能 | 状态 | 变更 |
|------|------|------|
| `/implement` | ✅ 已改造 | GitHub PR → MERGE_REQUEST.md + 本地 CI |
| `/ci-status` | ✅ 已改造 | GitHub Actions 轮询 → `./scripts/ci-local.sh` |
| `/issue-triage` | ✅ 已改造 | GitHub Issues → `projects/$PROJECT_NAME/tasks/_backlog/` |
| `/backlog-rank` | 待改造 | GitHub API → 读取 `ROADMAP.md` |
| `/strategic-proposal` | 待改造 | GitHub Issue → `ROADMAP.md` |

---

## 迁移注意事项

1. **历史数据**：已有的 GitHub Issues/PRs 保持不变，新项目使用本地工作流
2. **逐步迁移**：可以先在新任务上试用本地工作流，再全面切换
3. **备份**：定期备份 `projects/$PROJECT_NAME/tasks/` 目录和 `ROADMAP.md`
4. **CI 集成**：如需与 GitHub Actions 并行，可同时保留两种 CI 检查
