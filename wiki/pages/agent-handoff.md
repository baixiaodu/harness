---
title: "Agent Handoff"
description: "Mid-session agent switching between coding, init, and reviewer roles with context persistence"
type: concept
tags: [handoff, agent, switching, context, prompt]
sources: [harness/data/workspace/.ralph/lib/handoff.py, harness/data/workspace/.ralph/lib/context_history.py]
created: 2026-04-29
updated: 2026-04-29
related: [ralph-engine.md]
---

# Agent Handoff

Allows the Ralph agent to switch between specialized roles mid-session while maintaining context.

## Valid Agents

| Agent | Role |
|-------|------|
| `coding` (default) | Main implementation agent |
| `init` | Project initialization agent |
| `reviewer` | Code review agent |

## Handoff Flow

1. Model outputs `<handoff to="agent" reason="..." />` XML tag
2. `detect_handoff()` parses the tag from model output
3. `validate_handoff()` checks target agent is valid and different from current
4. `apply_handoff()` updates session state with handoff entry, switches `current_agent`
5. Next iteration uses `resolve_agent_prompt()` → `prompts/{agent}.md`

## Context Persistence

`context_history.py` appends terse entries to `context-history.jsonl` after each iteration:
- Iteration number, story ID, exit code, duration
- Git diff summary (files, insertions, deletions)
- Key decisions (extracted from DECISION: lines)

`build_context_injection()` reads last N entries and formats as markdown for prompt injection — giving cold-started `claude --print` sessions awareness of recent attempts.

## See Also

- [Ralph Engine Architecture](ralph-engine.md)

