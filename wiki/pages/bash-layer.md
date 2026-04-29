---
title: "Bash Layer"
description: "Shell scripts for Ralph process lifecycle — tmux sessions, signal handling, timeout management, and phase orchestration"
type: concept
tags: [bash, shell, tmux, process, ralph, phases, runner]
sources: [harness/data/workspace/.ralph/ralph.sh]
created: 2026-04-29
updated: 2026-04-29
related: [ralph-engine.md, overseer.md, recovery-system.md]
---

# Bash Layer

Shell scripts manage Ralph's process lifecycle — the Python layer handles typed logic, Bash handles process orchestration.

## Script Architecture

| Script | Lines | Role |
|--------|-------|------|
| `ralph.sh` | 719 | Main loop — args, pre-flight, session init, iteration cycle |
| `ralph-phases.sh` | 719 | Multi-phase runner — manifest parsing, per-phase ralph.sh launch |
| `ralph-overseer.sh` | 267 | Background monitoring daemon with auto-heal |
| `ralph-loop-handlers.sh` | 378 | Failure handlers sourced by ralph.sh |
| `ralph-runner.sh` | 114 | Tool invocation — runs `claude --print` with assembled prompt |
| `ralph-resume.sh` | 284 | Auto-resume dead tmux sessions with backoff |
| `ralph-recovery.sh` | 50 | Thin wrapper delegating to Python recovery |
| `ralph-watchdog.sh` | 227 | On-demand health check triggered by heartbeat |

## ralph.sh Main Loop

1. Parse args (`--tool`, `--manifest`, `--phase`, `--no-overseer`)
2. Directory resolution (templates, runtime, workspace)
3. Pre-flight checks via Python
4. Session state init (new or resume)
5. Iteration cycle (1..MAX_ITERATIONS):
   - Memory pause/resume check
   - Story timeout resolution
   - Run `claude --print` via runner.sh
   - Tool audit of model output
   - Agent handoff detection
   - Overseer checks
   - Exit analysis: completion/timeout/crash/success
   - Auto-commit completed stories

## Python↔Bash IPC

Bash calls Python via `python3 lib/cli.py <command>`. Python returns JSON on stdout. This bridge handles typed operations (state mutations, diff analysis) while Bash handles process lifecycle (tmux, signals, timeouts).

## See Also

- [Ralph Engine Architecture](ralph-engine.md)
- [Overseer System](overseer.md)
- [Recovery System](recovery-system.md)

