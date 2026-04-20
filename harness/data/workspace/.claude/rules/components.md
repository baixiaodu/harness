---
paths:
  - "projects/*/frontend/src/components/**/*.vue"
  - "projects/*/frontend/src/components/**/*.tsx"
---

# Components

- Use Ant Design Vue components (`ant-design-vue`) — import on demand
- Custom components go in `src/components/`
- Use Composition API with `<script setup lang="ts">`
- Define props with `withDefaults(defineProps<{...}>(), {...})`
- Define emits with `defineEmits<{(e: 'event', value: Type): void}>()`
- All interactive components must be accessible: keyboard navigation, ARIA labels, focus management
- Prefer composition over deeply nested props — use slots for flexible content

```vue
<template>
  <a-button type="primary" @click="handleClick">
    <slot></slot>
  </a-button>
</template>

<script setup lang="ts">
interface Props {
  loading?: boolean
  type?: 'primary' | 'default' | 'dashed'
}

withDefaults(defineProps<Props>(), {
  loading: false,
  type: 'default',
})

const emit = defineEmits<{
  click: [event: MouseEvent]
}>()

const handleClick = (event: MouseEvent) => {
  emit('click', event)
}
</script>
```
