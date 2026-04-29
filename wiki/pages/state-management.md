---
title: "State Management"
description: "Dual-state model with Pydantic v2 schemas, atomic file I/O, and session state machine for Ralph"
type: concept
tags: [state, session, prd, pydantic, atomic, schema, validation]
sources: [harness/data/workspace/.ralph/lib/schemas.py, harness/data/workspace/.ralph/lib/state.py]
created: 2026-04-29
updated: 2026-04-29
related: [ralph-engine.md, recovery-system.md]
---

# State Management

Ralph uses a dual-state model: declarative PRD + runtime session state, both with Pydantic v2 validation and atomic file writes.

## Two State Files

| File | Purpose | Format |
|------|---------|--------|
| `prd.json` | Declarative — stories, acceptance criteria, skip status | Pydantic model with atomic write |
| `session-state.json` | Runtime — current story, pending/completed/skipped lists, failure history, phase | Pydantic `SessionState` model |

## Schema Models (schemas.py)

Key Pydantic models:
- `AtomicModel` — base with `from_file()` / `to_file()` for atomic JSON read/write (`.tmp` + rename)
- `SessionState` — current story, pending/completed/skipped stories, failure history, heartbeat, phase, recovery config, agent handoff
- `FailureSnapshot` — failure record (story, failure type, timeout, diagnosis)
- `RecoveryConfig` — timeout overrides, global multiplier, resume backoff state
- `ConstraintsConfig` — constraints.yaml model with YAML I/O
- `OverseerStatus` — alerts, actions, health, spin count, memory tracking
- `CounterState` — iteration counters (consecutive timeouts, no-changes, etc.)

## Atomic Writes

All state files use the `.tmp + rename` pattern to prevent partial writes:
1. Write to `filename.json.tmp`
2. `os.rename()` (atomic on POSIX)
3. On failure, clean up `.tmp` file

## Session State Machine

`workflow_guard.py` enforces transitions:
- `running` → `completed`, `crashed`, `needs_review`, `recovering`
- `recovering` → `running`, `needs_review`
- Terminal states (`completed`, `crashed`) are immutable

## File Locking

Python uses `fcntl.flock` for advisory locks, coordinating with Bash's `flock` for cross-language safety.

## See Also

- [Ralph Engine Architecture](ralph-engine.md)
- [Recovery System](recovery-system.md)

