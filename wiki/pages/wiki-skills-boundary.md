---
title: "Wiki Skills & Memory Boundary"
description: "Three wiki skills (ingest/lint/query) and their strict separation from MEMORY.md operational experience"
type: concept
tags: [wiki, memory, boundary, ingest, lint, query]
sources: [harness/data/workspace/.ralph/lib/wiki_context.py, harness/data/workspace/.ralph/lib/prompt_assembly.py]
created: 2026-04-28
updated: 2026-05-08
related: [ralph-engine.md]
---

# Wiki Skills & Memory Boundary

## Wiki vs Memory (CRITICAL boundary)

| What | Where | Written by |
|------|-------|-----------|
| Architecture decisions | progress.txt `DECISION:` lines | coding agent |
| Codebase patterns | progress.txt `## Codebase Patterns` | coding agent |
| Durable non-obvious findings | MEMORY.md | coding agent / user |
| Domain entities (people, tools) | wiki/pages/*.md (entity) | /wiki-ingest |
| Domain concepts (frameworks) | wiki/pages/*.md (concept) | /wiki-ingest |
| Cross-page synthesis insights | wiki/pages/*.md (synthesis) | /wiki-query file-back |
| Wiki operation logs | wiki/log.md | all wiki skills |

**Wiki skills must NOT write to MEMORY.md or ~/.claude/memory/today.md.**

## Three Wiki Skills

### /wiki-ingest
Input: `wiki/sources/` → Output: `wiki/pages/*.md` + `wiki/index.md` + `wiki/log.md`
Process: parse source → extract entities/concepts → dedup guard → create/update pages → update index

### /wiki-query
Input: question → Output: cited answer + optional synthesis page
Process: match index → read pages → synthesize → file-back if 3+ pages AND novel AND durable
Knowledge compound interest: synthesis pages are indexed for future queries.

### /wiki-lint
Input: wiki/ → Output: 9-check report (audit) or fixes (fix)
Auto-fix: checks 0,1,2,4,6. Incremental mode via wiki/log.md baseline. Log rotation at 200 entries.

## Two Wiki Scopes

| Scope | Location | Content | Managed by |
|-------|----------|---------|-----------|
| Harness | `<harness-root>/wiki/` | harness architecture, iteration records, feature inventory | harness developers |
| Project | `<workspace>/wiki/` | user project domain knowledge | /wiki-ingest, /wiki-query |

/wiki-query searches both scopes by default. Use `--harness` or `--project` to restrict.

## Wiki in Ralph Lifecycle

| Trigger | Action | Blocking? |
|---------|--------|-----------|
| /implement step 9 | wiki-lint.sh pre-flight | No |
| ralph.sh post-commit | wiki-lint.sh | No |
| US-FINAL | wiki-lint.sh | No |
| Every prompt (pos 7) | Wiki hint (~50 tokens) | N/A |
| wa-check-wiki constraint | "Run /wiki-query before decisions" | Warn |

## See Also

- [Ralph Engine Architecture](ralph-engine.md) — prompt assembly and state files
