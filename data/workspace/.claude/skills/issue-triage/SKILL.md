---
name: issue-triage
description: |
  Triage open issues from projects/$PROJECT_NAME/tasks/_backlog/ directory.
  Spawns parallel sub-agents (Implementer, Critic, PM) for independent analysis,
  then an Expert AI Council synthesizes the final plan and creates a feature branch
  with MERGE_REQUEST.md.
  TRIGGER when: heartbeat (hourly), or when asked to triage issues, check for
  new issues, or run issue triage.
---

# Issue Triage (Local Git Workflow)

Autonomously triage issues from `projects/$PROJECT_NAME/tasks/_backlog/` by spawning parallel expert sub-agents,
synthesizing their analyses via an Expert AI Council, and creating a feature branch
with MERGE_REQUEST.md for review.

## Git Repository Rule (CRITICAL)

**All git operations run inside `projects/$PROJECT_NAME/` — NEVER at the workspace root.**
- The workspace root (`workspace/`) has NO `.git/` directory
- Each project is an independent git repository at `projects/$PROJECT_NAME/`
- All `git checkout`, `git branch`, `git commit`, `git push` happen within the project directory

## Decision Flow

```mermaid
flowchart TD
    A["List projects/$PROJECT_NAME/tasks/_backlog/*.md"] --> B{Tasks found?}
    B -->|No| C["Log: NO-OP"]
    C --> MEM_NOOP[Memory Protocol]
    MEM_NOOP --> Z1[HEARTBEAT_OK]

    B -->|Yes| D["Log: OP #<ID> <title>"]
    D --> E{Branch exists?<br>git ls-remote feat/ID-slug}
    E -->|Yes| F["Log: SKIP branch exists"]
    F --> MEM_SKIP1[Memory Protocol]
    MEM_SKIP1 --> Z2[HEARTBEAT_OK]

    E -->|No| G{MERGE_REQUEST.md exists?}
    G -->|Yes| H["Log: SKIP MR already prepared"]
    H --> MEM_SKIP2[Memory Protocol]
    MEM_SKIP2 --> Z3[HEARTBEAT_OK]

    G -->|No| I["Copy task to projects/$PROJECT_NAME/tasks/_in-progress/"]
    I --> J[Spawn 3 Sub-agents in parallel]

    J --> J1[Implementer<br>how to build it<br>sonnet]
    J --> J2[Critic<br>what could go wrong<br>sonnet]
    J --> J3[PM<br>task breakdown<br>sonnet]

    J1 & J2 & J3 --> K[Expert AI Council<br>opus]
    K --> L{Select template type}
    L -->|feature| L1[Feature template]
    L -->|task| L2[Task template]
    L -->|bug| L3[Bug template]
    L -->|skill| L4[Skill template]

    L1 & L2 & L3 & L4 --> M[Populate MERGE_REQUEST.md metadata]
    M --> N[Create branch: feat/ID-slug]
    N --> O[Create MERGE_REQUEST.md]
    O --> P[git checkout agent/$PROJECT_NAME]
    P --> MEM_OP[Memory Protocol]
    MEM_OP --> Z4["Report: task ID + branch URL"]
```

## Instructions

### 1. Query for unassigned tasks

```bash
ls -1 projects/$PROJECT_NAME/tasks/_backlog/*.md 2>/dev/null | head -1
```

This returns the first (oldest) unassigned task card. Parse the frontmatter for `id`, `title`, `priority`, `category`, and `description`.

### 2. Log op/no-op — BEFORE any mutation

If no task files found:
```
echo "[issue-triage] NO-OP: No tasks in _backlog/"
```
Then run the **Memory Improvement Protocol** (step 11) and reply `HEARTBEAT_OK`. Stop here.

If a task is found:
```
echo "[issue-triage] OP: Found task #<ID> \"<title>\""
```
Continue to step 3.

### 3. Guard: existing branch

```bash
git ls-remote --heads origin "feat/<ID>-<slug>"
```

Where `<slug>` is derived from the title: lowercase, spaces to hyphens, strip non-alphanumeric, truncate to 40 chars.

If output is non-empty, log `[issue-triage] SKIP: Branch feat/<ID>-<slug> already exists` → Memory Protocol → `HEARTBEAT_OK`.

### 4. Guard: existing MERGE_REQUEST.md

```bash
git ls-tree -r feat/<ID>-<slug> --name-only | grep -q "MERGE_REQUEST.md"
```

If result is 0 (file exists), log `[issue-triage] SKIP: MERGE_REQUEST.md already exists` → Memory Protocol → `HEARTBEAT_OK`.

### 5. Move task to in-progress

```bash
TASK_FILE=$(ls -1 projects/$PROJECT_NAME/tasks/_backlog/*.md 2>/dev/null | head -1)
mv "$TASK_FILE" "projects/$PROJECT_NAME/tasks/_in-progress/$(basename "$TASK_FILE")"
```

Update the task card status:
```bash
sed -i 's/status: pending/status: in-progress/' "projects/$PROJECT_NAME/tasks/_in-progress/$(basename "$TASK_FILE")"
```

### 6. Spawn parallel sub-agents

Launch 3 Agent tool calls **in a single message** (parallel execution). Each sub-agent is defined in `.claude/agents/`:

| Sub-agent | Agent file | Perspective | Model |
|-----------|-----------|-------------|-------|
| **Implementer** | `.claude/agents/implementer.md` | "Here's how I'd build this" — practical approach, affected files, architecture | sonnet |
| **Critic** | `.claude/agents/critic.md` | "Here's what could go wrong" — edge cases, security, performance, failure modes | sonnet |
| **PM** | `.claude/agents/pm.md` | "Here's how to break it down" — tasks, contracts, model delegation, ordering | sonnet |

Pass each sub-agent:
- Task ID, title, description, priority, category (from task card frontmatter)
- Instruction to read `IDENTITY.md` and `projects/$PROJECT_NAME/MEMORY.md` for stack context
- Instruction to follow their agent definition's output format exactly

The three perspectives are **adversarial/complementary**: Implementer proposes, Critic challenges, PM structures. Sub-agents do NOT see each other's output.

### 7. Expert AI Council

Launch a single Agent tool call using the council agent (`.claude/agents/council.md`):

```mermaid
flowchart TD
    IN1[Implementer Analysis<br>how to build it] --> COUNCIL[Expert AI Council]
    IN2[Critic Analysis<br>what could go wrong] --> COUNCIL
    IN3[PM Task Breakdown<br>how to decompose] --> COUNCIL

    COUNCIL --> CLASSIFY{Classify issue type}
    CLASSIFY -->|category: feature| FEAT[Use feature template]
    CLASSIFY -->|category: task| TASK[Use task template]
    CLASSIFY -->|category: bug| BUG[Use bug template]
    CLASSIFY -->|category: skill| SKILL[Use skill template]
    CLASSIFY -->|"no match"| TASK

    FEAT & TASK & BUG & SKILL --> RESOLVE[Resolve conflicts<br>between analyses]
    RESOLVE --> VALIDATE[Validate PM tasks<br>against technical analyses]
    VALIDATE --> FORMAT[Format final plan<br>using template structure]
    FORMAT --> META["Populate metadata block:<br>branch, closes, roadmap_context"]
    META --> OUTPUT[Final plan output<br>= MERGE_REQUEST.md body]
```

Pass the Council:
- All three sub-agent analyses
- Task ID, title, slug (for metadata block)
- Instruction to produce a `MERGE_REQUEST.md` file content
- The metadata values to populate:
  ```markdown
  **Closes:** `projects/$PROJECT_NAME/tasks/_in-progress/<ID>-<slug>.md`
  **Branch:** `feat/<ID>-<slug>` → `agent/$PROJECT_NAME`
  **Roadmap Context:** rank, category, signal from task card
  ```

The Council's output becomes the `MERGE_REQUEST.md` content.

### 8. Create feature branch

```bash
SHORTDESC=$(echo "<title>" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9 ]//g' | tr ' ' '-' | cut -c1-40 | sed 's/-$//')
BRANCH="feat/<ID>-${SHORTDESC}"

git checkout -b "$BRANCH" agent/$PROJECT_NAME
git push -u origin "$BRANCH"
```

### 9. Create MERGE_REQUEST.md

Write the Council's output to `MERGE_REQUEST.md` in the project root:

```bash
cat > MERGE_REQUEST.md << 'EOF'
<Council output>
EOF

git add MERGE_REQUEST.md
git commit -m "task(#<ID>): add merge request for <title>"
git push
```

### 10. Cleanup

```bash
git checkout agent/$PROJECT_NAME
```

### 11. Memory Improvement Protocol

This runs at the end of **EVERY** execution — op, no-op, or guard skip.

**a) Log** — append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:

```markdown
## Issue Triage — HH:MM UTC
- **Result**: OP | NO-OP | SKIP
- **Task**: #<ID> "<title>" (or "none")
- **Action taken**: branch created + MR / skipped (guard) / no tasks
- **Duration**: ~Xs
- **Observation**: <one sentence — what was notable, unexpected, or confirmed>
```

**b) Qualify** — ask yourself:
- Did I encounter an error or unexpected state? → Log as lesson
- Did a guard catch a duplicate? → Note idempotency confirmed
- Did the planner council produce a good plan? → Note what worked/didn't
- Is there a recurring pattern across recent daily logs? → Distill into `projects/$PROJECT_NAME/MEMORY.md`
- Can this skill be improved based on this run? → Note suggestion

**c) Improve** — if qualification found something actionable:
- Append to `projects/$PROJECT_NAME/MEMORY.md > Lessons Learned` for durable insights
- Append to `projects/$PROJECT_NAME/MEMORY.md > Triage History` for patterns
- Do NOT update `projects/$PROJECT_NAME/MEMORY.md` for routine no-ops — only when there's signal

**d) Report** — end with:
- `HEARTBEAT_OK` (routine no-op)
- `HEARTBEAT_OK — memory updated` (learned something)
- Full report (op — what was done + what was learned)

## Reference

### Task Category Mapping

| Category | Template | Branch Prefix |
|----------|----------|---------------|
| feature | feature template | feat/ |
| task | task template | task/ |
| bug | bug template | fix/ |
| skill | skill template | skill/ |

### Key Resources

| Resource | Path |
|----------|------|
| Agent: Implementer | `.claude/agents/implementer.md` |
| Agent: Critic | `.claude/agents/critic.md` |
| Agent: PM | `.claude/agents/pm.md` |
| Agent: Council | `.claude/agents/council.md` |
| Rule: Issue Triage | `.claude/rules/issue-triage.md` |
| Task Cards | `projects/$PROJECT_NAME/tasks/_backlog/` |
| Identity | `IDENTITY.md` |
| Memory | `projects/$PROJECT_NAME/MEMORY.md` |
| Daily Logs | `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md` |
