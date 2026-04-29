# Step 4.5: Interactive Requirements Confirmation

After picking the item (Step 4) and before generating the PRD (Step 5), present an interactive questionnaire to confirm and refine the implementation requirements.

## When to Show

| Mode | Show? | Reason |
|------|-------|--------|
| Roadmap (Adapter B) | **Always** | Item from ROADMAP usually lacks detailed requirements |
| Manifest (Adapter A) | **If ambiguous** | Phase plan may have vague or incomplete specs |
| User says "just do it" / "直接搞" | **Skip** | Explicit intent to skip confirmation |

## Questionnaire Flow

```mermaid
flowchart TD
    A[Read picked item context] --> B[Analyze: infer capabilities + scope]
    B --> C[Q1: Core Capabilities — multiSelect]
    C --> D[Q2: Scope Level — singleSelect]
    D --> E{Needs tech choices?}
    E -->|yes| F[Q3: Technical Approach — singleSelect]
    E -->|no| G[Skip Q3]
    F --> H[Generate requirements summary]
    G --> H
    H --> I[Pass to /prd as structured context]
```

## Step 1: Analyze Picked Item

Read the picked item's title, description, and any existing context:

```bash
# For Roadmap mode — read ROADMAP.md entry
# For Manifest mode — read phase plan file
ITEM_TITLE="..."  # from Step 4
ITEM_DESC="..."   # from ROADMAP or phase plan
```

From the item text, **infer** relevant capability categories. Examples:

| Item Type | Typical Capabilities |
|-----------|---------------------|
| Auth system | RBAC, SSO, MFA, Session management, OAuth2, JWT |
| CRUD module | List/Create/Edit/Delete, Search/Filter, Pagination, Bulk ops |
| Dashboard | Charts, Real-time updates, Date range picker, Export |
| API integration | Rate limiting, Caching, Retry logic, Webhooks |
| User management | Profile, Roles, Permissions, Invitation flow |
| Notification | Email, In-app, Push, SMS, Templates |

## Step 2: Present Questionnaire (AskUserQuestion)

Use the `AskUserQuestion` tool with **up to 4 questions per call**. Each question targets a different dimension of the requirements.

### Q1: Core Capabilities (multiSelect: true)

```
header: "Capabilities"
multiSelect: true
question: "请确认以下核心能力需求 (Select the capabilities to include):"
options:
  - label: "<inferred capability 1>"
    description: "<what it means>"
  - label: "<inferred capability 2>"
    description: "<what it means>"
  - ...
```

**Rules for generating options:**
- Generate 4-8 options based on the inferred capabilities
- First option is the **most essential** (likely needed)
- Include "基础 CRUD" or equivalent as a baseline option
- Each option has a concise description (5-10 words)

### Q2: Scope Level (multiSelect: false)

```
header: "Scope"
multiSelect: false
question: "实现深度 (How deep should the implementation be)?"
options:
  - label: "MVP (Recommended)"
    description: "核心功能 + 基础测试，快速可用"
  - label: "Standard"
    description: "完整功能 + 全面的错误处理和测试"
  - label: "Full-featured"
    description: "所有功能 + 性能优化 + 国际化 + 无障碍"
```

### Q3: Technical Approach (singleSelect, conditional)

Only show if the item involves non-trivial technical decisions (API design, state management, data model, etc.):

```
header: "Tech"
multiSelect: false
question: "技术方案偏好 (Preferred technical approach)?"
options:
  - label: "Convention (Recommended)"
    description: "Follow existing patterns in the codebase"
  - label: "Conservative"
    description: "Minimal changes, reuse existing components"
  - label: "Modern"
    description: "Use latest patterns/libraries if beneficial"
```

### Q4: Non-Goals Confirmation (multiSelect, optional)

Show only when the item has clear scope boundaries that need confirmation:

```
header: "Exclusions"
multiSelect: true
question: "以下哪些不在本次范围内 (Confirm what is OUT of scope)?"
options:
  - label: "<excluded item 1>"
    description: "Reason for exclusion"
  - ...
```

## Step 3: Generate Requirements Summary

After the user answers, produce a structured summary:

```markdown
## Requirements Confirmation

**Item:** <ITEM_TITLE>
**Scope:** <selected scope level>

### Included Capabilities
- <selected capability 1>
- <selected capability 2>
- ...

### Excluded
- <confirmed exclusion 1>
- ...

### Technical Notes
- <any technical approach preference>
```

## Step 4: Pass Context to /prd

The requirements summary becomes the **task card context** for PRD generation. When calling `/prd` in the next step, include:

1. The original item title and description
2. The confirmed capabilities list
3. The scope level
4. Any technical preferences
5. Confirmed exclusions (become Non-Goals in the PRD)

This replaces the auto-skip behavior — `/prd` receives rich, confirmed requirements instead of raw item text.

## Edge Cases

| Situation | Action |
|-----------|--------|
| User selects nothing in Q1 | Default to the first option (most essential) |
| User selects "Other" with custom text | Parse the custom text, add to capabilities |
| User presses Esc / dismisses | Use inferred defaults, proceed without confirmation |
| Very simple item (< 3 capabilities) | Skip Q1, go straight to Q2 (scope) |
| Manifest with detailed phase plan | Show only Q2 (scope) — capabilities already defined |

## AskUserQuestion Integration

The interactive UI supports:
- **↑↓ Arrow keys**: Navigate between options
- **Enter**: Select/Toggle option
- **Esc**: Dismiss (uses defaults)
- **Submit button**: Confirm selections
- **Checkboxes [✓]**: Multi-select indicators

This gives the user a clean, visual way to confirm requirements before the PRD is generated.
