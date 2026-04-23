# Harness CLI — Project Context

## Overview

Autonomous agent orchestration toolkit. Provides a CLI for managing workspaces,
projects, and running the Ralph loop (iterative AI-driven development).

## Key Files

| File | Purpose |
|------|---------|
| `cli.py` | CLI entry point and argument parsing |
| `discovery.py` | Workspace / project / template auto-discovery |
| `executor.py` | Ralph loop execution engine |
| `colors.py` | Terminal color utilities |
| `commands/` | Subcommand implementations |
| `data/` | Built-in workspace templates |
| `tests/` | Test suite |

## Commands

`init`, `new`, `run`, `status`, `logs`, `audit`, `bootstrap`, `doctor`, `recover`, `sync`

## Tech Stack

- Python >= 3.10
- Pydantic >= 2.0
- Rich >= 13.0 (optional, for enhanced output)
- pytest (dev)

## Status

- Version: 0.1.6
- Active development
- Logging system: JSONL structured logs across all Ralph scripts (`harness logs` CLI)
