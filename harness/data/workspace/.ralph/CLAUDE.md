# Ralph Project Standards

This file contains project-specific standards and reference procedures.
Behavioral constraints (what you must/must not do) are defined in `constraints.yaml`.

## Design Reference Workflow

Before implementing frontend stories:
1. Check if a design reference exists in `projects/$PROJECT_NAME/designs/` (or `assets/`)
2. Read the design reference to understand exact text, colors, layout
3. Match text strings character-for-character
4. Copy assets from the design directory to `frontend/public/assets/`

## Browser QA Procedure

For UI stories:
1. Navigate to the affected page in the browser
2. Open the design prototype HTML in a second tab for side-by-side comparison
3. Compare: text content, colors, spacing, layout
4. Save screenshot to `$PROJECT_DIR/screenshots/<story-id>-qa.png`
5. Fix any mismatches, then re-verify
6. Log the QA result in progress.txt
7. Run cleanup after saving:
   ```bash
   for ext in "png" "jpg" "jpeg"; do
     ls -1t "$PROJECT_DIR/screenshots/"*."$ext" 2>/dev/null | tail -n +3 | xargs rm -f
   done
   ```

## Visual Fidelity Checklist

Verify before completing UI stories:
- Text content matches character-for-character
- No placeholder text (emoji logos, fake phone numbers, wrong slogans)
- Background images from design are used
- Card containers present where design shows them
- Navigation links present in section headers

## Quality Gate Per Story

ALL checks required — any failure means do NOT mark `passes: true` for this story.

1. Project type-check command passes
2. Project lint command passes
3. Browser QA passes (UI/frontend stories) — screenshot matches design with zero unresolved mismatches
4. Every acceptance criterion in the PRD story is verified

**Hard rule**: if ANY check fails, fix it in the SAME iteration. Never mark `passes: true`
with known failures. Never defer bug fixes to the next iteration.

For non-UI stories use `Browser QA: SKIPPED`. `PENDING` is not a valid status — fix
errors now, do not defer.
