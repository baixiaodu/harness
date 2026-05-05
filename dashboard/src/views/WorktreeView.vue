<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Button, Tag, Spin, Empty, Table, Popconfirm, message } from 'ant-design-vue'
import { BranchesOutlined } from '@ant-design/icons-vue'
import { useProjectStore } from '@/stores/project'
import { getWorktrees, removeWorktree } from '@/api/client'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const worktreeData = ref<Record<string, any> | null>(null)
const loading = ref(false)

const columns = [
  { title: 'Path', dataIndex: 'path', key: 'path' },
  { title: 'Branch / HEAD', key: 'branch', width: 200 },
  { title: 'Active', key: 'active', width: 100 },
  { title: 'Source', key: 'from_git', width: 100 },
  { title: 'Actions', key: 'actions', width: 120 },
]

async function loadWorktrees() {
  loading.value = true
  try {
    worktreeData.value = await getWorktrees(name.value)
  } catch {
    worktreeData.value = { enabled: false, worktrees: [] }
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
  loadWorktrees()
})

onUnmounted(() => {
  store.stopRealtime()
})

async function handleRemove(wtPath: string) {
  try {
    await removeWorktree(name.value, wtPath)
    message.success('Worktree removed')
    loadWorktrees()
  } catch {
    message.error('Failed to remove worktree')
  }
}

function formatPath(path: string) {
  const projectPath = store.currentState?.project
  if (!projectPath) return path
  // Try to show relative path
  try {
    const idx = path.indexOf('/.ralph-worktrees/')
    if (idx >= 0) {
      return path.slice(idx + 1)
    }
  } catch { /* noop */ }
  return path
}
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0; font-size: 22px; font-weight: 600; color: #1f1f1f;">
          <BranchesOutlined style="margin-right: 10px; color: #1890ff;" />
          {{ store.currentState?.project }}
        </h2>
        <div style="margin-top: 4px; color: #888;">Worktrees</div>
      </div>
      <Button @click="router.push({ name: 'project', params: { name } })">Back to Project</Button>
    </div>

    <div style="height: calc(100vh - 140px);">
      <Spin :spinning="loading" style="height: 100%;">
        <div v-if="worktreeData" style="height: 100%; display: flex; flex-direction: column;">
          <Card
            v-if="worktreeData.enabled"
            style="border-radius: 12px; margin-bottom: 16px; flex-shrink: 0;"
            :body-style="{ padding: '16px 20px' }"
          >
            <div style="display: flex; gap: 24px; font-size: 13px;">
              <div>
                <span style="color: #888;">Total:</span>
                <strong style="margin-left: 6px;">{{ (worktreeData.worktrees as any[]).length }}</strong>
              </div>
              <div v-if="worktreeData.active">
                <span style="color: #888;">Active:</span>
                <Tag color="blue" style="margin-left: 6px;">{{ formatPath(worktreeData.active as string) }}</Tag>
              </div>
            </div>
          </Card>

          <Card
            v-if="worktreeData.enabled"
            style="border-radius: 12px; flex: 1; min-height: 0; display: flex; flex-direction: column;"
            :body-style="{ flex: '1 1 0%', overflow: 'hidden', padding: '16px' }"
          >
            <Table
              :columns="columns"
              :data-source="(worktreeData.worktrees as any[])"
              size="small"
              row-key="path"
              :pagination="false"
              :scroll="{ y: 'calc(100vh - 300px)' }"
            >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'path'">
                <div style="font-family: monospace; font-size: 12px;">{{ formatPath(record.path) }}</div>
              </template>
              <template v-if="column.key === 'branch'">
                <Tag v-if="record.branch" color="blue" size="small">{{ record.branch }}</Tag>
                <Tag v-else-if="record.detached" color="orange" size="small">detached</Tag>
                <Tag v-else color="default" size="small">{{ record.head?.slice(0, 8) || 'unknown' }}</Tag>
              </template>
              <template v-if="column.key === 'active'">
                <Tag v-if="record.active" color="green" size="small">Active</Tag>
                <span v-else style="color: #888; font-size: 12px;">—</span>
              </template>
              <template v-if="column.key === 'from_git'">
                <Tag v-if="record.from_git" color="blue" size="small">git</Tag>
                <Tag v-else color="default" size="small">fs</Tag>
              </template>
              <template v-if="column.key === 'actions'">
                <Popconfirm
                  title="Remove this worktree?"
                  ok-text="Remove"
                  @confirm="handleRemove(record.path)"
                >
                  <Button type="link" size="small" danger>Remove</Button>
                </Popconfirm>
              </template>
            </template>
            </Table>
          </Card>

          <Card v-else style="border-radius: 12px; text-align: center; padding: 40px;"
          >
            <Empty description="Worktree not enabled">
              <template #image>
                <BranchesOutlined style="font-size: 48px; color: #d9d9d9;" />
              </template>
            </Empty>
            <div style="margin-top: 16px; color: #888; font-size: 13px;">
              Set <code>RALPH_WORKTREE=1</code> environment variable to enable worktree mode.
            </div>
          </Card>
        </div>
      </Spin>
    </div>
  </div>
</template>

<style scoped>
:deep(.ant-spin-nested-loading) {
  height: 100%;
}
:deep(.ant-spin-container) {
  height: 100%;
}
</style>
