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
          <a
            v-for="child in item.children"
            :key="child.name"
            class="menu-subitem"
            :class="{ active: isChildActive(child) }"
            :data-testid="`sidebar-menu-item-${child.name}`"
            @click="handleSubItemClick(child)"
          >
            <span class="menu-label">{{ child.label }}</span>
          </a>
        </div>
      </div>
    </nav>
  </aside>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRoute } from 'vue-router'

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
    label: '工作台',
    icon: '📊',
    path: '/dashboard',
  },
  {
    name: 'talent',
    label: '人才管理',
    icon: '👥',
    children: [
      { name: 'talent-list', label: '人才列表', path: '/talent/list' },
      { name: 'talent-add', label: '添加人才', path: '/talent/add' },
      { name: 'talent-review', label: '人才审核', path: '/talent/review' },
    ],
  },
  {
    name: 'training',
    label: '培训管理',
    icon: '📚',
    children: [
      { name: 'training-plan', label: '培训计划', path: '/training/plan' },
      { name: 'training-course', label: '培训课程', path: '/training/course' },
      { name: 'training-record', label: '培训记录', path: '/training/record' },
    ],
  },
  {
    name: 'evaluation',
    label: '人才评价',
    icon: '🏆',
    children: [
      { name: 'evaluation-criteria', label: '评价标准', path: '/evaluation/criteria' },
      { name: 'evaluation-task', label: '评价任务', path: '/evaluation/task' },
      { name: 'evaluation-result', label: '评价结果', path: '/evaluation/result' },
    ],
  },
  {
    name: 'system',
    label: '系统设置',
    icon: '⚙️',
    children: [
      { name: 'system-user', label: '用户管理', path: '/system/user' },
      { name: 'system-role', label: '角色管理', path: '/system/role' },
      { name: 'system-config', label: '系统配置', path: '/system/config' },
    ],
  },
]

const route = useRoute()
const expandedGroups = ref<string[]>(['talent'])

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

const handleSubItemClick = (child: MenuItem): void => {
  // Navigation logic - will be wired up with router
  console.log('Navigate to:', child.path)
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
  background-color: var(--railway-red-light);
  color: var(--bg-white);
}

.menu-item-title.active {
  background-color: var(--railway-red);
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
  color: var(--railway-red);
}

.menu-subitem.active {
  background-color: var(--railway-red);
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
