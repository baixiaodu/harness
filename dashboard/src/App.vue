<script setup lang="ts">
import { Layout, LayoutHeader, LayoutContent, Menu } from 'ant-design-vue'
import { DashboardOutlined, ProjectOutlined, FileTextOutlined, UnorderedListOutlined } from '@ant-design/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import { computed } from 'vue'

const route = useRoute()
const router = useRouter()

const projectName = computed(() => route.params.name as string | undefined)

const selectedKeys = computed(() => {
  if (route.name === 'overview') return ['overview']
  if (route.name === 'project') return ['project']
  if (route.name === 'stories' || route.name === 'story') return ['stories']
  if (route.name === 'logs') return ['logs']
  return []
})

const baseItems: any[] = [
  { key: 'overview', label: 'Projects', icon: DashboardOutlined },
]

const projectItems = computed(() => {
  if (!projectName.value) return []
  const name = projectName.value
  return [
    { key: 'project', label: 'Overview', icon: ProjectOutlined, params: { name } },
    { key: 'stories', label: 'Stories', icon: UnorderedListOutlined, params: { name } },
    { key: 'logs', label: 'Logs', icon: FileTextOutlined, params: { name } },
  ] as any[]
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
  <Layout style="min-height: 100vh;">
    <LayoutHeader style="background: #001529; padding: 0 24px; display: flex; align-items: center;">
      <h1 style="color: #fff; margin: 0; font-size: 18px;">Ralph Dashboard</h1>
    </LayoutHeader>
    <Layout>
      <a-layout-sider width="200" style="background: #fff;">
        <Menu
          v-model:selectedKeys="selectedKeys"
          mode="inline"
          :items="baseItems"
          @click="onMenuClick"
        />
        <div v-if="projectItems.length" style="padding: 8px 16px; color: #888; font-size: 12px; border-top: 1px solid #f0f0f0; margin-top: 8px;">
          {{ projectName }}
        </div>
        <Menu
          v-if="projectItems.length"
          v-model:selectedKeys="selectedKeys"
          mode="inline"
          :items="projectItems"
          @click="onMenuClick"
        />
      </a-layout-sider>
      <LayoutContent style="padding: 24px; background: #f0f2f5;">
        <RouterView />
      </LayoutContent>
    </Layout>
  </Layout>
</template>
