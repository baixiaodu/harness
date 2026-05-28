<template>
  <div class="issue-detail" v-if="issue">
    <a-page-header class="dark-page-header" @back="goBack" :title="'#' + issue.number + ' ' + issue.title">
      <template #tags>
        <a-tag :color="statusColor(issue.status)">{{ issue.status }}</a-tag>
        <a-tag :color="priorityColor(issue.priority)">{{ issue.priority }}</a-tag>
      </template>
      <template #extra>
        <a-space>
          <a-dropdown>
            <a-button>Assign</a-button>
            <template #overlay>
              <a-menu @click="handleAssign">
                <a-menu-item-group title="Agents">
                  <a-menu-item v-for="a in store.agents" :key="'agent-' + a.id" :data-type="'agent'" :data-id="a.id">
                    🤖 {{ a.display_name }}
                    <a-tag v-if="a.status === 'online'" color="green" size="small">Online</a-tag>
                  </a-menu-item>
                </a-menu-item-group>
              </a-menu>
            </template>
          </a-dropdown>
          <a-dropdown>
            <a-button>Change Status</a-button>
            <template #overlay>
              <a-menu @click="handleStatusChange">
                <a-menu-item key="open">Open</a-menu-item>
                <a-menu-item key="queued">Queued</a-menu-item>
                <a-menu-item key="running">Running</a-menu-item>
                <a-menu-item key="completed">Completed</a-menu-item>
                <a-menu-item key="failed">Failed</a-menu-item>
              </a-menu>
            </template>
          </a-dropdown>
        </a-space>
      </template>
    </a-page-header>

    <a-row :gutter="16">
      <a-col :span="16">
        <a-card title="Description">
          <div class="issue-description">{{ issue.description || 'No description' }}</div>
        </a-card>

        <a-card title="Activity" style="margin-top: 16px">
          <a-timeline>
            <a-timeline-item v-for="c in comments" :key="c.id">
              <strong>{{ c.author_name || 'Unknown' }}</strong>
              <a-tag v-if="c.author_type === 'agent'" color="purple" size="small">Agent</a-tag>
              <a-tag v-if="c.comment_type === 'status_change'" color="blue" size="small">Status</a-tag>
              <div>{{ c.content }}</div>
              <div style="color: #999; font-size: 12px">{{ formatTime(c.created_at) }}</div>
            </a-timeline-item>
          </a-timeline>

          <a-alert v-if="errorMsg" type="error" :message="errorMsg" style="margin-top: 12px" />
          <a-textarea v-model:value="newComment" placeholder="Add a comment..." :rows="3" style="margin-top: 12px" />
          <a-button type="primary" @click="addComment" style="margin-top: 8px">Comment</a-button>
        </a-card>
      </a-col>

      <a-col :span="8">
        <a-card title="Details" size="small">
          <p><strong>Assignee:</strong>
            <span v-if="issue.assignee_name">
              {{ issue.assignee_type === 'agent' ? '🤖' : '👤' }} {{ issue.assignee_name }}
            </span>
            <span v-else style="color: #999">Unassigned</span>
          </p>
          <p><strong>Priority:</strong> {{ issue.priority }}</p>
          <p><strong>Type:</strong> {{ issue.issue_type }}</p>
          <p><strong>Created:</strong> {{ formatTime(issue.created_at) }}</p>
          <p v-if="issue.due_date"><strong>Due:</strong> {{ formatTime(issue.due_date) }}</p>
        </a-card>

        <a-card title="Labels" size="small" style="margin-top: 16px">
          <a-tag v-for="label in issue.labels" :key="label">{{ label }}</a-tag>
          <span v-if="!issue.labels?.length" style="color: #999">No labels</span>
        </a-card>
      </a-col>
    </a-row>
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

const issue = ref<any>(null)
const comments = ref<any[]>([])
const newComment = ref('')
const errorMsg = ref('')

const wsId = route.params.workspace as string
const projId = route.params.project as string
const issueId = route.params.issueId as string

onMounted(async () => {
  // Fetch issue detail
  const { data } = await api.platformApi.get(`/workspaces/${wsId}/projects/${projId}/issues/${issueId}`)
  issue.value = data

  // Fetch comments
  const { data: commentData } = await api.platformApi.get(
    `/workspaces/${wsId}/projects/${projId}/issues/${issueId}/comments`,
  )
  comments.value = commentData
})

function goBack() {
  router.push(`/platform/w/${wsId}/p/${projId}`)
}

function statusColor(status: string) {
  const map: Record<string, string> = { open: 'blue', queued: 'purple', running: 'orange', completed: 'green', failed: 'red', cancelled: 'default' }
  return map[status] || 'default'
}

function priorityColor(priority: string) {
  const map: Record<string, string> = { critical: 'red', high: 'orange', medium: 'blue', low: 'default' }
  return map[priority] || 'default'
}

async function handleAssign({ key }: any) {
  // Parse agent id from key format "agent-{id}"
  if (key.startsWith('agent-')) {
    const agentId = key.replace('agent-', '')
    await api.assignIssue(wsId, projId, issueId, 'agent', agentId)
    // Refresh
    const { data } = await api.platformApi.get(`/workspaces/${wsId}/projects/${projId}/issues/${issueId}`)
    issue.value = data
  }
}

async function handleStatusChange({ key }: any) {
  await api.changeIssueStatus(wsId, projId, issueId, key)
  const { data } = await api.platformApi.get(`/workspaces/${wsId}/projects/${projId}/issues/${issueId}`)
  issue.value = data
}

async function addComment() {
  if (!newComment.value.trim()) return
  errorMsg.value = ''
  try {
    await api.platformApi.post(
      `/workspaces/${wsId}/projects/${projId}/issues/${issueId}/comments`,
      { content: newComment.value },
    )
    newComment.value = ''
    const { data } = await api.platformApi.get(
      `/workspaces/${wsId}/projects/${projId}/issues/${issueId}/comments`,
    )
    comments.value = data
  } catch (e: any) {
    errorMsg.value = e.response?.data?.detail || e.message || 'Failed to add comment'
  }
}

function formatTime(dateStr: string) {
  return new Date(dateStr).toLocaleString()
}
</script>
