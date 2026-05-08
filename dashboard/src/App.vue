<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { computed } from 'vue'
declare const __APP_VERSION__: string
import {
  DashboardOutlined,
  ProjectOutlined,
  UnorderedListOutlined,
  FileTextOutlined,
  ExperimentOutlined,
  BranchesOutlined,
} from '@ant-design/icons-vue'

const route = useRoute()
const router = useRouter()

const projectName = computed(() => route.params.name as string | undefined)

const selectedKeys = computed(() => {
  if (route.name === 'overview') return ['overview']
  if (route.name === 'project') return ['project']
  if (route.name === 'stories' || route.name === 'story') return ['stories']
  if (route.name === 'logs') return ['logs']
  if (route.name === 'sandbox') return ['sandbox']
  if (route.name === 'worktrees') return ['worktrees']
  return []
})

function onMenuClick(e: any) {
  const name = projectName.value
  if (e.key === 'overview') {
    router.push({ name: 'overview' })
  } else if (name) {
    router.push({ name: e.key, params: { name } })
  }
}
</script>

<template>
  <a-layout style="min-height: 100vh;">
    <a-layout-header style="background: #001529; padding: 0 24px; display: flex; align-items: center; justify-content: space-between;">
      <div style="display: flex; align-items: center; gap: 12px;">
        <div style="width: 28px; height: 28px; background: #1890ff; border-radius: 6px; display: flex; align-items: center; justify-content: center;">
          <span style="color: #fff; font-size: 14px; font-weight: bold;">R</span>
        </div>
        <h1 style="color: #fff; margin: 0; font-size: 18px; font-weight: 500;">Ralph Dashboard</h1>
      </div>
      <span style="color: rgba(255,255,255,0.45); font-size: 12px;">v{{ __APP_VERSION__ }}</span>
    </a-layout-header>
    <a-layout>
      <a-layout-sider width="220" style="background: #fff; box-shadow: 2px 0 8px rgba(0,0,0,0.05);">
        <a-menu
          v-model:selectedKeys="selectedKeys"
          mode="inline"
          style="border-right: none;"
          @click="onMenuClick"
        >
          <a-menu-item key="overview">
            <template #icon>
              <DashboardOutlined />
            </template>
            Projects
          </a-menu-item>
        </a-menu>
        <div v-if="projectName" style="padding: 8px 16px; color: #888; font-size: 12px; border-top: 1px solid #f0f0f0; margin-top: 8px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.5px;">
          {{ projectName }}
        </div>
        <a-menu
          v-if="projectName"
          v-model:selectedKeys="selectedKeys"
          mode="inline"
          style="border-right: none;"
          @click="onMenuClick"
        >
          <a-menu-item key="project">
            <template #icon>
              <ProjectOutlined />
            </template>
            Overview
          </a-menu-item>
          <a-menu-item key="stories">
            <template #icon>
              <UnorderedListOutlined />
            </template>
            Stories
          </a-menu-item>
          <a-menu-item key="logs">
            <template #icon>
              <FileTextOutlined />
            </template>
            Logs
          </a-menu-item>
          <a-menu-item key="sandbox">
            <template #icon>
              <ExperimentOutlined />
            </template>
            Sandbox
          </a-menu-item>
          <a-menu-item key="worktrees">
            <template #icon>
              <BranchesOutlined />
            </template>
            Worktrees
          </a-menu-item>
        </a-menu>
      </a-layout-sider>
      <a-layout-content style="padding: 24px; background: #f5f7fa;">
        <RouterView />
      </a-layout-content>
    </a-layout>
  </a-layout>
</template>
