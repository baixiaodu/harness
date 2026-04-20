---
name: axure-ui-plan
description: |
  Analyze Axure prototype HTML exports and generate FULL-STACK implementation plan + task breakdown
  covering frontend, backend, integration, and browser automation.
  Framework-agnostic — adapts to the project's actual tech stack.
  TRIGGER when: user mentions Axure, 视觉还原, UI 原型, 原型还原 and asks for plan/proposal first
---

# Axure UI Full-Stack Implementation Plan

Convert Axure prototype HTML exports into a production-ready full-stack implementation plan.
Framework-agnostic: adapts to whatever tech stack the target project uses.

## Git Repository Rule (CRITICAL)

**All git operations run inside `projects/$PROJECT_NAME/` — NEVER at the workspace root.**
- The workspace root (`workspace/`) has NO `.git/` directory
- Each project is an independent git repository at `projects/$PROJECT_NAME/`
- All branches, commits, merges happen within the project directory

## Core Rule

**This skill is PLANNING ONLY. It must NEVER write code, create files, or spawn execution agents.**
The sole output is a plan document + a confirmation question. Execution happens via `/implement` skill after explicit user approval.

## Workflow

```
1. Locate Axure HTML files (scan provided path or common dirs: design/, UI/, prototypes/, etc.)
   │
2. Analyze pages (count, categorize by filename patterns, gauge complexity via line count)
   │
3. Extract design tokens (colors, spacing, typography, shadows, radii)
   │
4. Identify reusable components (header, nav, cards, tables, forms, modals, sidebar)
   │
5. Derive data model from pages (lists → entities, forms → CRUD, auth → user table)
   │
6. Derive API surface (what data does each page need? what actions can users take?)
   │
7. Detect roles/permissions (public pages vs. logged-in vs. admin vs. enterprise)
   │
8. Generate full-stack implementation plan
   │   ├── Phase 1: Infrastructure (backend scaffold, frontend scaffold, DB, CORS)
   │   ├── Phase 2: Auth module (login, register, session/JWT)
   │   ├── Phase 3: P0 pages + APIs + E2E (core user journey)
   │   ├── Phase 4: P1 pages + APIs + E2E (secondary features)
   │   ├── Phase 5: Specialized modules + APIs + E2E
   │   ├── Phase 6: Full-chain integration test
   │   └── Phase 7: Visual QA (pixel match vs. Axure prototypes)
   │
9. Create task breakdown (each phase: backend + frontend + UI compare + integration + E2E)
   │
10. Wait for user confirmation → revise if needed
    │
11. After explicit confirmation ("go ahead", "start", "looks good"):
    ├── Generate projects/.ralph/phases/manifest.json (phase list, titles, branch names)
    ├── Generate projects/.ralph/phases/phase-N-plan.md for each phase (markdown plan, NOT prd.json)
    └── Trigger /implement (detects manifest → launches Ralph in multi-phase mode)
        └── ralph-phases.sh converts phase-N-plan.md → phase-N-prd.json on-demand when each phase starts
```

## Instructions

### 1. Locate & Scan

```bash
# Try user-provided path first, then fall back to common locations
ls -la <design-dir>/*.html 2>/dev/null | wc -l
ls -la src/prototypes/*.html 2>/dev/null | wc -l
find . -name "*.html" -path "*axure*" -o -name "*.html" -path "*prototype*" 2>/dev/null
wc -l <files> | sort -n    # gauge complexity
```

### 2. Analyze Pages

**Categorize by filename patterns** (adapt to what you find):
- `login*`, `signin*`, `auth*` → Auth module
- `main*`, `home*`, `index*` → Public landing pages
- `dashboard*`, `admin*`, `sys*`, `manage*` → Admin/management
- `ent*`, `org*`, `company*`, `biz*` → Business/enterprise module
- `user*`, `person*`, `profile*`, `account*` → User personal center
- `*detail*`, `*form*`, `*edit*` → CRUD forms
- `*list*`, `*table*`, `*grid*` → Data listing pages

**For each page, extract four dimensions:**

| Dimension | What to look for | Maps to |
|-----------|-----------------|---------|
| Visual | colors, fonts, spacing, borders, shadows, radii | Design tokens, CSS variables |
| Data | tables, lists, cards, forms, search bars | Entities, DB schema |
| Interactions | tab switching, modals, dropdowns, pagination | API endpoints, state management |
| Access | visible to all? login required? role-specific? | RBAC, route guards |

### 3. Derive Backend Requirements

**From pages → entities:**
- Every form submission → an entity with CRUD operations
- Every data table → a queryable entity with filter/pagination
- Every status tag → an enum/state machine
- Every file upload → storage strategy

**From interactions → APIs:**
- "More" button → paginated list endpoint
- Tab switch → filter parameter on same endpoint
- Save/Submit → POST/PATCH endpoint with validation
- Delete with confirm → soft delete endpoint

**From page access → RBAC:**
- Public pages (no auth) → `@Public()` decorator
- User-only pages → `@Auth()` guard
- Role-specific pages → `@Roles('admin')`, `@Roles('enterprise')` guards

### 4. Generate Plan

Output structure (fill with actual content from the analysis):

```markdown
# Axure UI Full-Stack Implementation Plan

## Overview
- **Total Pages**: N HTML files
- **Priority Breakdown**: P0: X (core path), P1: Y (secondary), P2: Z (admin/specialized)
- **Estimated Iterations**: N
- **Tech Stack**: [detect from existing project or ask user]

## Design Tokens
| Token | Value | Usage |
|-------|-------|-------|
| (extracted from :root CSS vars) | | |

## Reusable Components
| Component | Page Coverage | Description |
|-----------|--------------|-------------|
| (common patterns across pages) | | |

## Data Model
- **Entity**: fields (from forms, tables, state tags)
- **Relationships**: FK, 1:N, M:N (from navigation, cross-references)

## API Surface
# Public
# Authenticated (user)
# Role-based (admin, etc.)
(Derive from page data requirements)

## Phase 1: Infrastructure
- Backend: [framework] scaffold + ORM + DB + cache + auth strategy
- Frontend: [framework] scaffold + UI library + state management + router + HTTP client
- Integration: CORS, dev proxy, health check
- DevOps: docker-compose for local dev

## Phase 2: Auth Module (Backend + Frontend + E2E)
- Backend: user entity, login, register, session/token, captcha (if present)
- Frontend: login page, register page, auth interceptors
- E2E: register → login → token lifecycle

## Phase 3: P0 Pages (Core User Journey)
- Pages: [list core pages]
- Backend: [corresponding CRUD]
- E2E: [complete core path]

## Phase 4: P1 Pages (Secondary Features)
- Pages: [list secondary pages]
- Backend: [corresponding APIs]
- E2E: [secondary user flows]

## Phase 5: Specialized Modules
- Pages: [admin, enterprise, or other role-specific pages]
- Backend: [role-based APIs, RBAC enforcement]
- E2E: [permission isolation, role-specific flows]

## Phase 6: Full-Chain Integration Test
- Browser automation: Playwright / Puppeteer / Cypress
- Critical path: end-to-end user journey across all modules
- Permission matrix: every role × every page = expected access/denied
- Edge cases: validation failures, rate limits, concurrent access

## Phase 7: Visual QA & Polish
- Screenshot comparison: implementation vs. Axure prototype
- Target: pixelmatch < 2% (or project-defined threshold)
- Performance budget: [LCP, FCP targets]
- Responsive: [if mobile support required]

## E2E Test Matrix
| Scenario | Steps | Verification |
|----------|-------|-------------|
| Core flow | [from registration to primary action] | Status propagates end-to-end |
| Exception flows | [invalid input, limits, auth failures] | Error handling, API rejections |
| Permission isolation | [each role accessing all pages] | 403/redirect enforcement |
| Visual regression | [each page vs. prototype] | pixelmatch < threshold |

## Project Structure
(adapt to existing project conventions)
```

**Phase planning rules:**
- **P0 = Happy path**: what the primary user does from entry to core action completion
- **P1 = Secondary path**: features that support but don't block the core flow
- **P2+ = Specialized**: admin panels, reporting, settings, role-specific views
- Each phase delivers: backend API → frontend page → **UI compare & fix** → integration → E2E test

### 4b. Frontend UI Compare & Update Loop (MANDATORY per page)

**Rule: Every frontend page implementation MUST pass through the UI compare loop before the phase can advance.**
This is NOT optional polish work — it is a first-class step in the implementation pipeline.

```
Frontend page implemented
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 1: Capture Reference (Axure Prototype)    │
│  - Open Axure HTML in browser at 1920px width   │
│  - Scroll-capture full page → axure-{page}.png  │
│  - Capture key states (hover, active, modal)    │
└─────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 2: Capture Implementation                 │
│  - Open dev server page at same 1920px width    │
│  - Scroll-capture full page → impl-{page}.png   │
│  - Capture same key states as Step 1            │
└─────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 3: Diff & Categorize Discrepancies        │
│  - Use pixelmatch or visual diff tool           │
│  - Classify each discrepancy by severity:       │
│    P0 CRITICAL: Layout broken, missing elements │
│    P1 MAJOR: Color/size/font wrong, spacing off │
│    P2 MINOR: Shadow depth, border-radius px     │
│    P3 NICE-TO-HAVE: Micro-animations, transitions│
└─────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 4: Fix Loop (until P0+P1 = 0)            │
│  - Fix ALL P0 and P1 discrepancies              │
│  - P2 tracked in backlog (fix if time permits)  │
│  - P3 logged for future polish sprint           │
│  - Re-capture → re-diff → verify improvement    │
│  - Repeat until no P0/P1 remain                 │
└─────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 5: Record & Advance                       │
│  - Log final diff score in PRD user story       │
│  - Save diff screenshots to projects/$PROJECT_NAME/.ui-diff/ directory │
│  - Mark user story as passes: true              │
│  - Advance to next page or phase                │
└─────────────────────────────────────────────────┘
```

**Discrepancy tracking file** (per phase, auto-generated):

```json
// projects/$PROJECT_NAME/.ui-diff/phase-N-{page}-diff.json
{
  "page": "{page}.html",
  "axureScreenshot": "projects/$PROJECT_NAME/.ui-diff/axure-{page}.png",
  "implScreenshot": "projects/$PROJECT_NAME/.ui-diff/impl-{page}.png",
  "diffImage": "projects/$PROJECT_NAME/.ui-diff/diff-{page}.png",
  "pixelDiffPercent": 0.8,
  "discrepancies": [
    {
      "severity": "P0",
      "type": "missing-element",
      "description": "Sidebar '我的通知' menu item not rendered",
      "fixed": true
    },
    {
      "severity": "P1",
      "type": "color-mismatch",
      "description": "Card shadow uses 0 4px 12px instead of 0 4px 20px",
      "fixed": true
    },
    {
      "severity": "P2",
      "type": "spacing",
      "description": "Tips box padding 15px vs Axure 20px",
      "fixed": false,
      "backlog": true
    }
  ],
  "passedAt": "2026-04-12T10:30:00Z"
}
```

**Checklist items to extract per page from Axure HTML:**

For each page, generate a `projects/$PROJECT_NAME/.ui-diff/{page}-checklist.json` during plan generation:

```json
{
  "page": "{page}.html",
  "axureFile": "<design-dir>/{page}.html",
  "checks": [
    { "category": "color", "rule": "--primary-color = {primary-color}", "selector": ".btn-primary, .menu-item.active" },
    { "category": "spacing", "rule": "content-card padding = {padding-value}", "selector": ".content-card" },
    { "category": "typography", "rule": "font-family = {font-family}", "selector": "body" },
    { "category": "shadow", "rule": "0 4px {shadow-blur}px rgba(0,0,0,0.08)", "selector": ".content-card, .sidebar" },
    { "category": "radius", "rule": "border-radius = {radius-value}", "selector": ".sidebar, .content-card" },
    { "category": "layout", "rule": "sidebar width = {sidebar-width}, content flex: 1", "selector": ".main-wrapper" },
    { "category": "element", "rule": "{N} sidebar items present", "selector": ".menu-item" },
    { "category": "element", "rule": "{N} action buttons", "selector": ".btn-bar .btn" },
    { "category": "element", "rule": "tips box with {N} numbered items", "selector": ".tips-box p" },
    { "category": "interaction", "rule": "modal opens on 创建按钮 click", "selector": "#createModal" }
  ]
}
```

**Integration into phase user stories:**

Every frontend page user story MUST include the UI compare step:

```json
{
  "id": "US-005",
  "title": "Implement {page-name} page with 1:1 visual fidelity",
  "description": "Build {page-name}.html from Axure prototype",
  "acceptanceCriteria": [
    "All UI elements match Axure prototype (pixelmatch < 2%)",
    "All P0 and P1 visual discrepancies resolved",
    "Design tokens (--primary-color, --radius-main, etc.) used consistently",
    "Responsive at 1920px breakpoints",
    "projects/$PROJECT_NAME/.ui-diff/{page-name}-diff.json shows pixelDiffPercent < 2"
  ],
  "priority": 1,
  "passes": false
}
```

### 5. HARD STOP: Wait for Confirmation

**CRITICAL: After outputting the plan, STOP. Do NOT write any code. Do NOT spawn agents. Do NOT create tasks.**

Required behavior:
1. Output the complete plan (as shown in section 4)
2. Ask: "Confirm this plan, or would you like to modify it?"
3. Wait for user response
4. If user requests changes → revise the plan, then ask again
5. Only after explicit user confirmation ("go ahead", "looks good", "start") → trigger `/implement` skill

**Violation: If the model writes code, creates files, or spawns agents before user confirmation, it has NOT followed this skill.**

## Memory Protocol

**Log** — append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:

```markdown
## Axure-UI-Plan — HH:MM UTC
- **Result**: Full-stack plan generated for N pages (M entities, K APIs, J E2E scenarios)
- **Action**: Awaiting user confirmation before /implement
- **Observation**: [one sentence]
```

## Phase Orchestration

### Multi-phase auto-continue

The `/axure-ui-plan` skill generates a **phase manifest** + per-phase PRDs after user confirmation.
Ralph runs all phases sequentially in a single tmux session — no manual trigger needed between phases.

### How it works

1. `/axure-ui-plan` analyzes pages → generates plan (with UI compare checklists) → waits for user confirmation
2. User confirms → skill generates:
   - `projects/.ralph/phases/manifest.json` — phase list with titles, descriptions, page refs
   - `projects/.ralph/phases/phase-N-plan.md` for each phase (markdown plan with user stories — NOT prd.json)
   - `projects/$PROJECT_NAME/.ui-diff/{page}-checklist.json` for each page in the phase (visual verification checklist)
2b. **Resolve $PROJECT_NAME** — the project that will contain the implementation:
   - Scan `projects/*/` for directories with `.git` AND (`backend/` OR `frontend/` OR `package.json`)
   - CRITICAL: directories containing ONLY HTML prototypes (like `UI/`) are design references, NOT projects
   - If multiple projects exist, use the one with the most recent `.git` activity
   - If no project found, FATAL — ask user which project to target

2c. **Copy Ralph execution scripts** (if `projects/$PROJECT_NAME/.ralph/ralph.sh` does not exist):
   - Copy `.ralph/ralph.sh` → `projects/$PROJECT_NAME/.ralph/ralph.sh`
   - Copy `.ralph/ralph-phases.sh` → `projects/$PROJECT_NAME/.ralph/ralph-phases.sh`
   - Copy `.ralph/ralph-state.sh` → `projects/$PROJECT_NAME/.ralph/ralph-state.sh`
   - Copy `.ralph/ralph-recovery.sh` → `projects/$PROJECT_NAME/.ralph/ralph-recovery.sh`
   - Copy `.ralph/CLAUDE.md` → `projects/$PROJECT_NAME/.ralph/CLAUDE.md`
   - Copy `.ralph/AGENTS.md` → `projects/$PROJECT_NAME/.ralph/AGENTS.md`
   - Copy `.ralph/prompt.md` → `projects/$PROJECT_NAME/.ralph/prompt.md`
   - **Why**: Each project must be self-contained with its own Ralph execution environment. The tmux session runs `./ralph.sh` from within the project directory.
3. `/implement` detects manifest → launches Ralph with `--manifest` flag
4. Ralph loop (per phase, managed by `ralph-phases.sh`):
   - Reads manifest, starts at phase 1
   - **On-demand**: converts `phase-1-plan.md` → `phase-1-prd.json` → copies to `projects/$PROJECT_NAME/.ralph/prd.json`
   - **Backend stories** → implement APIs → tests pass
   - **Frontend stories** → implement page → **UI compare loop** (capture → diff → fix → re-diff) → visual pass
   - **E2E stories** → end-to-end flow verification
   - All stories pass → US-FINAL archives + creates branch
   - Increments phase counter, converts next `phase-N-plan.md` → `prd.json`
   - Resets progress for new phase, continues
   - After final phase → exits cleanly
5. All phases complete → single feature branch with MERGE_REQUEST.md + `projects/$PROJECT_NAME/.ui-diff/` evidence → CI verify → done

### Manifest format

```json
{
  "planTitle": "Axure UI Full-Stack Implementation",
  "totalPhases": 5,
  "currentPhase": 1,
  "phases": [
    {
      "number": 1,
      "title": "Infrastructure & Design Tokens",
      "description": "Backend scaffold, frontend scaffold, DB setup, extract design tokens from Axure prototypes",
      "pages": [],
      "branchName": "feat/axure-ui-phase-1-infrastructure"
    },
    {
      "number": 2,
      "title": "Auth Module",
      "description": "Login, register, session management, captcha",
      "pages": ["{auth-page}.html"],
      "branchName": "feat/axure-ui-phase-2-auth"
    },
    {
      "number": 3,
      "title": "P0 Core Pages",
      "description": "Main dashboard, portal homepage, personal center",
      "pages": ["{dashboard-page}.html", "{landing-page}.html"],
      "branchName": "feat/axure-ui-phase-3-p0-pages"
    }
  ]
}
```

### Per-phase plan format

Each `phase-N-plan.md` is a **markdown file** (NOT JSON) with structured story headings.
`ralph-phases.sh` converts it to `phase-N-prd.json` on-demand when the phase starts.

```markdown
# Phase N: [title]
Branch: feat/axure-ui-phase-N-[slug]

## US-001: [Story title]
[One-sentence description]
- Acceptance criterion 1
- Acceptance criterion 2
- Acceptance criterion 3

## US-002: [Story title]
[One-sentence description]
- Acceptance criterion 1
- Acceptance criterion 2
```

The converter in `ralph-phases.sh` extracts:
- `#` / `##` headings as story titles
- `- ` list items as acceptance criteria
- Story ordering as priority

### Deriving user stories from plan

For each phase, generate stories based on page count and complexity:
- **Infrastructure phase**: backend scaffold, frontend scaffold, design tokens, DB setup
- **Auth phase**: login page, register page, session/token API, validation
- **Page phase**: 1-2 stories per page (backend API + frontend implementation + **UI compare loop**)
- **E2E stories**: one per phase for the critical path

**Frontend page stories MUST include UI compare acceptance criteria:**
```json
{
  "acceptanceCriteria": [
    "Page renders and matches Axure prototype at 1920px width",
    "pixelmatch diff < 2% (axure-{page}.png vs impl-{page}.png)",
    "All P0 (broken layout, missing elements) discrepancies fixed",
    "All P1 (color, size, font, spacing) discrepancies fixed",
    "Design token variables used (no hardcoded colors/sizes)",
    "projects/$PROJECT_NAME/.ui-diff/{page}-diff.json generated with pass status"
  ]
}
```

Each story should be completable in a single Ralph iteration (~10 minutes of work).
Complex pages with heavy UI compare may need 2-3 iterations (implement → compare → fix → re-compare).

### Single-phase fallback

If only one phase is needed (no manifest), Ralph runs in single-phase mode as before.
The manifest is optional — its presence triggers multi-phase mode.
