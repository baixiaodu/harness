---
name: prd
description: "Generate a Product Requirements Document (PRD) for a new feature. Use when explicitly asked to create a PRD document. Triggers on: create a prd, write prd for, write requirements doc, requirements for, spec out. Does NOT trigger on bare 'plan' — universal-plan handles general planning and decomposition."
---

# PRD Generator

Create detailed Product Requirements Documents that are clear, actionable, and suitable for implementation.

---

## The Job

1. Receive a feature description from the user
2. **If context is complete**: skip questions, proceed to Step 2
3. **If context is incomplete**: ask 1-3 essential clarifying questions (with lettered options), then proceed
4. Generate a structured PRD based on answers (or direct context)
5. Save to `projects/$PROJECT_NAME/prd-[feature-name].md`

**Important:** Do NOT start implementing. Just create the PRD.

---

## Step 1: Clarifying Questions

**AUTOMATIC SKIP — no questions needed** when ALL of the following are present in the input:
- Feature title or name
- Description or goal (what to build)
- At least one acceptance criterion or functional requirement
- Project stack context (or the skill was invoked from `/implement` with a task card)

**Questionnaire results from `/implement`** — when `/implement` Step 4.5 (interactive questionnaire) has been completed, the requirements summary serves as confirmed context. Use the confirmed capabilities as the basis for user stories, scope level for depth, and exclusions as Non-Goals. **Skip Step 1 questions** — the questionnaire has already confirmed requirements.

When invoked from `/implement` with a task card (no questionnaire), **ALWAYS skip questions and proceed to Step 2** — the task card provides sufficient context.

Only ask when critical details are genuinely missing AND the user has NOT pre-filled context:

- **Problem/Goal:** What problem does this solve?
- **Core Functionality:** What are the key actions?
- **Scope/Boundaries:** What should it NOT do?
- **Success Criteria:** How do we know it's done?

### Format Questions Like This:

```
1. What is the primary goal of this feature?
   A. Improve user onboarding experience
   B. Increase user retention
   C. Reduce support burden
   D. Other: [please specify]

2. Who is the target user?
   A. New users only
   B. Existing users only
   C. All users
   D. Admin users only

3. What is the scope?
   A. Minimal viable version
   B. Full-featured implementation
   C. Just the backend/API
   D. Just the UI
```

This lets users respond with "1A, 2C, 3B" for quick iteration.

---

## Step 2: PRD Structure

Generate the PRD with these sections:

### 1. Introduction/Overview

Brief description of the feature and the problem it solves.

### 2. Goals

Specific, measurable objectives (bullet list).

### 3. User Stories

#### Frontend PRDs MUST start with a design extraction story

If the PRD includes any frontend/UI work AND design references exist (Axure HTML, Figma, etc.), the FIRST user story must be:

```markdown
### US-000: Extract design tokens and implement base layout from design reference

**Description:** As the agent, I extract exact design tokens (colors, typography, spacing, border radius) and implement base layout components (Header, Navigation, Footer) by reading the design reference files.

**Design Reference:** `<design-dir>/{page}.html` (or the specific design file). `design-dir` is the directory containing design prototype exports (e.g., `design/`, `prototypes/`, `projects/UI/`), auto-discovered by scripts or set via `HARNESS_DESIGN_DIR`.

**Acceptance Criteria:**

- [ ] CSS variables match design reference exactly (primary color, spacing scale, border radius values)
- [ ] Header component text content matches design exactly (company name, system title, English subtitle)
- [ ] Header layout matches: logo position, text alignment, button styling
- [ ] Navigation bar items and order match design
- [ ] Footer text matches design exactly (copyright text)
- [ ] Design assets (images, icons) copied to `frontend/public/assets/`
- [ ] Typecheck/lint passes
- [ ] **[CRITICAL]** Take screenshot and compare against design reference — text content must match character-for-character
```

#### Each UI page story MUST include design reference

```markdown
### US-XXX: [Page Title]

**Design Reference:** `<design-dir>/<specific-page>.html`

**Description:** As a [user], I want [feature] so that [benefit].

**Acceptance Criteria:**

- [ ] Functional criteria...
- [ ] **[Design fidelity]** Page structure, colors, typography, spacing match `<specific-page>.html`
- [ ] Typecheck/lint passes
- [ ] **[CRITICAL]** Verify in browser — take screenshot, compare against design reference HTML
```

**Format:**

```markdown
### US-001: [Title]

**Description:** As a [user], I want [feature] so that [benefit].

**Acceptance Criteria:**

- [ ] Specific verifiable criterion
- [ ] Another criterion
- [ ] Typecheck/lint passes
- [ ] **[UI stories only]** Verify in browser using agent-browser skill
```

**Important:**

- Acceptance criteria must be verifiable, not vague. "Works correctly" is bad. "Button shows confirmation dialog before deleting" is good.
- **For any story with UI changes:** Always include "Verify in browser using agent-browser skill" as acceptance criteria. This ensures visual verification of frontend work.

### 4. Functional Requirements

Numbered list of specific functionalities:

- "FR-1: The system must allow users to..."
- "FR-2: When a user clicks X, the system must..."

Be explicit and unambiguous.

### 5. Non-Goals (Out of Scope)

What this feature will NOT include. Critical for managing scope.

### 6. Design Considerations (Optional)

- UI/UX requirements
- Link to mockups if available
- Relevant existing components to reuse

#### Design Reference Requirement (MANDATORY for Frontend Features)

If the feature involves frontend/UI work, the PRD MUST include:

1. **Design Source**: Path to the design reference file (e.g., `<design-dir>/{page}.html` for Axure prototypes, Figma URL, or screenshot path)
2. **Design Spec Summary**: Key visual elements that must match exactly:
   - Header structure, logo, company name, system title text
   - Navigation bar items and ordering
   - Banner text content, background image source
   - Section titles, content layout (card vs open), more links
   - Footer copyright text
   - Color values (especially primary color like `#B22222`)
   - Typography (font family, sizes, weights)
   - Spacing and padding values
3. **Asset Dependencies**: List of images, icons, or other assets to copy from design files

### 7. Technical Considerations (Optional)

- Known constraints or dependencies
- Integration points with existing systems
- Performance requirements

### 8. Success Metrics

How will success be measured?

- "Reduce time to complete X by 50%"
- "Increase conversion rate by 10%"

### 9. Open Questions

Remaining questions or areas needing clarification.

---

## Writing for Junior Developers

The PRD reader may be a junior developer or AI agent. Therefore:

- Be explicit and unambiguous
- Avoid jargon or explain it
- Provide enough detail to understand purpose and core logic
- Number requirements for easy reference
- Use concrete examples where helpful

---

## Output

- **Format:** Markdown (`.md`)
- **Location:** `projects/$PROJECT_NAME/`
- **Filename:** `prd-[feature-name].md` (kebab-case)

---

## Example PRD

```markdown
# PRD: Task Priority System

## Introduction

Add priority levels to tasks so users can focus on what matters most. Tasks can be marked as high, medium, or low priority, with visual indicators and filtering to help users manage their workload effectively.

## Goals

- Allow assigning priority (high/medium/low) to any task
- Provide clear visual differentiation between priority levels
- Enable filtering and sorting by priority
- Default new tasks to medium priority

## User Stories

### US-001: Add priority field to database

**Description:** As a developer, I need to store task priority so it persists across sessions.

**Acceptance Criteria:**

- [ ] Add priority column to tasks table: 'high' | 'medium' | 'low' (default 'medium')
- [ ] Generate and run migration successfully
- [ ] Typecheck passes

### US-002: Display priority indicator on task cards

**Description:** As a user, I want to see task priority at a glance so I know what needs attention first.

**Acceptance Criteria:**

- [ ] Each task card shows colored priority badge (red=high, yellow=medium, gray=low)
- [ ] Priority visible without hovering or clicking
- [ ] Typecheck passes
- [ ] Verify in browser using agent-browser skill

### US-003: Add priority selector to task edit

**Description:** As a user, I want to change a task's priority when editing it.

**Acceptance Criteria:**

- [ ] Priority dropdown in task edit modal
- [ ] Shows current priority as selected
- [ ] Saves immediately on selection change
- [ ] Typecheck passes
- [ ] Verify in browser using agent-browser skill

### US-004: Filter tasks by priority

**Description:** As a user, I want to filter the task list to see only high-priority items when I'm focused.

**Acceptance Criteria:**

- [ ] Filter dropdown with options: All | High | Medium | Low
- [ ] Filter persists in URL params
- [ ] Empty state message when no tasks match filter
- [ ] Typecheck passes
- [ ] Verify in browser using agent-browser skill

## Functional Requirements

- FR-1: Add `priority` field to tasks table ('high' | 'medium' | 'low', default 'medium')
- FR-2: Display colored priority badge on each task card
- FR-3: Include priority selector in task edit modal
- FR-4: Add priority filter dropdown to task list header
- FR-5: Sort by priority within each status column (high to medium to low)

## Non-Goals

- No priority-based notifications or reminders
- No automatic priority assignment based on due date
- No priority inheritance for subtasks

## Technical Considerations

- Reuse existing badge component with color variants
- Filter state managed via URL search params
- Priority stored in database, not computed

## Success Metrics

- Users can change priority in under 2 clicks
- High-priority tasks immediately visible at top of lists
- No regression in task list performance

## Open Questions

- Should priority affect task ordering within a column?
- Should we add keyboard shortcuts for priority changes?
```

---

## Checklist

Before saving the PRD:

- [ ] Asked clarifying questions with lettered options
- [ ] Incorporated user's answers
- [ ] User stories are small and specific
- [ ] Functional requirements are numbered and unambiguous
- [ ] Non-goals section defines clear boundaries
- [ ] Saved to `projects/$PROJECT_NAME/prd-[feature-name].md`
