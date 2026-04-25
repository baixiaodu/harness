# Plan Output Format

**Rule: Step 7 ONLY outputs the plan as conversation text. NO files are written. NO tools are called.**

## Context Budget Management

Before generating the plan, assess context window usage:

```
Current Context Usage Estimate:
├── System prompt: ~2K tokens
├── Tool schemas: ~3K tokens
├── Memory files: ~1K tokens
├── Conversation history: ~X tokens
└── Available for plan: ~{remaining} tokens
```

**Context compression rules (trigger when >70% usage):**

| Priority | Action | What happens |
|----------|--------|-------------|
| P0 | Keep intact | System prompt, current user message, tool schemas |
| P1 | Summarize | Earlier conversation turns → bullet-point summary |
| P2 | Compress | Tool call details older than 5 turns → result only |
| P3 | Archive | Completed analysis steps → conclusion only |
| P4 | Evict | Oldest tool calls → "[Tool result archived]" |

**Never compress:**
- Current requirement being planned
- Dependency graph (needed for phase routing)
- Atomic task list (core output)
- User's last 3 messages

## Output Template

```markdown
# Implementation Plan: {Requirement Summary}

## Overview
- **Type**: {Feature | Bug | Refactor | Performance | Docs | Infra | Mixed}
- **Scope**: {Brief description}
- **Total Atomic Tasks**: N
- **Estimated Duration**: {Sum of complexities}
- **Tech Stack**: {Detected from project}
- **Risk Level**: {Low | Medium | High}

## Context
- **Project**: $PROJECT_NAME (detected from cwd if inside `projects/`, else derived from requirement)

**Project Detection Rule:**
1. If current directory is under `projects/` and has `.git/`, use that project name
2. Else, derive project name from requirement (kebab-case) or ask user
- **Backend**: {framework + language}
- **Frontend**: {framework + language}
- **Database**: {type}
- **Key Conventions**: {list relevant patterns}

## Atomic Tasks

### [US-001] {Story Title}
- **Type**: {backend|frontend|integration|test|config|docs}
- **Complexity**: {S|M|L|XL}
- **Description**: {One sentence}
- **Inputs**: {Dependencies}
- **Outputs**: {Artifacts produced}
- **Acceptance Criteria**:
  1. {Criterion 1}
  2. {Criterion 2}

## Dependency Graph

```text
{ASCII diagram or list format}
```

## Phase Breakdown

### Phase 1: {Title}
**Tasks**: US-001, US-002, ...
**Goal**: {One sentence}
**Deliverable**: {What completes this phase}
**Parallelizable**: Yes/No

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| {Description} | Low/Med/High | Low/Med/High | {Action} |

## Verification Strategy

### Unit Tests
- {What to unit test}

### Integration Tests
- {What to integration test}

### E2E Tests (if applicable)
- {Critical user journey}

## Rollback Plan
- {How to revert if things go wrong}
```
