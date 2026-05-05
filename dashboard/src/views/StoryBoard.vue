<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Table, Tag, Button, Input, Space, Popconfirm, message } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'
import { skipStory, retryStory } from '@/api/client'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const filterText = ref('')
const filterStatus = ref<'all' | 'passed' | 'pending' | 'skipped'>('all')

const columns = [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 120 },
  { title: 'Title', dataIndex: 'title', key: 'title' },
  { title: 'Phase', dataIndex: 'phase', key: 'phase', width: 80 },
  { title: 'Attempts', dataIndex: 'attempts', key: 'attempts', width: 90 },
  { title: 'Duration', key: 'duration', width: 100 },
  { title: 'Status', key: 'status', width: 120 },
  { title: 'Actions', key: 'actions', width: 160 },
]

const filteredStories = computed(() => {
  let list = store.currentState?.stories ?? []
  if (filterText.value) {
    const q = filterText.value.toLowerCase()
    list = list.filter((s: any) =>
      s.id.toLowerCase().includes(q) || s.title.toLowerCase().includes(q)
    )
  }
  if (filterStatus.value === 'passed') list = list.filter((s: any) => s.passes && !s.skipped)
  if (filterStatus.value === 'pending') list = list.filter((s: any) => !s.passes && !s.skipped)
  if (filterStatus.value === 'skipped') list = list.filter((s: any) => s.skipped)
  return list
})

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
})

onUnmounted(() => {
  store.stopRealtime()
})

async function handleSkip(storyId: string) {
  try {
    await skipStory(name.value, storyId)
    message.success(`Skipped ${storyId}`)
    store.loadProject(name.value)
  } catch {
    message.error(`Failed to skip ${storyId}`)
  }
}

async function handleRetry(storyId: string) {
  try {
    await retryStory(name.value, storyId)
    message.success(`Retried ${storyId}`)
    store.loadProject(name.value)
  } catch {
    message.error(`Failed to retry ${storyId}`)
  }
}

function statusFor(story: any) {
  if (story.skipped) return 'stopped_all_skipped'
  if (story.passes) return 'complete'
  return 'running'
}
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0;">{{ store.currentState?.project }}</h2>
        <div style="margin-top: 4px; color: #888;">Stories</div>
      </div>
      <Button @click="router.push({ name: 'project', params: { name } })">Back to Project</Button>
    </div>

    <div style="height: calc(100vh - 140px);">
      <Card
        style="height: 100%; display: flex; flex-direction: column; border-radius: 12px;"
        :body-style="{ flex: '1 1 0%', overflow: 'hidden', padding: '16px' }"
      >
        <Space style="margin-bottom: 16px;">
          <Input
            v-model:value="filterText"
            placeholder="Search stories..."
            style="width: 240px;"
            allow-clear
          />
          <Tag
            :color="filterStatus === 'all' ? 'blue' : undefined"
            style="cursor: pointer;"
            @click="filterStatus = 'all'"
          >All</Tag>
          <Tag
            :color="filterStatus === 'passed' ? 'green' : undefined"
            style="cursor: pointer;"
            @click="filterStatus = 'passed'"
          >Passed</Tag>
          <Tag
            :color="filterStatus === 'pending' ? 'orange' : undefined"
            style="cursor: pointer;"
            @click="filterStatus = 'pending'"
          >Pending</Tag>
          <Tag
            :color="filterStatus === 'skipped' ? 'red' : undefined"
            style="cursor: pointer;"
            @click="filterStatus = 'skipped'"
          >Skipped</Tag>
        </Space>

        <Table
          :columns="columns"
          :data-source="filteredStories"
          :pagination="{ pageSize: 50 }"
          size="small"
          row-key="id"
          :scroll="{ y: 'calc(100vh - 270px)' }"
          :customRow="(record: any) => ({ onClick: () => router.push({ name: 'story', params: { name, id: record.id } }) })"
        >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'duration'">
            {{ record.duration_seconds ? `${record.duration_seconds}s` : '-' }}
          </template>
          <template v-if="column.key === 'status'">
            <StatusBadge :status="statusFor(record)" />
          </template>
          <template v-if="column.key === 'actions'">
            <div @click.stop>
              <Space>
                <Popconfirm
                  title="Skip this story?"
                  ok-text="Skip"
                  @confirm="handleSkip(record.id)"
                >
                  <Button type="link" size="small" danger>Skip</Button>
                </Popconfirm>
                <Popconfirm
                  title="Retry this story?"
                  ok-text="Retry"
                  @confirm="handleRetry(record.id)"
                >
                  <Button type="link" size="small">Retry</Button>
                </Popconfirm>
              </Space>
            </div>
          </template>
        </template>
        </Table>
      </Card>
    </div>
  </div>
</template>
