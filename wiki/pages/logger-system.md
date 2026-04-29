---
title: "Logger System"
description: "Thread-safe structured JSON Lines logger with daily rotation and subprocess output capture"
type: concept
tags: [logging, jsonl, observability, structured, tee, rotation]
sources: [harness/logger.py]
created: 2026-04-29
updated: 2026-04-29
related: [context-monitor.md]
---

# Logger System

Centralized structured logging for the harness framework. All operations log to daily `.jsonl` files under `.ralph/logs/`.

## Design

- **Format**: JSON Lines — each line is a JSON object with `ts`, `level`, `scope`, `event`, optional `session_id` and `data`
- **Rotation**: Daily files named `harness-YYYY-MM-DD.jsonl`
- **Thread safety**: Singleton `HarnessLogger` with threading lock
- **Levels**: DEBUG, INFO, WARN, ERROR, CRITICAL

## Key Components

| Component | Purpose |
|-----------|---------|
| `HarnessLogger` | Singleton writer. `info()`, `warn()`, `error()` methods |
| `HarnessLogger.session()` | Context manager that tags all nested logs with a session ID |
| `TeeStream` | Wraps stdout/stderr, duplicating every write to a log file |
| `capture_stdout_stderr()` | Context manager replacing sys.stdout/stderr with TeeStream |
| `iter_log_records()` | Queryable generator with filters: level, scope, event, session_id, since, until |

## Environment Variables

- `HARNESS_LOG_LEVEL`: Minimum log level (default: INFO, `DISABLE` turns off)
- `HARNESS_LOG_DISABLE=1`: Hard-disables all writes

## Consumers

- `harness context` — queries structured logs for health reporting
- `harness logs` — displays filtered log entries
- `executor.py` — captures ralph.sh subprocess output

## See Also

- [Context Monitor](context-monitor.md)

