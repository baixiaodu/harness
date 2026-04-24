<template>
  <nav class="site-nav">
    <ul class="site-nav__list">
      <li
        v-for="item in menuItems"
        :key="item.path"
        :class="{ 'site-nav__item--active': item.path === activePath }"
      >
        <RouterLink
          :to="item.path"
          class="site-nav__link"
        >
          {{ item.label }}
        </RouterLink>
      </li>
    </ul>
  </nav>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, RouterLink } from 'vue-router'

interface MenuItem {
  label: string
  path: string
}

const menuItems: MenuItem[] = [
  { label: 'Home', path: '/' },
]

const route = useRoute()
const activePath = computed(() => route.path)
</script>

<style scoped>
.site-nav {
  background: var(--bg-white, #fff);
  border-bottom: 1px solid var(--border-color, #e5e5e5);
  width: 100%;
}

.site-nav__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  justify-content: center;
}

.site-nav__link {
  color: var(--text-primary, #333);
  padding: 12px 24px;
  display: block;
  font-size: 14px;
  text-decoration: none;
  transition: color 0.2s;
}

.site-nav__link:hover {
  color: var(--primary-color, #1890ff);
}

.site-nav__item--active .site-nav__link {
  color: var(--primary-color, #1890ff);
  font-weight: 500;
}
</style>
