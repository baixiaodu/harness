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
