---
title: "Overseer System"
description: "Background monitoring daemon detecting stuck stories, timeout escalation, memory pressure, and auto-healing Ralph sessions"
type: concept
tags: [overseer, monitoring, auto-heal, timeout, memory, alert, daemon]
sources: [harness/data/workspace/.ralph/lib/overseer.py, harness/data/workspace/.ralph/ralph-overseer.sh]
created: 2026-04-29
updated: 2026-04-29
related: [ralph-engine.md, recovery-system.md]
---

# Overseer System

Background monitoring daemon that watches Ralph execution health and takes corrective action.

## Detection Functions

| Detector | Alert Type | Condition |
|----------|------------|-----------|
| `detect_stuck_story()` | stuck_story | Story exceeds max attempts or timeouts |
| `detect_spinning()` | spinning | Multiple idle iterations with no story completions |
| `detect_timeout_escalation()` | timeout_escalation / timeout_skip | 1st timeout extends, 2nd+ recommends skip |
| `detect_phase_issue()` | phase_incomplete | Phase marked complete but has pending stories |
| `detect_memory_pressure()` | memory_danger / pressure / warning | System memory below 100/150/300 MB |

## Auto-Heal Actions

When health is degraded/critical:
1. **Timeout override** — extends per-story timeout on 1st timeout
2. **Story skip** — marks stuck story as skipped on 2nd+ timeout
3. **Memory cleanup** — kills orphan processes, cleans stale screenshots
4. **Emergency pause** — writes `.pause` marker after sustained memory pressure

## Bash Daemon

`ralph-overseer.sh` runs as a background process:
- Checks Ralph health every N seconds
- Launches alongside `ralph-phases.sh` with trap cleanup
- Max lifetime: 2 hours
- Writes `.pause` marker for memory recovery

## Alert Types

`stuck_story`, `story_too_large`, `spinning`, `timeout_escalation`, `timeout_skip`, `phase_incomplete`, `memory_danger`, `memory_pressure`, `memory_warning`

## See Also

- [Ralph Engine Architecture](ralph-engine.md)
- [Recovery System](recovery-system.md)

