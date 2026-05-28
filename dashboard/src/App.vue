<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { computed } from 'vue'
import {
  DashboardOutlined,
  ProjectOutlined,
  UnorderedListOutlined,
  FileTextOutlined,
  ExperimentOutlined,
  BranchesOutlined,
} from '@ant-design/icons-vue'

declare const __APP_VERSION__: string
const appVersion = __APP_VERSION__

const route = useRoute()
const router = useRouter()

const isLogin = computed(() => route.name === 'login')
const isPlatform = computed(() => typeof route.name === 'string' && route.name.startsWith('platform'))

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
  <!-- Login page: no layout -->
  <template v-if="isLogin">
    <RouterView />
  </template>

  <!-- Platform pages: dark modern layout -->
  <template v-else-if="isPlatform">
    <div class="platform-layout">
      <header class="platform-header">
        <div class="platform-brand">
          <span class="platform-logo">R</span>
          <span class="platform-title">Ralph Dashboard</span>
        </div>
        <span class="platform-version">v{{ appVersion }}</span>
      </header>
      <main class="platform-main">
        <RouterView />
      </main>
    </div>
  </template>

  <!-- Legacy dashboard layout -->
  <template v-else>
    <a-layout style="min-height: 100vh;">
      <a-layout-header style="background: #001529; padding: 0 24px; display: flex; align-items: center; justify-content: space-between;">
        <div style="display: flex; align-items: center; gap: 12px;">
          <div style="width: 28px; height: 28px; background: #1890ff; border-radius: 6px; display: flex; align-items: center; justify-content: center;">
            <span style="color: #fff; font-size: 14px; font-weight: bold;">R</span>
          </div>
          <h1 style="color: #fff; margin: 0; font-size: 18px; font-weight: 500;">Ralph Dashboard</h1>
        </div>
        <span style="color: rgba(255,255,255,0.45); font-size: 12px;">v{{ appVersion }}</span>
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
</template>

<style>
.platform-layout {
  min-height: 100vh;
  background: #05070b;
  color: #fff;
}

.platform-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 32px;
  height: 64px;
  border-bottom: 1px solid rgba(255,255,255,0.08);
  background: rgba(5, 7, 11, 0.8);
  backdrop-filter: blur(12px);
  position: sticky;
  top: 0;
  z-index: 100;
}

.platform-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}

.platform-logo {
  width: 32px;
  height: 32px;
  background: linear-gradient(135deg, #2171CC, #00884B);
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 14px;
  font-weight: 700;
}

.platform-title {
  color: #fff;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.platform-version {
  color: rgba(255,255,255,0.35);
  font-size: 12px;
}

.platform-main {
  padding: 32px;
  max-width: 1320px;
  margin: 0 auto;
}

/* Override ant-design-vue inside platform */
.platform-layout .ant-card {
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 16px;
  color: #fff;
}

.platform-layout .ant-card-head {
  background: transparent;
  border-bottom: 1px solid rgba(255,255,255,0.08);
  color: #fff;
}

.platform-layout .ant-card-body {
  color: rgba(255,255,255,0.85);
}

.platform-layout .ant-btn-primary {
  background: #fff;
  color: #0a0d12;
  border-radius: 12px;
  border: none;
  font-weight: 600;
}

.platform-layout .ant-btn-primary:hover {
  background: rgba(255,255,255,0.92);
}

.platform-layout .ant-btn-default {
  background: rgba(255,255,255,0.06);
  color: #fff;
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: 12px;
}

.platform-layout .ant-btn-default:hover {
  background: rgba(255,255,255,0.1);
  color: #fff;
}

.platform-layout .ant-input,
.platform-layout .ant-input-affix-wrapper,
.platform-layout .ant-input-password {
  background: rgba(255,255,255,0.05);
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: 12px;
  color: #fff;
}

.platform-layout .ant-input::placeholder {
  color: rgba(255,255,255,0.3);
}

.platform-layout .ant-select-selector {
  background: rgba(255,255,255,0.05) !important;
  border: 1px solid rgba(255,255,255,0.1) !important;
  border-radius: 12px !important;
  color: #fff !important;
}

.platform-layout .ant-select-selection-placeholder {
  color: rgba(255,255,255,0.3);
}

.platform-layout .ant-modal-content {
  background: #0f1117;
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 16px;
}

.platform-layout .ant-modal-header {
  background: transparent;
  border-bottom: 1px solid rgba(255,255,255,0.08);
}

.platform-layout .ant-modal-title {
  color: #fff;
}

.platform-layout .ant-table {
  background: transparent;
  color: rgba(255,255,255,0.85);
}

.platform-layout .ant-table-thead > tr > th {
  background: rgba(255,255,255,0.04);
  color: rgba(255,255,255,0.6);
  border-bottom: 1px solid rgba(255,255,255,0.08);
}

.platform-layout .ant-table-tbody > tr > td {
  border-bottom: 1px solid rgba(255,255,255,0.06);
}

.platform-layout .ant-table-tbody > tr:hover > td {
  background: rgba(255,255,255,0.04);
}

.platform-layout .ant-tag {
  border-radius: 6px;
}

.platform-layout .ant-list {
  background: transparent;
}

.platform-layout .ant-list-item {
  border-bottom: 1px solid rgba(255,255,255,0.06);
  color: rgba(255,255,255,0.85);
}

.platform-layout .ant-timeline-item-tail {
  border-left: 2px solid rgba(255,255,255,0.1);
}

.platform-layout .ant-timeline-item-content {
  color: rgba(255,255,255,0.7);
}

.platform-layout .ant-progress-text {
  color: rgba(255,255,255,0.6);
}

.platform-layout .ant-statistic-title {
  color: rgba(255,255,255,0.5);
}

.platform-layout .ant-statistic-content {
  color: #fff;
}

.platform-layout .ant-form-item-label > label {
  color: rgba(255,255,255,0.7);
}

.platform-layout .ant-dropdown-menu {
  background: #1a1d26;
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 12px;
}

.platform-layout .ant-dropdown-menu-item {
  color: rgba(255,255,255,0.85);
}

.platform-layout .ant-dropdown-menu-item:hover {
  background: rgba(255,255,255,0.06);
}

.platform-layout .ant-menu-item-group-title {
  color: rgba(255,255,255,0.4);
}

.platform-layout .ant-page-header-back {
  color: rgba(255,255,255,0.6);
}

.platform-layout .ant-page-header-heading-title {
  color: #fff;
}

.platform-layout .ant-page-header-heading-sub-title {
  color: rgba(255,255,255,0.5);
}

.platform-layout .ant-typography {
  color: rgba(255,255,255,0.85);
}

.platform-layout .ant-alert-success {
  background: rgba(0, 136, 75, 0.12);
  border: 1px solid rgba(0, 136, 75, 0.25);
  color: #4ade80;
}

.platform-layout .ant-alert-error {
  background: rgba(199, 76, 61, 0.12);
  border: 1px solid rgba(199, 76, 61, 0.25);
  color: #f87171;
}

.platform-layout .ant-badge-status-text {
  color: rgba(255,255,255,0.7);
}
</style>
