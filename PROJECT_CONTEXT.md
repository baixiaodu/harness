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
| `commands/dashboard.py` | FastAPI backend for Ralph Dashboard |
| `dashboard/` | Vue3 SPA frontend source |

## Commands

`init`, `new`, `run`, `status`, `logs`, `audit`, `bootstrap`, `doctor`, `recover`, `sync`, `dashboard`

## Tech Stack

- Python >= 3.10
- Pydantic >= 2.0
- Rich >= 13.0 (optional, for enhanced output)
- FastAPI >= 0.100, uvicorn >= 0.23, watchdog >= 3.0 (dashboard)
- Vue3 + Vite + Ant Design Vue + Pinia + vue-router (dashboard frontend)
- pytest (dev)

## Dashboard

Web UI for real-time Ralph project monitoring:
- Project overview with status badges and progress bars
- Story board with filtering, search, and detail views
- Log center with file browser and content viewer
- Real-time updates via SSE
- Serves built SPA from `harness/data/dashboard/dist`

Usage: `harness dashboard [project] [--port PORT]`

Auto-start: `harness run` automatically launches the dashboard alongside the Ralph loop
(unless `--no-dashboard` is passed). The dashboard is terminated when the run completes.
`--dashboard-port` controls the bind port (default: 8080).

## Status

- Version: 0.1.120
- Active development
- Logging system: JSONL structured logs across all Ralph scripts (`harness logs` CLI)
- Dashboard: full-stack web UI with FastAPI + Vue3 SPA
