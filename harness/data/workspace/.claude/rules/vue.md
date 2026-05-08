---
id: vue
name: Vue Frontend
description: Vue 3 + TypeScript frontend rules
match:
  files:
    - frontend/package.json
quality_gates:
  - id: browser-qa
    scope: ui
    keywords:
      - browser qa
      - screenshot
      - visual fidelity
      - design match
    message: "UI story — acceptance criteria should include Browser QA / visual fidelity check"
    required_criterion: "Run Browser QA — take screenshot and compare with design reference"
prompt_rules:
  - 'Vue 3: use <script setup lang="ts"> with defineProps/defineEmits'
  - UI stories require Browser QA (screenshot + side-by-side design comparison)
  - data-testid naming — {component}-{element}-{action}
  - Scoped styles (<style scoped>); CSS variables for theming
  - Ant Design Vue v4+ import-on-demand; Pinia for state; Axios with interceptors
---

# Vue3 Frontend

- Composition API with `<script setup lang="ts">`; `defineProps<{...}>()` + `defineEmits<{...}>()`
- Ant Design Vue v4+ (import on demand); Pinia for global state; Axios with interceptors
- `src/` structure: `components/` `views/` `router/` `stores/` `composables/` `utils/` `types/`
- Scoped styles (`<style scoped>`); CSS variables for theming; BEM for custom classes
- All interactive elements get `data-testid` (see testing.md for naming convention)

## data-testid Naming

Pattern: `{component}-{element}-{action/state}`

| Element | Example |
|---------|---------|
| Page | `page-login` |
| Form | `form-login` |
| Input | `input-login-email` |
| Button | `button-login-submit` |
| Table | `table-user-list` |
| Dialog | `dialog-user-create` |
| Error | `login-error-message` |
| Loading | `user-list-loading` |

## Component Rules

- Single responsibility per component; prefer composables over mixins
- Props: `withDefaults(defineProps<{...}>(), {...})`
- Emits: `defineEmits<{(e: 'event', val: Type): void}>()`
- Custom components in `src/components/`; use slots for flexible content
