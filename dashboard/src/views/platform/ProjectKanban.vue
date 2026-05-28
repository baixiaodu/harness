<template>
  <div class="project-kanban">
    <div class="kanban-header">
      <h1>{{ store.currentProject?.name || 'Project' }}</h1>
      <a-button type="primary" @click="showCreateIssue = true">New Issue</a-button>
    </div>

    <div class="kanban-board">
      <div v-for="col in columns" :key="col.status" class="kanban-column">
        <div class="column-header" :style="{ borderTopColor: col.color }">
          <span>{{ col.label }}</span>
          <a-badge :count="getIssuesByStatus(col.status).length" :number-style="{ backgroundColor: col.color }" />
        </div>
        <div class="column-body">
          <a-card
            v-for="issue in getIssuesByStatus(col.status)"
            :key="issue.id"
            size="small"
            hoverable
            class="issue-card"
            @click="goToIssue(issue)"
          >
            <template #title>
              <span class="issue-number">#{{ issue.number }}</span>
              {{ issue.title }}
            </template>
            <template #extra>
              <a-tag :color="priorityColor(issue.priority)">{{ issue.priority }}</a-tag>
            </template>
            <div class="issue-assignee">
              <template v-if="issue.assignee_name">
                <span v-if="issue.assignee_type === 'agent'">🤖</span>
                <span v-else>👤</span>
                {{ issue.assignee_name }}
              </template>
              <span v-else style="color: #999">Unassigned</span>
            </div>
            <div class="issue-labels">
              <a-tag v-for="label in issue.labels" :key="label" size="small">{{ label }}</a-tag>
            </div>
          </a-card>
        </div>
      </div>
    </div>

    <a-modal v-model:open="showCreateIssue" title="New Issue" @ok="createIssue">
      <a-alert v-if="errorMsg" type="error" :message="errorMsg" style="margin-bottom: 16px" />
      <a-form layout="vertical">
        <a-form-item label="Title">
          <a-input v-model:value="newIssue.title" />
        </a-form-item>
        <a-form-item label="Description">
          <a-textarea v-model:value="newIssue.description" :rows="4" />
        </a-form-item>
        <a-form-item label="Priority">
          <a-select v-model:value="newIssue.priority">
            <a-select-option value="critical">Critical</a-select-option>
            <a-select-option value="high">High</a-select-option>
            <a-select-option value="medium">Medium</a-select-option>
            <a-select-option value="low">Low</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="Type">
          <a-select v-model:value="newIssue.issue_type">
            <a-select-option value="task">Task</a-select-option>
            <a-select-option value="bug">Bug</a-select-option>
            <a-select-option value="feature">Feature</a-select-option>
            <a-select-option value="epic">Epic</a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { usePlatformStore } from '../../stores/platform'
import * as api from '../../api/platform-client'

const store = usePlatformStore()
const route = useRoute()
const router = useRouter()

const showCreateIssue = ref(false)
const errorMsg = ref('')
const newIssue = ref({ title: '', description: '', priority: 'medium', issue_type: 'task' })

const columns = [
  { status: 'open', label: 'Open', color: '#1890ff' },
  { status: 'queued', label: 'Queued', color: '#722ed1' },
  { status: 'running', label: 'Running', color: '#fa8c16' },
  { status: 'completed', label: 'Completed', color: '#52c41a' },
  { status: 'failed', label: 'Failed', color: '#f5222d' },
]

onMounted(async () => {
  const wsId = route.params.workspace as string
  const projId = route.params.project as string
  if (store.currentProject?.id !== projId) {
    const ws = store.workspaces.find((w) => w.id === wsId)
    if (ws) {
      await store.selectWorkspace(ws)
      const proj = store.projects.find((p) => p.id === projId)
      if (proj) await store.selectProject(proj)
    }
  }
})

function getIssuesByStatus(status: string) {
  return store.issues.filter((i) => i.status === status)
}

function priorityColor(priority: string) {
  const map: Record<string, string> = { critical: 'red', high: 'orange', medium: 'blue', low: 'default' }
  return map[priority] || 'default'
}

function goToIssue(issue: any) {
  router.push(
    `/platform/w/${route.params.workspace}/p/${route.params.project}/i/${issue.id}`,
  )
}

async function createIssue() {
  const wsId = route.params.workspace as string
  const projId = route.params.project as string
  errorMsg.value = ''
  try {
    await api.createIssue(wsId, projId, newIssue.value)
    showCreateIssue.value = false
    newIssue.value = { title: '', description: '', priority: 'medium', issue_type: 'task' }
    store.fetchIssues()
  } catch (e: any) {
    errorMsg.value = e.response?.data?.detail || e.message || 'Failed to create issue'
  }
}
</script>

<style scoped>
.project-kanban {
  color: #fff;
}
.kanban-board {
  display: flex;
  gap: 16px;
  overflow-x: auto;
}
.kanban-column {
  flex: 0 0 280px;
  background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 16px;
  padding: 0;
}
.column-header {
  padding: 12px 16px;
  font-weight: 600;
  border-top: 3px solid;
  border-radius: 16px 16px 0 0;
  display: flex;
  justify-content: space-between;
  align-items: center;
  color: #fff;
}
.column-body {
  padding: 8px;
  max-height: 70vh;
  overflow-y: auto;
}
.issue-card {
  margin-bottom: 8px;
  background: rgba(255,255,255,0.06);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 12px;
}
.issue-number {
  color: rgba(255,255,255,0.4);
  margin-right: 4px;
}
.issue-assignee {
  font-size: 13px;
  margin-top: 4px;
  color: rgba(255,255,255,0.6);
}
.kanban-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}
.kanban-header h1 {
  font-size: 28px;
  font-weight: 600;
  margin: 0;
  color: #fff;
}
</style>
