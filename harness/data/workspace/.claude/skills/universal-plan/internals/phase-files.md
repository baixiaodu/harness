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

## Final Message

After all files are written, output exactly:

```
Plan files generated. To start execution, run:

  /implement

or

  harness run --manifest projects/.ralph/phases/manifest.json
```

## Path Enforcement

- manifest.json → `projects/.ralph/phases/manifest.json`
- phase plans → `projects/.ralph/phases/phase-N-plan.md`
- **NEVER write to** `templates/`, `projects/$PROJECT_NAME/src/`, or any source directory

**NEVER write source code, schema files, or component code at this stage. Implementation is handled by `/implement` or `harness run`.**
