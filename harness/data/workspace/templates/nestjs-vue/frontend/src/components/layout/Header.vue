<template>
  <header class="site-header">
    <div class="site-header__brand">
      <span class="site-header__title">{{ projectName }}</span>
    </div>
    <div class="site-header__actions">
      <RouterLink
        to="/login"
        class="site-header__link"
      >
        Login
      </RouterLink>
      <RouterLink
        to="/register"
        class="site-header__link site-header__link--primary"
      >
        Register
      </RouterLink>
    </div>
  </header>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router'
const projectName = import.meta.env.VITE_APP_TITLE || 'My App'
</script>

<style scoped>
.site-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1rem 2rem;
  border-bottom: 1px solid var(--border-color, #e5e5e5);
  background: var(--bg-white, #fff);
}

.site-header__brand {
  font-size: 1.25rem;
  font-weight: 600;
}

.site-header__title {
  color: var(--text-primary, #333);
}

.site-header__actions {
  display: flex;
  gap: 1rem;
}

.site-header__link {
  padding: 0.5rem 1rem;
  border-radius: 4px;
  text-decoration: none;
  color: var(--text-secondary, #666);
  transition: background 0.2s;
}

.site-header__link:hover {
  background: var(--bg-hover, #f5f5f5);
}

.site-header__link--primary {
  background: var(--primary-color, #1890ff);
  color: #fff;
}

.site-header__link--primary:hover {
  background: var(--primary-color-hover, #40a9ff);
}
</style>
