---
title: "Context Monitor"
description: "Health monitoring system scanning four data sources and computing composite health score (0-100)"
type: concept
tags: [health, monitoring, diagnostics, today.md, wiki, ralph]
sources: [harness/context_monitor.py]
created: 2026-04-29
updated: 2026-04-29
related: [logger-system.md]
---

# Context Monitor

Diagnostics subsystem that scans four data sources and computes a composite health score.

## Four Scanners

| Scanner | Source | What it checks |
|---------|--------|----------------|
| `scan_today()` | `~/.claude/memory/today.md` | Entry count, staleness, mentioned projects, experience flags |
| `scan_projects()` | `~/.claude/memory/projects.md` | Active projects, stale projects (>14d), wiki health rows |
| `scan_wiki()` | `wiki/` directory | Page/source counts, index existence, orphan/phantom/broken-ref counts |
| `scan_ralph()` | Ralph session state files | Active/completed/crashed sessions (7d window), story completion rate |

## Health Score

`compute_health()` applies penalty rules:
- -20 for stale today.md (>3 days)
- -15 for no WK entries
- -10 per wiki orphan/phantom
- -15 per unhealthy wiki
- -10 per stale project
- -15 for >2 Ralph crashes

**Thresholds**: 80+ = healthy, 50-79 = degraded, <50 = critical

## Alert System

When health drops to degraded/critical, `write_alert_to_today()` appends an `### ALERT` entry to `today.md`.

## CLI Integration

Invoked by `harness context` with flags:
- `--json` for machine-readable output
- `--watch` for polling mode (every 30s)
- `--today / --projects / --wiki / --ralph` to filter sections

## See Also

- [Logger System](logger-system.md)

