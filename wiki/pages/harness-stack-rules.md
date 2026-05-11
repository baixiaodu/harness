---
title: "Harness Stack Rules"
description: "harness workspace 模板中 .claude/rules/ 下所有技术栈 prompt_rules 的精简汇总。直接替代读取 8 个原始 rules 文件，减少 planning token 消耗。"
type: concept
tags: [harness, rules, stack, typescript, vue, python, go, git, testing, prompt-rules]
sources: [harness/data/workspace/.claude/rules/stack.md, harness/data/workspace/.claude/rules/vue.md, harness/data/workspace/.claude/rules/python.md, harness/data/workspace/.claude/rules/go.md, harness/data/workspace/.claude/rules/git.md, harness/data/workspace/.claude/rules/testing.md, harness/data/workspace/.claude/rules/skill-triggers.md]
created: 2026-05-11
updated: 2026-05-11
related: [harness-project-structure.md]
---

# Stack Rules (Prompt Injection)

Run `npm run lint && npm run format:check && npm run type-check` before marking passes:true.
Strict mode — no `any`, no `@ts-ignore`, no `@ts-expect-error` without justification.
All exports typed explicitly — no inferred return types on public functions.
Files: kebab-case; Components: PascalCase; Utilities: camelCase.
NestJS: one module per feature domain; controllers thin, logic in services.
DTOs: class-validator + class-transformer, enable whitelist + forbidNonWhitelisted.
Config: @nestjs/config + ConfigService, never process.env directly.
Error handling: exception filters, custom HttpException subclasses.
API docs: @nestjs/swagger decorators (@ApiTags, @ApiOperation, @ApiResponse).
Next.js API routes: named exports GET/POST/PUT/PATCH/DELETE, Zod validation, thin handlers.
Prisma: schema-first, one migration per logical change, transactions for multi-write.
Vue 3: `<script setup lang="ts">` with defineProps/defineEmits.
UI stories require Browser QA (screenshot + side-by-side design comparison).
data-testid naming: `{component}-{element}-{action}`.
Scoped styles; CSS variables for theming; BEM for custom classes.
Ant Design Vue v4+ import-on-demand; Pinia for state; Axios with interceptors.
Python: type hints on all public function signatures.
Run pytest and mypy/ruff before marking passes:true.
One test file per logical change; descriptive test names.
Go: go fmt, go vet before any commit.
go test ./... before marking passes:true.
Never swallow errors; return wrapped errors.
Protected branches: main, development — no direct commits.
Commit format: `<type>(#<issue>): <description>`.
Types: feat, fix, refactor, docs, test, chore, ci, perf, task, audit, skill.
Keep commits small and focused — one logical change per commit.
Never skip pre-commit hooks (`--no-verify`).
All new code MUST include tests.
Backend: test business logic in services (Jest + Supertest), mock external deps only.
Frontend: test user behavior not implementation (Vitest + Vue Test Utils).
Coverage: Backend ≥80% statements/75% branches/85% functions/80% lines. Frontend ≥75%/≥70%/≥80%/≥75%.
