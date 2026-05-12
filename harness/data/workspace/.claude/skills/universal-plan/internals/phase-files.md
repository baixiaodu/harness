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

Path: `.ralph/projects/$PROJECT_NAME/phases/manifest.json`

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

Path: `.ralph/projects/$PROJECT_NAME/phases/phase-N-plan.md`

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

## Final Confirmation (AskUserQuestion)

**Present this AskUserQuestion IMMEDIATELY after generating the plan text (Step 7). Do NOT write files before user selects an option.**

**Question:** `规划文件已生成 (manifest + N 份 phase 计划)。下一步？`
**Header:** `下一步` (≤12 chars)
**multiSelect:** false

**Options (4 entries, in order):**

| # | label | description |
|---|-------|-------------|
| 1 | `立即开始执行 (Recommended)` | 写入文件并直接进入 /implement，启动 Ralph 循环 |
| 2 | `先看看 manifest` | 写入文件后摘要展示 manifest.json 与各 phase-N-plan.md |
| 3 | `还要改方案` | 不写入文件，回到 Step 7 修订计划 |
| 4 | `稍后手动启动` | 写入文件并输出命令，由用户自行运行 |

**Action contract — what to do for each selection:**

- **Option 1 (立即开始执行):**
  1. Write manifest.json + all phase-N-plan.md files (format: §File 1, §File 2)
  2. Set `planned` marker (§Planned Marker Script)
  3. The very next tool call MUST be `Skill(skill="implement")`. No extra prompt.
- **Option 2 (先看看 manifest):**
  1. Write manifest.json + all phase-N-plan.md files
  2. Set `planned` marker
  3. Read manifest + phase files, write a ≤200-token summary
  4. Re-present the same AskUserQuestion. Max 3 loops, then fall through to option 4.
- **Option 3 (还要改方案):**
  1. Do NOT write any files
  2. Ask which phase / story to change, revise the plan
  3. Re-present this AskUserQuestion after revision
- **Option 4 (稍后手动启动):**
  1. Write manifest.json + all phase-N-plan.md files
  2. Set `planned` marker
  3. Print exactly these two lines and end the turn — no extra prose:
     ```
     /implement
     或
     harness run --manifest .ralph/projects/$PROJECT_NAME/phases/manifest.json
     ```

**Why this replaces plain-text confirmation:** plain text forces the user to type a slash command; AskUserQuestion lets them confirm with `Enter` while keeping the manual path available.

## Planned Marker Script

Execute after writing files (options 1, 2, 4) to enable the **Execution Consistency Guard** in `/implement`:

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

**Why:** The `planned` marker tells the next `/implement` invocation (manual or heartbeat) that work is queued and ready. Without it, a stalled session would never resume.

## Path Enforcement

- manifest.json → `.ralph/projects/$PROJECT_NAME/phases/manifest.json`
- phase plans → `.ralph/projects/$PROJECT_NAME/phases/phase-N-plan.md`
- **NEVER write to** `projects/$PROJECT_NAME/src/` or any source directory

**NEVER write source code, schema files, or component code at this stage. Implementation is handled by `/implement` or `harness run`.**
