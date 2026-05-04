<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Table, Tag, Button, Input, Space } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'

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

    <Card>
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
        :customRow="(record: any) => ({ onClick: () => router.push({ name: 'story', params: { name, id: record.id } }) })"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'duration'">
            {{ record.duration_seconds ? `${record.duration_seconds}s` : '-' }}
          </template>
          <template v-if="column.key === 'status'">
            <StatusBadge :status="statusFor(record)" />
          </template>
        </template>
      </Table>
    </Card>
  </div>
</template>
