<template>
  <div class="runtimes-view">
    <div class="page-header">
      <h1 class="page-title">Runtimes</h1>
      <a-space>
        <a-button type="primary" @click="openConnect">Connect Local Machine</a-button>
        <a-button @click="refresh">Refresh</a-button>
      </a-space>
    </div>

    <a-table
      :data-source="store.runtimes"
      :columns="columns"
      row-key="id"
      :loading="store.loading"
      class="dark-table"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'status'">
          <a-badge
            :status="record.status === 'online' ? 'success' : 'default'"
            :text="record.status"
          />
        </template>
        <template v-if="column.key === 'device'">
          {{ record.device_info?.hostname || '-' }}
        </template>
        <template v-if="column.key === 'last_seen'">
          {{ formatLastSeen(record.last_seen_at) }}
        </template>
        <template v-if="column.key === 'actions'">
          <a-popconfirm
            title="Remove this runtime?"
            ok-text="Yes"
            cancel-text="No"
            @confirm="removeRuntime(record.id)"
          >
            <a>Remove</a>
          </a-popconfirm>
        </template>
      </template>
    </a-table>

    <a-empty
      v-if="store.runtimes.length === 0 && !store.loading"
      description="No runtimes registered"
      class="empty-state"
    >
      <template #description>
        <p style="color: rgba(255,255,255,0.4)">No runtimes registered</p>
        <a-button type="primary" @click="openConnect">Connect Local Machine</a-button>
      </template>
    </a-empty>

    <!-- Connect Local Machine Modal -->
    <a-modal
      v-model:open="showConnectModal"
      title="Connect Local Machine"
      :footer="null"
      width="680px"
      wrap-class-name="runtime-connect-modal"
      @cancel="showConnectModal = false"
    >
      <div class="connect-body">
        <p class="connect-desc">
          Run the following command on your local machine to register it as a runtime for this workspace.
        </p>

        <div class="connect-code">
          <pre>{{ connectCommand }}</pre>
          <a-button class="connect-copy" size="small" @click="copyCommand">
            {{ copied ? 'Copied!' : 'Copy' }}
          </a-button>
        </div>

        <div class="connect-steps">
          <div class="connect-step">
            <span class="connect-step-num">1</span>
            <span class="connect-step-text">
              Ensure <code>harness</code> CLI is installed: <code>pip install harness</code>
            </span>
          </div>
          <div class="connect-step">
            <span class="connect-step-num">2</span>
            <span class="connect-step-text">Copy the command above and run it in your terminal</span>
          </div>
          <div class="connect-step">
            <span class="connect-step-num">3</span>
            <span class="connect-step-text">The daemon will auto-register and appear in this list</span>
          </div>
        </div>

        <a-divider />

        <p class="connect-hint">
          <strong>Note:</strong> The token in the command is your current session token.
          Keep it secure and do not share it.
        </p>
      </div>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { message } from 'ant-design-vue'
import { usePlatformStore } from '@/stores/platform'
import * as api from '@/api/platform-client'

const store = usePlatformStore()
const route = useRoute()

const showConnectModal = ref(false)
const copied = ref(false)

const columns = [
  { title: 'Name', dataIndex: 'name', key: 'name' },
  { title: 'Provider', dataIndex: 'provider', key: 'provider' },
  { title: 'Mode', dataIndex: 'runtime_mode', key: 'runtime_mode' },
  { title: 'Device', key: 'device' },
  { title: 'Status', key: 'status' },
  { title: 'Last Seen', key: 'last_seen' },
  { title: 'Actions', key: 'actions' },
]

const workspaceId = computed(() => {
  return store.currentWorkspace?.id || ''
})

const connectCommand = computed(() => {
  const wsId = workspaceId.value || '<workspace-id>'
  const token = localStorage.getItem('platform_token') || '<your-token>'
  const serverUrl = window.location.origin.includes('localhost')
    ? 'http://127.0.0.1:8000'
    : window.location.origin

  return `HARNESS_PLATFORM_TOKEN=${token} harness daemon start \\\n  --server-url ${serverUrl} \\\n  --workspace-id ${wsId}`
})

function openConnect() {
  if (!workspaceId.value) {
    message.warning('Please select a workspace first')
    return
  }
  showConnectModal.value = true
}

onMounted(async () => {
  if (store.currentWorkspace) {
    store.fetchRuntimes()
    return
  }
  // Workspace not loaded yet — fetch list and match by slug from route
  await store.fetchWorkspaces()
  const slug = route.params.workspace as string
  const matched = store.workspaces.find((w) => w.slug === slug)
  if (matched) {
    await store.selectWorkspace(matched)
  } else if (store.workspaces.length > 0) {
    await store.selectWorkspace(store.workspaces[0])
  }
})

watch(workspaceId, (id) => {
  if (id) store.fetchRuntimes()
})

function refresh() {
  store.fetchRuntimes()
}

async function removeRuntime(id: string) {
  try {
    await api.removeRuntime(id)
    store.fetchRuntimes()
  } catch (e) {
    // ignore
  }
}

async function copyCommand() {
  try {
    await navigator.clipboard.writeText(connectCommand.value)
    copied.value = true
    message.success('Command copied to clipboard')
    setTimeout(() => { copied.value = false }, 2000)
  } catch {
    message.error('Failed to copy')
  }
}

function formatLastSeen(ts: string | null) {
  if (!ts) return 'Never'
  const date = new Date(ts)
  const diff = (Date.now() - date.getTime()) / 1000
  if (diff < 60) return 'Just now'
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`
  return `${Math.floor(diff / 86400)}d ago`
}
</script>

<style scoped>
.runtimes-view {
  color: #fff;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 24px;
}

.page-title {
  font-size: 28px;
  font-weight: 600;
  margin: 0;
  color: #fff;
}

.empty-state :deep(.ant-empty-description) {
  color: rgba(255, 255, 255, 0.4);
}

/* Modal body styles — works on both light/dark modal backgrounds */
.connect-body {
  padding: 4px 0;
}

.connect-desc {
  color: rgba(0, 0, 0, 0.65);
  margin-bottom: 16px;
  font-size: 14px;
}

.connect-code {
  position: relative;
  background: #0d1117;
  border: 1px solid #30363d;
  border-radius: 8px;
  padding: 16px 20px;
  margin-bottom: 20px;
  overflow-x: auto;
}

.connect-code pre {
  margin: 0;
  padding: 0;
  font-family: 'Fira Code', 'Courier New', ui-monospace, monospace;
  font-size: 13px;
  color: #c9d1d9;
  line-height: 1.6;
  white-space: pre;
  word-break: normal;
  overflow-wrap: normal;
}

.connect-copy {
  position: absolute;
  top: 10px;
  right: 10px;
}

.connect-steps {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 16px;
}

.connect-step {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.connect-step-num {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #1677ff;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}

.connect-step-text {
  color: rgba(0, 0, 0, 0.75);
  font-size: 14px;
  line-height: 1.5;
  padding-top: 2px;
}

.connect-step-text code {
  background: rgba(0, 0, 0, 0.06);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 12px;
  color: rgba(0, 0, 0, 0.75);
}

.connect-hint {
  color: rgba(0, 0, 0, 0.45);
  font-size: 13px;
  margin: 0;
}

.connect-hint strong {
  color: rgba(0, 0, 0, 0.65);
}
</style>
