---
title: "Ralph Engine Architecture"
description: "Stateless-iteration autonomous coding agent with file-based persistence and Lost-in-the-Middle prompt assembly"
type: concept
tags: [ralph, architecture, prompt, state, agent]
sources: []
created: 2026-04-28
updated: 2026-04-28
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
