---
title: "Ralph Engine Architecture"
description: "Stateless-iteration autonomous coding agent with file-based persistence and Lost-in-the-Middle prompt assembly"
type: concept
tags: [ralph, architecture, prompt, state, agent]
sources: [harness/data/workspace/.ralph/ralph.sh, harness/data/workspace/.ralph/ralph-runner.sh, harness/data/workspace/.ralph/lib/prompt_assembly.py, harness/data/workspace/.ralph/lib/schemas.py, harness/data/workspace/.ralph/lib/state.py, harness/data/workspace/.ralph/lib/recovery.py]
created: 2026-04-28
updated: 2026-05-08
related: [wiki-skills-boundary.md, harness-cli.md]
---

# Ralph Engine Architecture

Ralph is a stateless-iteration autonomous coding agent. Each iteration is a cold start (`claude --print` with `--no-session-persistence`) — zero conversation history. All continuity relies on file-based persistence + prompt reconstruction.

## Prompt Assembly (9 layers)

| Pos | Content | Tokens |
|-----|---------|--------|
| 1 HEAD | Project context | ~50 |
| 2 HEAD | CLAUDE.md | ~400 |
| 3 HEAD | constraints.yaml all rules | ~800 |
| 4 MID | Agent prompt (coding/init/reviewer) | ~500-1000 |
| 5 MID | Tool schemas | ~600 |
| 6 HEAD | progress.txt (Codebase Patterns + recent) | ⚠️ unbounded |
| 7 HEAD | Wiki hint (page count + tags + /wiki-query) | ~50 |
| 8 MID | context-history (last 3 entries) | ~300 |
| 9 TAIL | CRITICAL constraints reminder | ~200 |

Assembly: `ralph-runner.sh` → `cli.py assemble_prompt` → `prompt_assembly.py` → `claude --print`

## State Files

- `state/prd.json` — PRD with userStories + passes flags
- `state/progress.txt` — Codebase Patterns + iteration logs (append-only)
- `state/session-state.json` — currentStory, agent, iteration, failures
- `diagnostics/context-history.jsonl` — iteration metadata + git diff + DECISION log
- `diagnostics/failure-snapshot.json` — crash/timeout diagnostics
- `diagnostics/recovery-config.json` — exponential backoff (0→300→900→1800→3600s)

## Key Flows

- **Iteration**: ralph.sh → session-state → assemble_prompt → claude --print → parse output → update state → loop
- **Recovery**: tmux dies → ralph-resume.sh → read recovery-config → exponential backoff → relaunch
- **Multi-phase**: ralph-phases.sh → manifest.json → copy phase PRD → run ralph.sh → archive → next phase

## Shared Infrastructure

### CST8 / Timezone Module

Centralized at two levels:
- `lib/tz.py` — Ralph runtime (imports available within `.ralph/lib/`)
- `harness/_tz.py` — Harness package level (logger, context_monitor)

Provides `CST8` (timezone), `now_iso()`, `now_dt()`. All modules must import from these instead of defining local timezone constants.

### AtomicModel Base Class

`AtomicModel(BaseModel)` in `schemas.py` — Pydantic v2 base with atomic file I/O:
- `from_file(path)` / `to_file(path)` — read/write JSON with `.tmp` suffix atomic rename
- `atomic_write_json(path, data)` — standalone utility for non-model data

Inherited by: `SessionState`, `FailureSnapshot`, `RecoveryConfig`, `OverseerStatus`, `ConstraintsConfig` (YAML override).

### State Operations

`state.py` provides unified state management:
- `skip_story()` — delegates to `state.skip_story` with PRD-only fallback
- Variable naming: `now_dt()` calls assigned to `_dt` to avoid name clash with import

### Recovery Hardening

- `_fix_permissions()` — whitelist-based permission repair (replaces `chmod -R u+rw`)
- `_discover_cache_dirs()`, `_discover_pkg_dirs()`, `_discover_dev_ports()` — dynamic resource discovery
- Atomic writes via `atomic_write_json()` throughout

### Overseer Enhancements

- `prev_pending_count: int | None` with `is not None` sentinel (replaces magic number `999`)
- `run_auto_heal()` — proactive cleanup: stale screenshots, orphan processes, memory
- `clean_stale_screenshots()`, `kill_orphan_processes()`, `aggressive_memory_cleanup()`

## Agents

| Agent | Prompt | Role |
|-------|--------|------|
| coding | prompts/coding.md | Implement stories, commit, update PRD |
| init | prompts/init.md | Environment setup, npm install, build |
| reviewer | prompts/reviewer.md | Code review, security checks |

## Constraints (constraints.yaml)

24 constraints across 9 domains, 14 audit rules. Rendered twice in prompt (pos 3 full + pos 9 critical). Per-agent filtering.

## See Also

- [Wiki Skills & Memory Boundary](wiki-skills-boundary.md) — wiki/memory separation
- [Harness CLI Commands](harness-cli.md) — workspace structure and commands
