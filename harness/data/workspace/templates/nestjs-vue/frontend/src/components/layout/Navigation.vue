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
  { label: '首页', path: '/' },
  { label: '招聘信息', path: '/info' },
  { label: '招聘动态', path: '/dynamic' },
  { label: '相关政策', path: '/policy' },
]

const route = useRoute()
const activePath = computed(() => route.path)
</script>

<style scoped>
.site-nav {
  background: var(--railway-red);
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
  color: var(--bg-white);
  padding: 15px 45px;
  display: block;
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-bold);
  transition: var(--transition-normal);
  position: relative;
  z-index: var(--z-dropdown);
  text-decoration: none;
}

.site-nav__link:hover {
  background: rgba(0, 0, 0, 0.1);
  box-shadow: var(--shadow-lg);
  transform: translateY(-2px);
}

.site-nav__item--active {
  background: rgba(0, 0, 0, 0.2);
}
</style>
