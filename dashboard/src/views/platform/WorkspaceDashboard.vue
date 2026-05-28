<template>
  <div class="workspace-dashboard">
    <div class="page-header">
      <h1 class="page-title">{{ store.currentWorkspace?.name || 'Workspace' }}</h1>
    </div>

    <a-row :gutter="[20, 20]">
      <!-- Projects -->
      <a-col :xs="24" :lg="16">
        <h2 class="section-title">Projects</h2>
        <a-list :data-source="store.projects" bordered class="dark-list">
          <template #renderItem="{ item }">
            <a-list-item @click="goToProject(item)" style="cursor: pointer">
              <a-list-item-meta :title="item.name" :description="item.description">
                <template #avatar>
                  <a-badge :status="item.status === 'active' ? 'processing' : 'default'" />
                </template>
              </a-list-item-meta>
              <template #actions>
                <span>{{ item.issue_count }} issues</span>
              </template>
            </a-list-item>
          </template>
        </a-list>
      </a-col>

      <!-- Agent Status -->
      <a-col :xs="24" :lg="8">
        <h2 class="section-title">Agents</h2>
        <a-list :data-source="store.agents" size="small" bordered>
          <template #renderItem="{ item }">
            <a-list-item>
              <a-list-item-meta>
                <template #title>
                  <span>{{ item.display_name }}</span>
                  <a-tag v-if="item.status === 'online'" color="green">Online</a-tag>
                  <a-tag v-else-if="item.status === 'busy'" color="blue">Busy</a-tag>
                  <a-tag v-else color="default">Offline</a-tag>
                </template>
                <template #description>{{ item.runtime }}</template>
                <template #avatar>
                  <span style="font-size: 20px">🤖</span>
                </template>
              </a-list-item-meta>
            </a-list-item>
          </template>
        </a-list>

        <h2 class="section-title" style="margin-top: 24px">Recent Activity</h2>
        <a-timeline>
          <a-timeline-item v-for="act in store.activities.slice(0, 10)" :key="act.id">
            <strong>{{ act.actor_name }}</strong> {{ act.description }}
            <div style="color: rgba(255,255,255,0.4); font-size: 12px">{{ formatTime(act.created_at) }}</div>
          </a-timeline-item>
        </a-timeline>
      </a-col>
    </a-row>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { usePlatformStore } from '../../stores/platform'

const store = usePlatformStore()
const route = useRoute()
const router = useRouter()

onMounted(async () => {
  if (store.currentWorkspace?.id !== route.params.workspace) {
    const ws = store.workspaces.find((w) => w.id === route.params.workspace)
    if (ws) await store.selectWorkspace(ws)
  }
})

function goToProject(proj: any) {
  router.push(`/platform/w/${route.params.workspace}/p/${proj.id}`)
}

function formatTime(dateStr: string) {
  return new Date(dateStr).toLocaleString()
}
</script>
