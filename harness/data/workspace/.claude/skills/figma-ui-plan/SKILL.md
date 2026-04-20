---
name: figma-ui-plan
description: |
  Analyze Figma design files via API and generate FULL-STACK implementation plan + task breakdown
  covering frontend (UniApp/Vue3/React Native/etc.), backend, integration, and mobile visual QA.
  Framework-agnostic — adapts to the project's actual tech stack.
  TRIGGER when: user provides Figma URL/fileKey, mentions Figma 设计还原, UI设计, 移动端设计,
  Liquid Glass, or asks to convert Figma designs into implementation plan
---

# Figma UI Full-Stack Implementation Plan

Convert Figma design files into a production-ready mobile app implementation plan.
Framework-agnostic: adapts to whatever tech stack the target project uses (UniApp, React Native, Flutter, native, etc.).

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
1. Parse Figma input (URL → extract fileKey + nodeId, or direct fileKey + nodeId + token)
   │
2. Fetch Figma API data (styles, components, nodes, design tokens)
   │
3. Analyze pages/frames (count, categorize by name patterns, gauge complexity)
   │
4. Extract design tokens (colors, spacing, typography, shadows, radii, effects)
   │
5. Identify reusable components (TabBar, Toolbar, Cards, Lists, Forms, Buttons, Modals)
   │
6. Derive data model from screens (lists → entities, forms → CRUD, auth → user table)
   │
7. Derive API surface (what data does each screen need? what actions can users take?)
   │
8. Detect roles/flows (guest → logged-in → member, device-bound → synced)
   │
9. Generate full-stack implementation plan
   │   ├── Phase 1: Infrastructure (backend scaffold, app scaffold, DB, design tokens)
   │   ├── Phase 2: Auth module (login, register, onboarding, JWT)
   │   ├── Phase 3: P0 screens + APIs + Visual QA (core user journey)
   │   ├── Phase 4: P1 screens + APIs + Visual QA (secondary features)
   │   ├── Phase 5: Specialized modules + APIs + Visual QA
   │   ├── Phase 6: Full-chain integration test + BLE/device integration
   │   └── Phase 7: Visual QA (pixel match vs. Figma exports at target viewport)
   │
10. Create task breakdown (each phase: backend + frontend + UI compare + integration + E2E)
    │
11. Wait for user confirmation → revise if needed
    │
12. After explicit confirmation ("go ahead", "start", "looks good"):
        ├── Generate projects/.ralph/phases/manifest.json (phase list, titles, branch names)
        ├── Generate projects/.ralph/phases/phase-N-plan.md for each phase (markdown plan)
        └── Trigger /implement (detects manifest → launches Ralph in multi-phase mode)
            └── ralph-phases.sh converts phase-N-plan.md → phase-N-prd.json on-demand
```

## Instructions

### 1. Parse Figma Input

```bash
# Extract fileKey and nodeId from Figma URL
# URL format: https://www.figma.com/design/<fileKey>/<name>?node-id=<nodeId>
# nodeId format in URL: 618-19737 → API format: 618%3A19737

FILE_KEY="kDl6mhgraF9MJZo82LztMr"
NODE_IDS="618:19737,154:3440,125:1834"  # comma-separated, colon format

# Fetch file structure
curl -s "https://api.figma.com/v1/files/$FILE_KEY" \
  -H "X-Figma-Token: $FIGMA_TOKEN"

# Fetch specific nodes
curl -s "https://api.figma.com/v1/files/$FILE_KEY/nodes?ids=$(echo $NODE_IDS | tr ':' '%3A' | tr ',' '%2C')" \
  -H "X-Figma-Token: $FIGMA_TOKEN"

# Fetch styles
curl -s "https://api.figma.com/v1/files/$FILE_KEY/styles" \
  -H "X-Figma-Token: $FIGMA_TOKEN"

# Export images for visual QA baseline
curl -s "https://api.figma.com/v1/images/$FILE_KEY?ids=$ENCODED_IDS&format=png&scale=2" \
  -H "X-Figma-Token: $FIGMA_TOKEN"
```

### 2. Analyze Pages/Frames

**Categorize by Figma canvas/frame name patterns** (adapt to what you find):

| Pattern | Module | Example |
|---------|--------|---------|
| `登录*`, `login*`, `auth*` | Auth module | 登录页-验证码登录 |
| `首页*`, `home*`, `index*`, `main*` | Core landing | 首页-游客模式, 首页 |
| `个人中心*`, `profile*`, `me*`, `我的*` | Personal center | 个人中心-demo |
| `设备*`, `device*` | Device management | 设备-暂未绑定设备 |
| `权益*`, `benefit*` | Benefits/services | 我的权益 |
| `运动*`, `sport*`, `exercise*` | Sports module | 首页-运动模式 |
| `健康*`, `health*` | Health metrics | 首页-心率, 首页-睡眠监测 |
| `消息*`, `message*`, `notification*` | Messages | 个人中心-暂无消息 |
| `通用组件*`, `common*`, `component*` | Shared components | Button, Tab Bar, Text Field |
| `完善信息*`, `onboard*`, `setup*` | Onboarding | 完善信息-基础信息 |

**For each screen/frame, extract four dimensions:**

| Dimension | What to look for in Figma | Maps to |
|-----------|--------------------------|---------|
| Visual | fills, strokes, effects, cornerRadius, opacity, blendMode | Design tokens, CSS variables, SCSS mixins |
| Data | text content, list items, card fields, form inputs | Entities, DB schema, API response shapes |
| Interactions | component properties, variants, prototype links | Component states, event handlers, navigation |
| Access | guest screen? logged-in screen? device-required? | Auth guards, feature flags, route guards |

### 3. Extract Design Tokens from Figma

**Colors** — from `styles` API + node `fills`:
```json
{
  "color-tokens": {
    "bg-main": "#F2F2F7",
    "n20": "#F5F5F5",
    "n80": "#898989",
    "n130": "#383838",
    "p40": "#5CB756",
    "p80": "#3CCC3E",
    "t60": "#0083FF"
  }
}
```

**Typography** — from node `style` properties:
```json
{
  "typography": {
    "h1": { "fontSize": 27, "fontWeight": 700, "lineHeight": 34 },
    "h2": { "fontSize": 22, "fontWeight": 600, "lineHeight": 28 },
    "body": { "fontSize": 16, "fontWeight": 400, "lineHeight": 22 },
    "caption": { "fontSize": 13, "fontWeight": 400, "lineHeight": 18 },
    "label": { "fontSize": 11, "fontWeight": 400, "lineHeight": 16 }
  }
}
```

**Spacing** — from frame `padding`, `itemSpacing`, `absoluteBoundingBox`:
```json
{
  "spacing": {
    "xs": 4, "sm": 8, "md": 12, "lg": 16,
    "xl": 20, "2xl": 24, "3xl": 32
  }
}
```

**Effects** — from node `effects` (shadows, blurs):
```json
{
  "effects": {
    "liquid-glass": {
      "backdropBlur": 20,
      "bgOpacity": 0.7,
      "borderColor": "rgba(255,255,255,0.3)",
      "borderRadius": 20
    },
    "card-shadow": {
      "type": "DROP_SHADOW",
      "offset": { "x": 0, "y": 4 },
      "blur": 12,
      "spread": 0,
      "color": "rgba(0,0,0,0.08)"
    }
  }
}
```

**Radii** — from node `cornerRadius`:
```json
{
  "radii": {
    "sm": 8, "md": 12, "lg": 16, "xl": 20, "2xl": 24, "full": 999
  }
}
```

### 4. Identify Reusable Components from Figma

**From COMPONENT_SET nodes** — these are Figma's variant groups. Each COMPONENT_SET maps to a frontend component:

| Figma COMPONENT_SET | Frontend Component | Properties → Props |
|---------------------|-------------------|-------------------|
| `tab切换` | `TabBar.vue` | activeTab, tabs[] |
| `Button - Liquid Glass` | `GlassButton.vue` | variant, loading, disabled |
| `Text Field` | `GlassInput.vue` | placeholder, value, error |
| `Toolbar - Bottom` | `TabBar.vue` | (same as tab切换) |
| `状态` | `StatusBadge.vue` | status, size |
| `每日活动记录` | `ActivityRing.vue` | calories, steps, duration |
| `iOS Time & Date Picker` | `DateTimePicker.vue` | mode, value |

**From repeated frame patterns** — identify structural components:
- Frame containing icon + text + chevron → `MenuItem.vue`
- Frame with image + overlay + text → `HeroCard.vue`
- Frame with avatar + name + subtitle → `ProfileHeader.vue`

### 5. Derive Backend Requirements

**From screens → entities:**
- Every form/screen → an entity with CRUD operations
- Every data list (health metrics, sport records) → a queryable entity with filter/pagination
- Every status indicator → an enum/state machine
- Every device card → device entity with BLE sync state
- Every benefit card → benefit catalog + user entitlement mapping

**From interactions → APIs:**
- Tab switch (日/周/月) → `?view=day|week|month` parameter
- Pull-to-sync → `POST /api/devices/:id/sync`
- "开始运动" → `POST /api/sports/start`
- "绑定设备" → `POST /api/devices/bind`
- Toggle switch (低电量提醒) → `PUT /api/devices/:id/settings`

**From screen access → RBAC:**
- 游客模式 (guest) screens → no auth required, limited data
- 登录 (logged-in) screens → JWT required
- 家庭成员 (family) screens → family membership check
- 管理员 (admin) screens → role-based access

### 6. Generate Plan

Output structure (fill with actual content from the Figma analysis):

```markdown
# Figma UI Full-Stack Implementation Plan

## Overview
- **Design Source**: Figma file key, N canvases, M frames
- **Total Screens**: N unique screens (after deduplication)
- **Priority Breakdown**: P0: X (core path), P1: Y (secondary), P2: Z (specialized)
- **Target Viewport**: {width}x{height} (from Figma frame dimensions)
- **Tech Stack**: [detect from existing project or ask user]

## Design Tokens
| Token | Value | Source | Usage |
|-------|-------|--------|-------|
| (extracted from Figma styles) | | | |

## Reusable Components
| Component | Figma Source | Screen Coverage | Description |
|-----------|-------------|-----------------|-------------|
| (from COMPONENT_SET nodes) | | | |

## Data Model
- **Entity**: fields (from screen content, forms, lists)
- **Relationships**: FK, 1:N, M:N (from navigation, cross-screen references)

## API Surface
# Public (guest mode)
# Authenticated (user)
# Device (BLE sync proxy)
(Derive from screen data requirements)

## Phase 1: Infrastructure
- Backend: [framework] scaffold + ORM + DB + cache + auth strategy
- Frontend: [framework] scaffold + state management + router + HTTP client
- Design: design tokens, base components (TabBar, GlassButton, GlassCard)
- Integration: CORS, dev proxy, health check
- DevOps: docker-compose for local dev

## Phase 2: Auth Module (Backend + Frontend + E2E)
- Backend: user entity, login, register, session/token
- Frontend: login screens, onboarding/complete-info screens
- E2E: register → login → token lifecycle → onboarding

## Phase 3: P0 Screens (Core User Journey)
- Screens: [list core screens from Figma]
- Backend: [corresponding CRUD + health data APIs]
- E2E: [complete core path: home → metrics → detail]
- Visual QA: [Figma export vs. implementation per screen]

## Phase 4: P1 Screens (Secondary Features)
- Screens: [list secondary screens]
- Backend: [corresponding APIs: benefits, family, messages]
- E2E: [secondary user flows]
- Visual QA: [Figma export vs. implementation per screen]

## Phase 5: Specialized Modules
- Screens: [device management, settings, admin screens]
- Backend: [device APIs, OTA, BLE sync proxy, RBAC]
- E2E: [device bind → sync → data flow]
- Visual QA: [Figma export vs. implementation]

## Phase 6: Full-Chain Integration Test
- Device simulation: mock BLE data → app → server → response
- Critical path: end-to-end user journey across all modules
- Permission matrix: guest → user → family member → admin
- Edge cases: offline mode, sync failures, invalid tokens

## Phase 7: Visual QA & Polish
- Figma export baseline: export all screens as PNG@2x at target viewport
- Screenshot comparison: implementation vs. Figma export
- Target: pixelmatch < 2% (or project-defined threshold)
- Special effects: Liquid Glass backdrop-blur fidelity check
- Performance: scroll performance at 60fps, image lazy loading

## E2E Test Matrix
| Scenario | Steps | Verification |
|----------|-------|-------------|
| Core flow | guest → login → view health data | Status propagates end-to-end |
| Device flow | scan → bind → sync → view data | BLE proxy works, data persisted |
| Exception flows | invalid input, offline, auth failures | Error handling, graceful degradation |
| Permission isolation | guest/user/family accessing all screens | Correct access/denial |
| Visual regression | each screen vs. Figma export | pixelmatch < threshold |

## Project Structure
(adapt to existing project conventions)
```

**Phase planning rules:**
- **P0 = Happy path**: what the primary user does from app open to core action (view health data, start sport)
- **P1 = Secondary path**: features that support but don't block the core flow (benefits, messages, family)
- **P2+ = Specialized**: device settings, admin panels, OTA updates, system permissions
- Each phase delivers: backend API → frontend screen → **Visual QA loop** → integration → E2E test

### 6b. Frontend Visual QA Loop (MANDATORY per screen)

**Rule: Every frontend screen implementation MUST pass through the Visual QA loop before the phase can advance.**
This is NOT optional polish work — it is a first-class step in the implementation pipeline.

```
Frontend screen implemented
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 1: Capture Reference (Figma Export)       │
│  - Export Figma frame as PNG@2x at design size   │
│  - Use Figma API: /images/{fileKey}?ids=...      │
│  - Save to projects/$PROJECT_NAME/.visual-qa/    │
│  - Key states: default, empty, loading, error    │
└─────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────┐
│  STEP 2: Capture Implementation                 │
│  - Run app on target viewport (375/390/430px)   │
│  - Screenshot full screen → impl-{screen}.png   │
│  - Capture same key states as Step 1            │
│  - Use Playwright / Puppeteer / device simulator│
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
│  - Save diff screenshots to .visual-qa/         │
│  - Mark user story as passes: true              │
│  - Advance to next screen or phase              │
└─────────────────────────────────────────────────┘
```

**Discrepancy tracking file** (per phase, auto-generated):

```json
// projects/$PROJECT_NAME/.visual-qa/phase-N-{screen}-diff.json
{
  "screen": "{screen-name}",
  "figmaNodeId": "618:19737",
  "figmaExport": "projects/$PROJECT_NAME/.visual-qa/figma-{screen}.png",
  "implExport": "projects/$PROJECT_NAME/.visual-qa/impl-{screen}.png",
  "diffImage": "projects/$PROJECT_NAME/.visual-qa/diff-{screen}.png",
  "pixelDiffPercent": 0.8,
  "viewport": "390x844",
  "discrepancies": [
    {
      "severity": "P0",
      "type": "missing-element",
      "description": "TabBar '权益' icon not rendered",
      "fixed": true
    },
    {
      "severity": "P1",
      "type": "glass-effect",
      "description": "Liquid Glass blur is 10px instead of Figma 20px",
      "fixed": true
    },
    {
      "severity": "P2",
      "type": "spacing",
      "description": "Card padding 14px vs Figma 16px",
      "fixed": false,
      "backlog": true
    }
  ],
  "passedAt": "2026-04-17T10:30:00Z"
}
```

**Checklist items to extract per screen from Figma:**

For each screen, generate a `projects/$PROJECT_NAME/.visual-qa/{screen}-checklist.json` during plan generation:

```json
{
  "screen": "首页-游客模式",
  "figmaNodeId": "216:4359",
  "viewport": { "width": 390, "height": 844 },
  "checks": [
    { "category": "color", "rule": "background = #F2F2F7", "selector": ".page-home" },
    { "category": "glass", "rule": "TabBar backdrop-filter: blur(20px)", "selector": ".tab-bar" },
    { "category": "glass", "rule": "card bg rgba(255,255,255,0.7) + blur", "selector": ".health-card" },
    { "category": "spacing", "rule": "card padding = 16px", "selector": ".health-card" },
    { "category": "typography", "rule": "title fontSize = 27px, weight 700", "selector": ".page-title" },
    { "category": "radius", "rule": "card borderRadius = 20px", "selector": ".health-card" },
    { "category": "element", "rule": "4 TabBar items present", "selector": ".tab-bar-item" },
    { "category": "element", "rule": "3 activity rings (热量/步数/时长)", "selector": ".activity-ring" },
    { "category": "element", "rule": "4 quick-service buttons", "selector": ".quick-service" },
    { "category": "element", "rule": "tourist banner visible", "selector": ".tourist-banner" },
    { "category": "interaction", "rule": "Tab switching updates active state", "selector": ".tab-bar" },
    { "category": "effect", "rule": "scroll edge gradient at top/bottom", "selector": ".scroll-edge" }
  ]
}
```

**Integration into phase user stories:**

Every frontend screen user story MUST include the Visual QA step:

```json
{
  "id": "US-005",
  "title": "Implement {screen-name} with 1:1 visual fidelity to Figma",
  "description": "Build {screen-name} screen from Figma design (node: {nodeId})",
  "acceptanceCriteria": [
    "All UI elements match Figma design (pixelmatch < 2%)",
    "All P0 and P1 visual discrepancies resolved",
    "Design tokens (--color-bg-main, --glass-blur, etc.) used consistently",
    "Liquid Glass effect: backdrop-filter blur matches Figma spec",
    "Target viewport {width}x{height} rendering verified",
    "projects/$PROJECT_NAME/.visual-qa/{screen-name}-diff.json shows pixelDiffPercent < 2"
  ],
  "priority": 1,
  "passes": false
}
```

### 7. HARD STOP: Wait for Confirmation

**CRITICAL: After outputting the plan, STOP. Do NOT write any code. Do NOT spawn agents. Do NOT create tasks.**

Required behavior:
1. Output the complete plan (as shown in section 6)
2. Ask: "Confirm this plan, or would you like to modify it?"
3. Wait for user response
4. If user requests changes → revise the plan, then ask again
5. Only after explicit user confirmation ("go ahead", "looks good", "start") → trigger `/implement` skill

**Violation: If the model writes code, creates files, or spawns agents before user confirmation, it has NOT followed this skill.**

## Memory Protocol

**Log** — append to `projects/$PROJECT_NAME/memory/YYYY-MM-DD.md`:

```markdown
## Figma-UI-Plan — HH:MM UTC
- **Result**: Full-stack plan generated for N screens (M entities, K APIs, J E2E scenarios)
- **Action**: Awaiting user confirmation before /implement
- **Observation**: [one sentence]
```

## Phase Orchestration

### Multi-phase auto-continue

The `/figma-ui-plan` skill generates a **phase manifest** + per-phase PRDs after user confirmation.
Ralph runs all phases sequentially in a single tmux session — no manual trigger needed between phases.

### How it works

1. `/figma-ui-plan` analyzes Figma design → generates plan (with Visual QA checklists) → waits for user confirmation
2. User confirms → skill generates:
   - `projects/.ralph/phases/manifest.json` — phase list with titles, descriptions, Figma node refs
   - `projects/.ralph/phases/phase-N-plan.md` for each phase (markdown plan with user stories)
   - `projects/$PROJECT_NAME/.visual-qa/{screen}-checklist.json` for each screen in the phase
2b. **Resolve $PROJECT_NAME** — the project that will contain the implementation:
   - Scan `projects/*/` for directories with `.git` AND (`backend/` OR `frontend/` OR `package.json`)
   - If multiple projects exist, use the one matching the Figma file context
   - If no project found, FATAL — ask user which project to target

2c. **Copy Ralph execution scripts** (if `projects/$PROJECT_NAME/.ralph/ralph.sh` does not exist):
   - Copy `.ralph/ralph.sh` → `projects/$PROJECT_NAME/.ralph/ralph.sh`
   - Copy `.ralph/ralph-phases.sh` → `projects/$PROJECT_NAME/.ralph/ralph-phases.sh`
   - Copy `.ralph/ralph-state.sh` → `projects/$PROJECT_NAME/.ralph/ralph-state.sh`
   - Copy `.ralph/ralph-recovery.sh` → `projects/$PROJECT_NAME/.ralph/ralph-recovery.sh`
   - Copy `.ralph/CLAUDE.md` → `projects/$PROJECT_NAME/.ralph/CLAUDE.md`
   - Copy `.ralph/AGENTS.md` → `projects/$PROJECT_NAME/.ralph/AGENTS.md`
   - Copy `.ralph/prompt.md` → `projects/$PROJECT_NAME/.ralph/prompt.md`
   - **Why**: Each project must be self-contained with its own Ralph execution environment.

3. `/implement` detects manifest → launches Ralph with `--manifest` flag
4. Ralph loop (per phase, managed by `ralph-phases.sh`):
   - Reads manifest, starts at phase 1
   - **On-demand**: converts `phase-1-plan.md` → `phase-1-prd.json` → copies to `projects/$PROJECT_NAME/.ralph/prd.json`
   - **Backend stories** → implement APIs → tests pass
   - **Frontend stories** → implement screen → **Visual QA loop** (Figma export → screenshot → diff → fix → re-diff) → visual pass
   - **E2E stories** → end-to-end flow verification
   - All stories pass → US-FINAL archives + creates branch
   - Increments phase counter, converts next `phase-N-plan.md` → `prd.json`
   - Resets progress for new phase, continues
   - After final phase → exits cleanly
5. All phases complete → single feature branch with MERGE_REQUEST.md + `projects/$PROJECT_NAME/.visual-qa/` evidence → CI verify → done

### Manifest format

```json
{
  "planTitle": "Figma UI Full-Stack Implementation — 远盟APP",
  "figmaFileKey": "kDl6mhgraF9MJZo82LztMr",
  "totalPhases": 5,
  "currentPhase": 1,
  "phases": [
    {
      "number": 1,
      "title": "Infrastructure + Design Tokens",
      "description": "Backend scaffold, UniApp scaffold, MySQL + Prisma, extract design tokens from Figma, build Glass components",
      "figmaNodes": ["618:19737"],
      "branchName": "feat/figma-ui-phase-1-infrastructure"
    },
    {
      "number": 2,
      "title": "Auth Module + Onboarding",
      "description": "Login screens, SMS verification, complete-info flow, JWT auth",
      "figmaNodes": ["154:3407", "385:9454", "388:12849"],
      "branchName": "feat/figma-ui-phase-2-auth"
    },
    {
      "number": 3,
      "title": "P0 Core Screens — Home + Health Metrics",
      "description": "Home page, activity rings, health metric cards, sport mode",
      "figmaNodes": ["216:4359", "567:15641", "177:1619", "188:2805"],
      "branchName": "feat/figma-ui-phase-3-p0-screens"
    },
    {
      "number": 4,
      "title": "P1 Screens — Benefits + Profile + Messages",
      "description": "Benefits grid, personal center, account security, messages, family space",
      "figmaNodes": ["631:18292", "328:5427", "395:18884"],
      "branchName": "feat/figma-ui-phase-4-p1-screens"
    },
    {
      "number": 5,
      "title": "Device Management + BLE Integration",
      "description": "Device card, BLE bind/sync, OTA settings, user guide",
      "figmaNodes": ["618:26444", "618:26973", "618:27020"],
      "branchName": "feat/figma-ui-phase-5-device"
    }
  ]
}
```

### Per-phase plan format

Each `phase-N-plan.md` is a **markdown file** (NOT JSON) with structured story headings.
`ralph-phases.sh` converts it to `phase-N-prd.json` on-demand when the phase starts.

```markdown
# Phase N: [title]
Branch: feat/figma-ui-phase-N-[slug]
Figma Nodes: [node-id-1], [node-id-2]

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

For each phase, generate stories based on screen count and complexity:
- **Infrastructure phase**: backend scaffold, app scaffold, design tokens, DB setup, base Glass components
- **Auth phase**: login screen(s), complete-info screen, auth API, validation
- **Screen phase**: 1-2 stories per screen (backend API + frontend implementation + **Visual QA loop**)
- **E2E stories**: one per phase for the critical path

**Frontend screen stories MUST include Visual QA acceptance criteria:**
```json
{
  "acceptanceCriteria": [
    "Screen renders and matches Figma design at {viewport} size",
    "pixelmatch diff < 2% (figma-{screen}.png vs impl-{screen}.png)",
    "All P0 (broken layout, missing elements) discrepancies fixed",
    "All P1 (color, size, font, spacing) discrepancies fixed",
    "Liquid Glass effect: backdrop-filter blur matches Figma {blur}px",
    "Design token variables used (no hardcoded colors/sizes)",
    "projects/$PROJECT_NAME/.visual-qa/{screen}-diff.json generated with pass status"
  ]
}
```

Each story should be completable in a single Ralph iteration (~10 minutes of work).
Complex screens with heavy Liquid Glass effects may need 2-3 iterations (implement → compare → fix → re-compare).

### Single-phase fallback

If only one phase is needed (no manifest), Ralph runs in single-phase mode as before.
The manifest is optional — its presence triggers multi-phase mode.

### Mobile-Specific Considerations

**Viewport targets** (derive from Figma frame dimensions):

| Figma Frame Width | Target Device | Viewport |
|-------------------|---------------|----------|
| 375px | iPhone SE / small Android | 375x667 |
| 390px | iPhone 12/13/14 | 390x844 |
| 393px | iPhone 14 Pro / 15 | 393x852 |
| 414px | iPhone Plus / Max | 414x896 |
| 430px | iPhone 14 Pro Max | 430x932 |

**Safe area handling:**
- Figma designs include status bar + home indicator areas
- Frontend must use `env(safe-area-inset-*)` or UniApp `padding-top: constant(safe-area-inset-top)`
- Visual QA captures should include safe area regions

**Touch target compliance:**
- All interactive elements must be ≥ 44x44pt (iOS HIG minimum)
- Verify during Visual QA: tap targets not overlapping, sufficient spacing

**Liquid Glass / Backdrop Filter:**
- CSS `backdrop-filter: blur()` — supported in iOS Safari 9+, Android Chrome 76+
- UniApp H5: native support
- UniApp App-Plus: use `nvue` or WebView fallback
- Fallback: semi-transparent solid background when backdrop-filter unsupported
