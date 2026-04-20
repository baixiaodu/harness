# Ralph Execution Rules

## Working Directory Rule (CRITICAL)

**All shell commands run from `$PROJECT_DIR` (the project root).**
- ALWAYS prepend `cd "$PROJECT_DIR" && ` before running bash commands
- `$PROJECT_DIR` is set by ralph.sh and exported as an environment variable
- The workspace root has NO `.git/` directory — NEVER run commands from there

## Git Repository Rule (CRITICAL)

**All git operations run inside the current working directory (`projects/$PROJECT_NAME/`).**
- The workspace root has NO `.git/` directory — NEVER run git commands from there
- `git checkout`, `git branch`, `git commit`, `git push` all happen within the project directory
- Never `git clone` — you are working in an existing checkout

## 1:1 Iteration-to-Story

Each Ralph iteration works on exactly ONE user story. Never combine stories. Never skip ahead. One iteration = one story = one commit.

## Design Reference Protocol (CRITICAL)

Before implementing ANY frontend story:
1. Check if a design reference file exists in `projects/$PROJECT_NAME/designs/` (or `assets/`) for this page
2. Read the design reference HTML to understand exact text, colors, layout
3. Match every text string character-for-character
4. Copy assets from the design reference directory to `frontend/public/assets/`

## Browser QA for UI Stories (BLOCKING)

After implementing any story that touches frontend:
1. Navigate to the affected page in browser
2. Open the corresponding design prototype HTML from `projects/$PROJECT_NAME/designs/` in a second tab
3. Compare side-by-side — text content, colors, spacing, layout
4. Take a screenshot → save to `$PROJECT_DIR/screenshots/<story-id>-qa.png`
5. **If mismatches are found: fix them NOW, then re-verify**
6. **Do NOT mark passes: true until browser QA shows zero mismatches**
7. Log Browser QA result in progress.txt
8. Run cleanup after saving: `for ext in "png" "jpg" "jpeg"; do ls -1t "$PROJECT_DIR/screenshots/"*."$ext" 2>/dev/null | tail -n +3 | xargs rm -f; done`

## Visual Fidelity Check (BLOCKING)

For each UI story, verify these are TRUE before passes: true:
- Text content matches character-for-character (company name, slogans, contact info)
- No placeholder text (emoji logos, fake phone numbers, wrong slogans)
- Background images from design used, not CSS gradient placeholders
- Card containers present where Axure shows them
- "More >" links present in section headers
- **If ANY item fails → do NOT mark passes: true → fix and re-check**

## Quality Gate Per Story (ALL must pass)

Before marking ANY story as passes: true:
1. Type-check passes
2. Lint passes
3. Browser QA completed with zero unresolved mismatches (for UI stories)
4. **Any error found during QA must be fixed in the SAME iteration — never defer**
