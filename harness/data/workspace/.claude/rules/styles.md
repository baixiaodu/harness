---
paths:
  - "projects/*/frontend/src/**/*.css"
  - "projects/*/frontend/src/**/*.scss"
  - "projects/*/frontend/vite.config.ts"
---

# Styles & Theming

- Use Ant Design Vue's built-in theming via `a-config-provider`
- Custom styles in `<style scoped>` for component isolation
- Use CSS variables for theme customization
- Support dark mode via Ant Design Vue's dark theme algorithm

```vue
<template>
  <a-config-provider :theme="{ algorithm: theme.darkAlgorithm }">
    <App />
  </a-config-provider>
</template>

<script setup lang="ts">
import { theme } from 'ant-design-vue'
</script>
```

## CSS Conventions

- Prefer utility classes from Ant Design
- Use CSS variables for colors and spacing
- Follow BEM naming for custom classes: `.block__element--modifier`
- Responsive breakpoints: mobile-first approach

```css
/* Global variables */
:root {
  --primary-color: #1890ff;
  --spacing-sm: 8px;
  --spacing-md: 16px;
}

/* Scoped component styles */
.card {
  padding: var(--spacing-md);
}

.card__header {
  font-weight: bold;
}

.card--elevated {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
}
```
