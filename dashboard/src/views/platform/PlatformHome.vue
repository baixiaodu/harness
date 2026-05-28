<template>
  <div class="platform-home">
    <div class="page-header">
      <h1 class="page-title">Workspaces</h1>
      <a-button type="primary" size="large" @click="showCreateModal = true">
        Create Workspace
      </a-button>
    </div>

    <a-row :gutter="[20, 20]" class="card-grid">
      <a-col v-for="ws in store.workspaces" :key="ws.id" :xs="24" :sm="12" :lg="8">
        <a-card class="workspace-card" hoverable @click="goToWorkspace(ws)">
          <div class="card-header">
            <h3 class="card-title">{{ ws.name }}</h3>
            <a-tag class="agent-tag" :color="ws.agent_count > 0 ? '#00884B' : undefined">
              {{ ws.agent_count }} agents
            </a-tag>
          </div>
          <p class="card-desc">{{ ws.description || 'No description' }}</p>
          <div class="card-meta">
            <span class="meta-item">
              <span class="meta-value">{{ ws.member_count }}</span>
              <span class="meta-label">members</span>
            </span>
            <span class="meta-divider" />
            <span class="meta-item">
              <span class="meta-value">{{ ws.project_count }}</span>
              <span class="meta-label">projects</span>
            </span>
          </div>
        </a-card>
      </a-col>
    </a-row>

    <a-empty v-if="store.workspaces.length === 0" description="No workspaces yet" class="empty-state" />

    <a-modal
      v-model:open="showCreateModal"
      title="Create Workspace"
      :ok-button-props="{ size: 'large' }"
      @ok="createWorkspace"
    >
      <a-alert v-if="errorMsg" type="error" :message="errorMsg" style="margin-bottom: 16px" />
      <a-form layout="vertical">
        <a-form-item label="Slug">
          <a-input v-model:value="newWorkspace.slug" placeholder="my-workspace" />
        </a-form-item>
        <a-form-item label="Name">
          <a-input v-model:value="newWorkspace.name" placeholder="My Workspace" />
        </a-form-item>
        <a-form-item label="Description">
          <a-textarea v-model:value="newWorkspace.description" :rows="3" />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { usePlatformStore } from '../../stores/platform'
import * as api from '../../api/platform-client'

const store = usePlatformStore()
const router = useRouter()
const showCreateModal = ref(false)
const errorMsg = ref('')
const newWorkspace = ref({ slug: '', name: '', description: '' })

onMounted(() => {
  store.fetchWorkspaces()
})

function goToWorkspace(ws: any) {
  router.push(`/platform/w/${ws.id}`)
}

async function createWorkspace() {
  errorMsg.value = ''
  try {
    await api.createWorkspace(newWorkspace.value)
    showCreateModal.value = false
    newWorkspace.value = { slug: '', name: '', description: '' }
    store.fetchWorkspaces()
  } catch (e: any) {
    errorMsg.value = e.response?.data?.detail || e.message || 'Failed to create workspace'
  }
}
</script>

<style scoped>
.platform-home {
  color: #fff;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 32px;
}

.page-title {
  font-size: 32px;
  font-weight: 600;
  letter-spacing: -0.03em;
  margin: 0;
  color: #fff;
}

.card-grid {
  margin-top: 8px;
}

.workspace-card {
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 16px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.workspace-card:hover {
  background: rgba(255,255,255,0.07);
  border-color: rgba(255,255,255,0.14);
  transform: translateY(-2px);
}

.workspace-card :deep(.ant-card-body) {
  padding: 24px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.card-title {
  font-size: 18px;
  font-weight: 600;
  margin: 0;
  color: #fff;
}

.agent-tag {
  border-radius: 6px;
  font-size: 12px;
}

.card-desc {
  color: rgba(255,255,255,0.55);
  font-size: 14px;
  margin: 0 0 16px;
  line-height: 1.5;
  min-height: 42px;
}

.card-meta {
  display: flex;
  align-items: center;
  gap: 12px;
}

.meta-item {
  display: flex;
  align-items: baseline;
  gap: 4px;
}

.meta-value {
  font-size: 16px;
  font-weight: 600;
  color: #fff;
}

.meta-label {
  font-size: 13px;
  color: rgba(255,255,255,0.4);
}

.meta-divider {
  width: 1px;
  height: 16px;
  background: rgba(255,255,255,0.1);
}

.empty-state {
  margin-top: 80px;
}

.empty-state :deep(.ant-empty-description) {
  color: rgba(255,255,255,0.4);
}
</style>
