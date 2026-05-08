---
title: "Harness CLI Commands & Workspace"
description: "harness CLI commands (init/new/sync/run) and workspace directory structure"
type: concept
tags: [harness, cli, init, new, workspace, structure]
sources: [harness/cli.py, harness/data/workspace/.ralph/lib/cli.py]
created: 2026-04-28
updated: 2026-05-08
related: [ralph-engine.md]
---

# Harness CLI Commands & Workspace

## Commands

### harness init [path]
Initialize workspace from built-in template. Creates .ralph/, .claude/, wiki/ (sources/ + pages/), IDENTITY.md. Merge mode by default, --force to overwrite.

### harness new <name>
Create project in projects/<name>/. Scaffold mode: creates .gitignore, README.md, initializes git. Creates IDENTITY.md, MEMORY.md, runtime state dir (.ralph/projects/<name>/), wiki/ dirs, git init.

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

## Command Registry Pattern

`cli.py` uses `@register(cmd)` decorator for incremental migration from if-chain dispatch:

```python
_HANDLERS: dict[str, Callable] = {}
_COMPAT_ALIASES: dict[str, str] = { ... }

def register(name: str):
    def decorator(fn):
        _HANDLERS[name] = fn
        return fn
    return decorator

@register("overseer_check")
def _cmd_overseer_check(args): ...
```

12 commands migrated to handler pattern: `overseer_check`, `overseer_auto_heal`, `assemble_prompt`, `next_story`, `skip_story`, `mark_complete`, `update_progress`, `log_context`, `snapshot_failure`, `config`, `validate`, `list_commands`. Remaining commands still use if-chain fallback.

## See Also

- [Ralph Engine Architecture](ralph-engine.md) — prompt assembly and agent loop
