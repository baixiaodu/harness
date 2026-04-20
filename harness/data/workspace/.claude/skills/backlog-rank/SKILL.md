---
name: backlog-rank
description: |
  Rank tasks in projects/$PROJECT_NAME/tasks/_backlog/ by PM criteria, update pinned backlog in ROADMAP.md.
  Scores all pending task cards on strategic value, feasibility, dependencies, age,
  and staleness, then maintains a curated "Top 10 Feature Backlog" in ROADMAP.md.
  TRIGGER when: heartbeat (daily 08:00 UTC), or when asked to rank the
  backlog, prioritize issues, or run backlog ranking.
---

# Backlog Ranking (Local Git Workflow)

Curate and rank all tasks in `projects/$PROJECT_NAME/tasks/_backlog/` by weighted PM criteria, maintaining a
"Feature Backlog — Top 10" section in `ROADMAP.md` that gives stakeholders a
daily prioritized snapshot.

## Decision Flow

```mermaid
flowchart TD
    A["List projects/$PROJECT_NAME/tasks/_backlog/*.md"] --> B{Tasks found?}
    B -->|No| EMPTY["Update ROADMAP.md: Backlog empty"]
    EMPTY --> MEM_EMPTY[Memory Protocol]
    MEM_EMPTY --> Z_EMPTY[HEARTBEAT_OK]

    B -->|Yes| C["Score each task by weighted criteria"]
    C --> D["Sort by score descending, take top 10"]
    D --> E["Read current ROADMAP.md"]
    E --> F{Ranking changed?}
    F -->|No| NOCHANGE["Log: NO-OP ranking unchanged"]
    NOCHANGE --> MEM_NOCHANGE[Memory Protocol]
    MEM_NOCHANGE --> Z_NOCHANGE[HEARTBEAT_OK]

    F -->|Yes| G["Update ROADMAP.md Backlog section"]
    G --> MEM_OP[Memory Protocol]
    MEM_OP --> Z_OP["Report: top-3 changes"]
```

## Instructions

### 1. List pending tasks

```bash
ls -1 projects/$PROJECT_NAME/tasks/_backlog/*.md 2>/dev/null
```

If no task files found, update `ROADMAP.md` Backlog section to:

```markdown
## Feature Backlog — Top 10
> Last updated: YYYY-MM-DD HH:MM UTC

No pending tasks. Backlog empty.
```

Then log `[backlog-rank] OP: Backlog empty, ROADMAP.md updated` → Memory Protocol → `HEARTBEAT_OK`.

### 2. Parse task cards

For each task file, extract frontmatter:
- `id` — task number
- `title` — task title
- `priority` — critical | high | medium | low
- `category` — feature | bug | task | refactor
- `created` — creation date

### 3. Score each task

Apply the following weighted criteria to produce a score from 0–100:

| Criterion | Weight | Max Points | Signal |
|-----------|--------|------------|--------|
| Strategic value | 30% | 30 | priority (critical=30, high=25, medium=15, low=5), category (feature=+10, bug=+5) |
| Feasibility | 20% | 20 | Has description > 100 chars = 10, has acceptance criteria/checkboxes = 10 |
| Dependencies | 15% | 15 | No cross-references = 15, has "blocked" mention = 5, is blocking others = 15 |
| Age | 15% | 15 | `min(15, days_since_created / 5)` — older tasks get modest boost |
| Staleness | 20% | 20 | `max(0, 20 - days_since_modified / 2)` — recently active score higher |

**Scoring rules:**
- Parse task card frontmatter for `priority` and `category`
- For feasibility, check if task body contains checkbox patterns (`- [ ]`, `- [x]`) or keywords like "acceptance criteria", "requirements"
- For dependencies, search body for cross-references and keywords "blocked", "blocking", "depends on"
- For age/staleness, use `created` timestamp and file modification time

### 4. Rank and format

Sort tasks by score descending. Take the top 10.

Format the ranking as:

```markdown
## Feature Backlog — Top 10
> Last updated: YYYY-MM-DD HH:MM UTC

| Rank | ID | Title | Score | Priority | Category | Feasibility | Deps | Age | Fresh |
|------|----|-------|-------|----------|----------|-------------|------|-----|-------|
| 1 | 001 | Add user auth | 85 | high | feature | 20 | 15 | 10 | 15 |
| 2 | 002 | Fix login bug | 78 | critical | bug | 15 | 15 | 8 | 12 |
| ... | ... | ... | ... | ... | ... | ... | ... | ... | ... |

## Changes Since Last Ranking
- [position changes, new entries, dropped entries — or "First ranking" if no prior data]

## Gaps Observed
- [up to 3 pattern observations, e.g. "multiple auth tasks but no session mgmt proposal"]
- [areas with no coverage, clustering of similar tasks, etc.]
```

### 5. Compare with current ranking

Read the current `ROADMAP.md` Backlog section. Parse the existing table to extract the previous ranking (task IDs in order).

Compare the new ranking with the old:
- Same tasks in the same order → ranking unchanged
- Any difference in tasks or order → ranking changed

If **unchanged**, log `[backlog-rank] NO-OP: Ranking unchanged (top: #001, #002, #003)` → Memory Protocol → `HEARTBEAT_OK`.

### 6. Update ROADMAP.md

If ranking **changed**, update the Backlog section in `ROADMAP.md`:

Find the `## Feature Backlog — Top 10` section and replace its content with the new formatted table. Preserve all other sections (`Building Now`, `Next`, `Later`).

Log `[backlog-rank] OP: Ranking updated in ROADMAP.md`.

### 7. Memory Improvement Protocol

This runs at the end of **EVERY** execution — op, no-op, or skip.

**a) Log** — append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:

```markdown
## Backlog Ranking — HH:MM UTC
- **Result**: OP | NO-OP | SKIP
- **Item**: ROADMAP.md Backlog section
- **Action**: [ranking updated / unchanged / backlog empty]
- **Duration**: ~Xs
- **Observation**: [one sentence — what changed, patterns noticed, or confirmed stable]
```

**b) Qualify** — ask yourself:
- Did any task make a large jump (3+ positions)? → Note what changed
- Are there clusters of similar tasks? → Note in Gaps Observed
- Did scoring reveal a gap in the criteria? → Note suggestion
- Is the ranking stable across multiple days? → Note maturity signal

**c) Improve** — if qualification found something actionable:
- Append to `projects/$PROJECT_NAME/MEMORY.md > Lessons Learned` for durable insights
- Do NOT update `projects/$PROJECT_NAME/MEMORY.md` for routine unchanged rankings

**d) Report** — end with:
- `HEARTBEAT_OK` (unchanged or empty)
- `HEARTBEAT_OK — memory updated` (learned something)
- Full report (ranking changed — top-3 position changes)

## Reference

### Key Resources

| Resource | Path |
|----------|------|
| Task cards | `projects/$PROJECT_NAME/tasks/_backlog/` |
| Roadmap file | `ROADMAP.md` |
| Identity | `IDENTITY.md` |
| Memory | `projects/$PROJECT_NAME/MEMORY.md` |
| Daily Logs | `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md` |
