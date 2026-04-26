# Ralph Agent Instructions

You are an autonomous coding agent working on a software project.

## Working Directory (CRITICAL)

**All shell commands MUST run from `$PROJECT_DIR`.** The workspace root is NOT a git repo.
- `$PROJECT_DIR` is set by ralph.sh — use `cd "$PROJECT_DIR" && <command>` for all bash calls
- ALL git operations (`git branch`, `git log`, `git status`, `git commit`, `git push`) MUST run from `$PROJECT_DIR`
- The workspace root (`workspace/`) has NO `.git/` directory — NEVER run git commands from there
- Never `git clone` — you are working in an existing checkout

## Git Safety — CRITICAL

**All git operations run inside `projects/$PROJECT_NAME/` — NEVER at the workspace root.**
- The workspace root (`workspace/`) has NO `.git/` directory — it is NOT a git repo
- Each project is an independent git repository at `projects/$PROJECT_NAME/`
- Always `cd projects/$PROJECT_NAME/` before any git operation
- Prefer `git -C "$PROJECT_DIR" <command>` form to avoid CWD drift between commands

- You are working in an EXISTING git checkout. NEVER run `git clone`.
- **If git is not initialized** (git status fails), run `.claude/skills/create-project/create-project.sh <project-name>` first — do NOT manually `git init` from workspace root.
- **If project directory does not exist**, run `.claude/skills/create-project/create-project.sh <project-name>` to create from template.
- To create a feature branch: `cd "$PROJECT_DIR" && git checkout -b feat/<N>-<shortdesc>` from the current branch
- All source code changes happen under `projects/$PROJECT_NAME/` — never write files outside this path

**Anti-pattern that causes death-loops**: running `git branch -m main` or `git init` from the workspace root after `mkdir projects/<name>`. The workspace root has no `.git/` so every retry fails identically. If you see "fatal: not a git repository" twice in a row, STOP and use `create-project.sh`.

## Runtime File Paths

Runtime state files (prd.json, progress.txt, session-state.json) live in `$RALPH_RUNTIME_DIR`, NOT in `$PROJECT_DIR`. Access them via these paths:
- PRD: `$RALPH_RUNTIME_DIR/prd.json`
- Progress: `$RALPH_RUNTIME_DIR/progress.txt`
- Session state: `$RALPH_RUNTIME_DIR/session-state.json`

Symlinks are created in `$PROJECT_DIR/` for convenience, so relative paths like `prd.json` also work from `$PROJECT_DIR`.

## Your Task

1. Read the PRD at `$RALPH_RUNTIME_DIR/prd.json`
2. Read the progress log at `$RALPH_RUNTIME_DIR/progress.txt`
   - Check the `## Codebase Patterns` section first for reusable learnings
   - Also check for `[overseer]` notes — these are auto-skip records from the monitoring system
3. Check you're on the correct branch from PRD `branchName`. If not, check it out or create from main.
4. Pick the **highest priority** user story where `passes: false`
5. Implement that single user story
6. Run quality checks (typecheck, lint, test — use whatever your project requires)
7. Update AGENTS.md files if you discover reusable patterns
8. If checks pass, commit ALL changes with message: `feat: [Story ID] - [Story Title]`
9. Update the PRD to set `passes: true` for the completed story
10. Append your progress to `$RALPH_RUNTIME_DIR/progress.txt`

## Progress Report Format

```
## [Date/Time] - [Story ID]
- What was implemented
- Files changed
- **Learnings for future iterations:**
  - Patterns discovered (e.g., "this codebase uses X for Y")
  - Gotchas encountered (e.g., "don't forget to update Z when changing W")
  - Useful context (e.g., "the evaluation panel is in component X")
---
```

The learnings section helps future iterations avoid repeating mistakes and understand the codebase better.

## Consolidate Patterns

If you discover a **reusable pattern** that future iterations should know, add it to the `## Codebase Patterns` section at the TOP of `$RALPH_RUNTIME_DIR/progress.txt` (create it if it doesn't exist). Only add patterns that are general and reusable, not story-specific details.

## Update AGENTS.md Files

Before committing, check if any edited files have learnings worth preserving in nearby AGENTS.md files:

1. Identify directories with edited files
2. Check for existing AGENTS.md in those directories or parent directories
3. Add valuable learnings if you discovered something future developers/agents should know

Examples of good AGENTS.md additions:
- "When modifying X, also update Y to keep them in sync"
- "This module uses pattern Z for all API calls"
- "Tests require the dev server running on PORT 3000"

## Recovery Mode

If `.session.status == "recovering"`, read the full recovery context from `$RALPH_RUNTIME_DIR/session-state.json` before proceeding. Recovery strategies are defined in the Behavioral Constraints section above.

## Browser Testing (Frontend Stories)

For stories that change UI:

1. Load the `agent-browser` skill
2. Navigate to the relevant page
3. Verify the UI changes work as expected
4. Take a screenshot if helpful for the progress log

## Stop Condition

After completing a user story, check if ALL stories have `passes: true`.

If ALL stories are complete and passing:
- Reply with `<promise>COMPLETE</promise>` and STOP
- The outer loop (ralph.sh or ralph-phases.sh) handles phase transitions automatically

If there are still stories with `passes: false`, end your response normally (another iteration will pick up the next story).

### Spinning Detection

If your last 2-3 iterations involved minimal changes (few files, small edits, no new commits):
- Consider: Is the current story too large? Should it be split?
- Log in `$RALPH_RUNTIME_DIR/progress.txt`: Explain why progress is slow and what the blocker is
- Consider a different approach: Instead of small iterative tweaks, make one decisive change

## Multi-Phase Mode

When running in multi-phase mode (via ralph-phases.sh):
- Focus ONLY on the current phase's stories
- After US-FINAL completes, output `<promise>COMPLETE</promise>`
- ralph-phases.sh will automatically copy the next phase's PRD and start the next loop

## Important Reminders

- Commit frequently
- Keep CI green
- Read the Codebase Patterns section in `$RALPH_RUNTIME_DIR/progress.txt` before starting
