---
title: "Harness CLI Commands & Workspace"
description: "harness CLI commands (init/new/sync/run) and workspace directory structure"
type: concept
tags: [harness, cli, init, new, workspace, structure]
sources: []
created: 2026-04-28
updated: 2026-04-28
related: [ralph-engine.md]
---

# Harness CLI Commands & Workspace

## Commands

### harness init [path]
Initialize workspace from built-in template. Creates .ralph/, .claude/, wiki/ (sources/ + pages/), IDENTITY.md. Merge mode by default, --force to overwrite.

### harness new <name> [--template]
Create project in projects/<name>/. Scaffold mode (default) or --template nestjs-vue for full stack. Creates IDENTITY.md, MEMORY.md, runtime state dir (.ralph/projects/<name>/), wiki/ dirs, git init.

### harness sync [project]
Sync .ralph/ scripts from workspace root to project. Copies scripts + lib/, verifies executable, creates shared phases/ symlink.

### harness run <name> [max-iterations]
Start Ralph loop in tmux. Each iteration: assemble prompt → claude --print → parse → update state.

### harness doctor
Check workspace dependencies and configuration.

## Key Directory Structure

- `.ralph/` — Ralph engine (scripts, lib/, prompts/, constraints.yaml)
- `.claude/` — Claude Code config (rules/, skills/)
- `wiki/` — Project domain knowledge (sources/, pages/, index.md, log.md)
- `projects/<name>/` — Each project is independent git repo
- `.ralph/projects/<name>/` — Per-project runtime state (state/, diagnostics/, logs/)

## Implement Skill Pipeline

12-step pipeline: bootstrap → resolve project → auto-repair → ready-state → sync → guards → pick item → PRD → critic → launch → pre-flight wiki-lint → monitoring.

## See Also

- [Ralph Engine Architecture](ralph-engine.md) — prompt assembly and agent loop
