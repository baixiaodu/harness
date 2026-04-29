---
title: "Recovery System"
description: "Failure classification, 3-level escalation, exponential backoff, and automated resume for Ralph sessions"
type: concept
tags: [recovery, failure, escalation, backoff, resume, death-loop]
sources: [harness/data/workspace/.ralph/lib/recovery.py, harness/data/workspace/.ralph/ralph-loop-handlers.sh, harness/data/workspace/.ralph/ralph-resume.sh]
created: 2026-04-29
updated: 2026-04-29
related: [ralph-engine.md, overseer.md]
---

# Recovery System

Handles all failure scenarios in Ralph's execution loop with structured classification and escalation.

## Failure Handlers (ralph-loop-handlers.sh)

| Handler | Trigger | Action |
|---------|---------|--------|
| `handle_idle_loop()` | Iteration <60s | Snapshot working tree, force-commit partial work, run recovery |
| `handle_timeout()` | Exit code 124 | Update timeout counter; on max consecutive: skip story, pick next |
| `handle_crash()` | Non-zero exit (not 124) | Save crash dump; death-loop detection (identical error signatures) |
| `handle_no_changes()` | Zero git changes | Track consecutive; halt on max |
| `handle_story_budget()` | Story >40% of max iterations | Skip story, move to next |
| `self_heal_state()` | Lost session-state.json | Restore from prd.json |

## 3-Level Escalation

1. **Level 1** — Retry with same strategy
2. **Level 2** — Adjust parameters (extend timeout, reduce scope)
3. **Level 3** — Skip story or halt session

## Auto-Resume (ralph-resume.sh)

Exponential backoff prevents crash loops:
- Backoff sequence: 0s, 300s, 900s, 1800s, 3600s
- Max consecutive resumes: 5
- Marks session as unrecoverable on overflow

## Death Loop Detection

Detects when the same error signature appears repeatedly across iterations, preventing infinite retry loops.

## See Also

- [Ralph Engine Architecture](ralph-engine.md)
- [Overseer System](overseer.md)

