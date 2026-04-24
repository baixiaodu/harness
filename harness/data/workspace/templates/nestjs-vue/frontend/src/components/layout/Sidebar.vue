<template>
  <aside
    class="sidebar"
    data-testid="sidebar-container"
  >
    <nav class="sidebar-menu">
      <div
        v-for="item in menuItems"
        :key="item.name"
        class="menu-group"
      >
        <div
          class="menu-item-title"
          :class="{ active: isParentActive(item) }"
          :data-testid="`sidebar-menu-group-${item.name}`"
          @click="toggleGroup(item.name)"
        >
          <span
            v-if="item.icon"
            class="menu-icon"
          >{{ item.icon }}</span>
          <span class="menu-label">{{ item.label }}</span>
          <span
            v-if="item.children"
            class="menu-arrow"
            :class="{ expanded: expandedGroups.includes(item.name) }"
          >
            ›
          </span>
        </div>

        <div
          v-if="item.children && expandedGroups.includes(item.name)"
          class="menu-subgroup"
          :data-testid="`sidebar-menu-subgroup-${item.name}`"
        >
          <RouterLink
            v-for="child in item.children"
            :key="child.name"
            :to="child.path || '/'"
            class="menu-subitem"
            :class="{ active: isChildActive(child) }"
            :data-testid="`sidebar-menu-item-${child.name}`"
          >
            <span class="menu-label">{{ child.label }}</span>
          </RouterLink>
        </div>
      </div>
    </nav>
  </aside>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, RouterLink } from 'vue-router'

interface MenuItem {
  name: string
  label: string
  icon?: string
  path?: string
  children?: MenuItem[]
}

const menuItems: MenuItem[] = [
  {
    name: 'dashboard',
    label: 'Dashboard',
    icon: '📊',
    path: '/',
  },
  {
    name: 'users',
    label: 'Users',
    icon: '👥',
    children: [
      { name: 'user-list', label: 'User List', path: '/users' },
      { name: 'user-roles', label: 'Roles', path: '/users/roles' },
    ],
  },
  {
    name: 'settings',
    label: 'Settings',
    icon: '⚙️',
    path: '/settings',
  },
]

const route = useRoute()
const expandedGroups = ref<string[]>(['users'])

const isParentActive = (item: MenuItem): boolean => {
  if (!item.children) return false
  return item.children.some(child => route.path.startsWith(child.path || ''))
}

const isChildActive = (child: MenuItem): boolean => {
  return route.path === child.path
}

const toggleGroup = (groupName: string): void => {
  const index = expandedGroups.value.indexOf(groupName)
  if (index > -1) {
    expandedGroups.value = expandedGroups.value.filter(name => name !== groupName)
  } else {
    expandedGroups.value = [...expandedGroups.value, groupName]
  }
}
</script>

<style scoped>
.sidebar {
  width: var(--sidebar-width);
  height: 100%;
  background-color: var(--bg-white);
  border-right: 1px solid var(--border-color);
  overflow-y: auto;
}

.sidebar-menu {
  padding: var(--spacing-md);
}

.menu-group {
  margin-bottom: var(--spacing-sm);
}

.menu-item-title {
  display: flex;
  align-items: center;
  padding: var(--spacing-sm) var(--spacing-md);
  cursor: pointer;
  border-radius: var(--radius-sm);
  transition: all var(--transition-fast) var(--transition-timing);
  user-select: none;
}

.menu-item-title:hover {
  background-color: var(--primary-color-light);
  color: var(--primary-color);
}

.menu-item-title.active {
  background-color: var(--primary-color);
  color: var(--bg-white);
  font-weight: var(--font-weight-semibold);
}

.menu-icon {
  margin-right: var(--spacing-sm);
  font-size: var(--font-size-md);
}

.menu-label {
  flex: 1;
  font-size: var(--font-size-sm);
}

.menu-arrow {
  font-size: var(--font-size-lg);
  transition: transform var(--transition-fast) var(--transition-timing);
}

.menu-arrow.expanded {
  transform: rotate(90deg);
}

.menu-subgroup {
  margin-top: var(--spacing-xs);
  padding-left: var(--spacing-lg);
  animation: slideDown var(--transition-fast) var(--transition-timing);
}

.menu-subitem {
  display: block;
  padding: var(--spacing-xs) var(--spacing-md);
  color: var(--text-secondary);
  text-decoration: none;
  border-radius: var(--radius-sm);
  transition: all var(--transition-fast) var(--transition-timing);
  cursor: pointer;
}

.menu-subitem:hover {
  background-color: var(--bg-lighter);
  color: var(--primary-color);
}

.menu-subitem.active {
  background-color: var(--primary-color);
  color: var(--bg-white);
  font-weight: var(--font-weight-semibold);
}

@keyframes slideDown {
  from {
    opacity: 0;
    transform: translateY(-4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
