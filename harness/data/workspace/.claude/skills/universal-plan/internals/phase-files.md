# Phase File Format

After user confirms the plan, write these files. **Do NOT write source code.**

## Task → Story Mapping

Preserve exact `US-NNN` IDs from the conversation plan. Each task becomes a story with acceptance criteria.

**Rules:**
1. Story heading: `## US-NNN: {Task Title}`
2. Task's `Description` + `Acceptance Criteria` → bullet points under the heading
3. No explicit AC → use description as single criterion

**Example:**

Conversation plan:
```
[US-001] Create User entity
- Description: Create Prisma User model
- Acceptance Criteria:
  1. User model has id, email, passwordHash
```

Phase file output:
```markdown
## US-001: Create User entity
- Create Prisma User model
- User model has id, email, passwordHash
```

## File 1: manifest.json

Path: `projects/.ralph/phases/manifest.json`

```json
{
  "version": 1,
  "project": "$PROJECT_NAME",
  "totalPhases": N,
  "phases": [
    {
      "number": 1,
      "title": "Phase Title",
      "planFile": "phase-1-plan.md",
      "tasks": ["US-001", "US-002"],
      "branchName": "agent/$PROJECT_NAME",
      "description": "One sentence describing what this phase delivers"
    }
  ]
}
```

## File 2: phase-N-plan.md

Path: `projects/.ralph/phases/phase-N-plan.md`

**MUST match `convert_plan_to_prd` parser format.** Stories identified by `## US-XXX` headings. Bullet points under each heading become acceptance criteria.

```markdown
# Phase N: [Title]

branch: agent/$PROJECT_NAME

## US-001: [Story title]
- Acceptance criterion 1
- Acceptance criterion 2

## US-002: [Story title]
- Acceptance criterion 1
```

**Rules:**
- Story IDs: `US-` + digits only
- Bullet points (`- `) under heading = acceptance criteria
- Do NOT use `## Tasks`, `## Dependencies`, `## Verification` — ignored by parser

## Plan Completion Marker (REQUIRED)

Immediately after writing manifest.json + all phase-N-plan.md files, set the execution state to `planned`. This enables the **Execution Consistency Guard** in `/implement` to auto-resume if the user never manually triggers implement, or if heartbeat fails to fire.

```bash
STATE_FILE=".ralph/projects/${PROJECT_NAME}/state/session-state.json"
mkdir -p "$(dirname "$STATE_FILE")"
python3 -c "
import json, os
state_file = '$STATE_FILE'
state = {}
if os.path.exists(state_file):
    with open(state_file) as f: state = json.load(f)
if 'session' not in state: state['session'] = {}
state['session']['status'] = 'planned'
state['session']['plannedAt'] = '$(date -u +%Y-%m-%dT%H:%M:%SZ)'
with open(state_file, 'w') as f: json.dump(state, f, indent=2)
"
echo "[universal-plan] Execution state set to 'planned' — implement will auto-resume"
```

**Why:** The previous architecture had a silent stall pattern: plan completes → user doesn't trigger implement → heartbeat doesn't fire (session closed) → task stays dead forever. The `planned` marker tells the next implement invocation (manual or heartbeat) that work is queued and ready to go.

## Final Confirmation (AskUserQuestion)

After all files are written and the `planned` marker is set, present the next-step choice via `AskUserQuestion`.

**Question:** `规划文件已生成 (manifest + N 份 phase 计划)。下一步？`
**Header:** `下一步` (≤12 chars)
**multiSelect:** false

**Options (4 entries, in order):**

| # | label | description |
|---|-------|-------------|
| 1 | `立即开始执行 (Recommended)` | 直接进入 /implement，自动启动 Ralph 循环 |
| 2 | `先看看 manifest` | 摘要展示 manifest.json 与各 phase-N-plan.md |
| 3 | `还要改方案` | 回到 Step 7 修订计划再重写 manifest |
| 4 | `稍后手动启动` | 仅输出命令，由用户自行运行 |

**Action contract — what to do for each selection:**

- **Option 1 (立即开始执行):** the very next tool call MUST be `Skill(skill="implement")`. No "are you sure" prompt — that defeats the structured choice.
- **Option 2 (先看看 manifest):** read `projects/.ralph/phases/manifest.json` plus each `phase-N-plan.md`, write a ≤200-token summary, then **re-present the same AskUserQuestion**. Cap the re-show loop at 3 rounds; after that, fall through to option 4 to avoid infinite escalation.
- **Option 3 (还要改方案):** ask which phase / story changes, revise the plan, rewrite `manifest.json` + affected `phase-N-plan.md`, then re-present this AskUserQuestion.
- **Option 4 (稍后手动启动):** print exactly the two-line command block below and end the turn — no extra prose, no follow-up question:

  ```
  /implement
  或
  harness run --manifest projects/.ralph/phases/manifest.json
  ```

**Why this replaces the plain-text instruction:** plain text forces the user to switch hand position and type a slash command; the AskUserQuestion lets them confirm with `Enter` while keeping the manual-launch path available for muscle-memory users.

## Path Enforcement

- manifest.json → `projects/.ralph/phases/manifest.json`
- phase plans → `projects/.ralph/phases/phase-N-plan.md`
- **NEVER write to** `projects/$PROJECT_NAME/src/` or any source directory

**NEVER write source code, schema files, or component code at this stage. Implementation is handled by `/implement` or `harness run`.**
