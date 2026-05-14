<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Tag, Button, Input, Space, Popconfirm, message, Badge } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'
import { skipStory, retryStory } from '@/api/client'
import type { StorySummary } from '@/api/client'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const filterText = ref('')
const filterStatus = ref<'all' | 'passed' | 'pending' | 'skipped'>('all')
const filterPhase = ref<number | 'all'>(
  route.query.phase ? Number(route.query.phase) : 'all'
)

const allPhases = computed(() => {
  const phases = new Set<number>()
  for (const s of store.currentState?.stories ?? []) {
    if (s.phase) phases.add(s.phase)
  }
  return Array.from(phases).sort((a, b) => a - b)
})

interface KanbanColumn {
  key: string
  title: string
  color: string
  bgColor: string
  borderColor: string
  stories: StorySummary[]
}

const allStories = computed(() => {
  let list = store.currentState?.stories ?? []
  if (filterText.value) {
    const q = filterText.value.toLowerCase()
    list = list.filter((s: StorySummary) =>
      s.id.toLowerCase().includes(q) || s.title.toLowerCase().includes(q)
    )
  }
  if (filterStatus.value === 'passed') list = list.filter((s: StorySummary) => s.passes && !s.skipped)
  if (filterStatus.value === 'pending') list = list.filter((s: StorySummary) => !s.passes && !s.skipped)
  if (filterStatus.value === 'skipped') list = list.filter((s: StorySummary) => s.skipped)
  if (filterPhase.value !== 'all') list = list.filter((s: StorySummary) => s.phase === filterPhase.value)
  return list
})

const columns = computed<KanbanColumn[]>(() => {
  const pending = allStories.value.filter((s: StorySummary) => !s.passes && !s.skipped)
  const passed = allStories.value.filter((s: StorySummary) => s.passes && !s.skipped)
  const skipped = allStories.value.filter((s: StorySummary) => s.skipped)

  return [
    {
      key: 'pending',
      title: 'Pending',
      color: '#fa8c16',
      bgColor: '#fff7e6',
      borderColor: '#ffd591',
      stories: pending,
    },
    {
      key: 'passed',
      title: 'Passed',
      color: '#52c41a',
      bgColor: '#f6ffed',
      borderColor: '#b7eb8f',
      stories: passed,
    },
    {
      key: 'skipped',
      title: 'Skipped',
      color: '#ff4d4f',
      bgColor: '#fff1f0',
      borderColor: '#ffa39e',
      stories: skipped,
    },
  ]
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

function statusFor(story: StorySummary) {
  if (story.skipped) return 'stopped_all_skipped'
  if (story.passes) return 'complete'
  return 'running'
}

function formatDuration(seconds: number) {
  if (!seconds) return '-'
  if (seconds < 60) return `${seconds}s`
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return s > 0 ? `${m}m ${s}s` : `${m}m`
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

    <Space style="margin-bottom: 16px;" wrap>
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
      <span v-if="allPhases.length" style="color: #d9d9d9;">|</span>
      <Tag
        v-for="ph in allPhases"
        :key="ph"
        :color="filterPhase === ph ? 'purple' : undefined"
        style="cursor: pointer;"
        @click="filterPhase = filterPhase === ph ? 'all' : ph"
      >Phase {{ ph }}</Tag>
    </Space>

    <div class="kanban-board">
      <div
        v-for="col in columns"
        :key="col.key"
        class="kanban-column"
        :style="{ backgroundColor: col.bgColor, borderColor: col.borderColor }"
      >
        <div class="kanban-column-header" :style="{ borderBottomColor: col.borderColor }">
          <div class="kanban-column-title">
            <span
              class="kanban-column-dot"
              :style="{ backgroundColor: col.color }"
            />
            {{ col.title }}
            <Badge
              :count="col.stories.length"
              :style="{ backgroundColor: col.color }"
            />
          </div>
        </div>

        <div class="kanban-column-body">
          <div
            v-for="story in col.stories"
            :key="story.id"
            class="kanban-card"
            @click="router.push({ name: 'story', params: { name, id: story.id } })"
          >
            <div class="kanban-card-header">
              <span class="kanban-card-id">{{ story.id }}</span>
              <StatusBadge :status="statusFor(story)" />
            </div>

            <div class="kanban-card-title">{{ story.title }}</div>

            <div class="kanban-card-meta">
              <span class="kanban-meta-item">
                <span class="kanban-meta-label">Phase</span>
                <span class="kanban-meta-value">{{ story.phase }}</span>
              </span>
              <span class="kanban-meta-item">
                <span class="kanban-meta-label">Attempts</span>
                <span class="kanban-meta-value">{{ story.attempts }}</span>
              </span>
              <span class="kanban-meta-item">
                <span class="kanban-meta-label">Duration</span>
                <span class="kanban-meta-value">{{ formatDuration(story.duration_seconds) }}</span>
              </span>
            </div>

            <div v-if="!story.passes && !story.skipped" class="kanban-card-actions" @click.stop>
              <Space size="small">
                <Popconfirm
                  title="Skip this story?"
                  ok-text="Skip"
                  @confirm="handleSkip(story.id)"
                >
                  <Button type="link" size="small" danger>Skip</Button>
                </Popconfirm>
                <Popconfirm
                  title="Retry this story?"
                  ok-text="Retry"
                  @confirm="handleRetry(story.id)"
                >
                  <Button type="link" size="small">Retry</Button>
                </Popconfirm>
              </Space>
            </div>
          </div>

          <div v-if="col.stories.length === 0" class="kanban-empty">
            No stories
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.kanban-board {
  display: flex;
  gap: 16px;
  height: calc(100vh - 200px);
  overflow-x: auto;
  padding-bottom: 8px;
}

.kanban-column {
  flex: 1;
  min-width: 300px;
  max-width: 400px;
  border-radius: 12px;
  border: 1px solid;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.kanban-column-header {
  padding: 12px 16px;
  border-bottom: 1px solid;
  flex-shrink: 0;
}

.kanban-column-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 14px;
  color: #262626;
}

.kanban-column-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.kanban-column-body {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.kanban-card {
  background: #fff;
  border-radius: 8px;
  padding: 12px;
  cursor: pointer;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.06);
  transition: box-shadow 0.2s, transform 0.2s;
  border: 1px solid #f0f0f0;
}

.kanban-card:hover {
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  transform: translateY(-1px);
}

.kanban-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.kanban-card-id {
  font-family: monospace;
  font-size: 12px;
  color: #8c8c8c;
  font-weight: 500;
}

.kanban-card-title {
  font-size: 13px;
  font-weight: 500;
  color: #262626;
  line-height: 1.4;
  margin-bottom: 10px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.kanban-card-meta {
  display: flex;
  gap: 12px;
  margin-bottom: 8px;
}

.kanban-meta-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.kanban-meta-label {
  font-size: 11px;
  color: #bfbfbf;
}

.kanban-meta-value {
  font-size: 12px;
  color: #595959;
  font-weight: 500;
}

.kanban-card-actions {
  padding-top: 8px;
  border-top: 1px solid #f0f0f0;
  margin-top: 4px;
}

.kanban-empty {
  text-align: center;
  padding: 32px 16px;
  color: #bfbfbf;
  font-size: 13px;
}

@media (max-width: 1024px) {
  .kanban-board {
    flex-direction: column;
    height: auto;
    overflow-x: visible;
  }

  .kanban-column {
    max-width: none;
    min-width: auto;
    max-height: 600px;
  }
}
</style>
