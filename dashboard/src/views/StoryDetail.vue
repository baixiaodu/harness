<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Button, Timeline, TimelineItem, Tag, Empty, Space, Popconfirm, message, Modal, Spin } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'
import { skipStory, retryStory, getDiagnostic } from '@/api/client'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)
const storyId = computed(() => route.params.id as string)

const story = computed(() =>
  store.currentState?.stories.find((s: any) => s.id === storyId.value)
)

const failures = computed(() =>
  (store.currentState?.failure_history ?? []).filter(
    (f: any) => f.storyId === storyId.value
  )
)

const diagnostics = computed(() =>
  (store.currentState?.diagnostics ?? []).filter((d: any) =>
    d.name?.includes(storyId.value)
  )
)

const diagModalVisible = ref(false)
const diagModalTitle = ref('')
const diagModalContent = ref('')
const diagModalLoading = ref(false)

async function openDiagModal(d: any) {
  diagModalVisible.value = true
  diagModalTitle.value = d.name
  diagModalContent.value = ''
  diagModalLoading.value = true
  try {
    diagModalContent.value = await getDiagnostic(name.value, d.path)
  } catch {
    diagModalContent.value = 'Failed to load diagnostic content.'
  } finally {
    diagModalLoading.value = false
  }
}

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
})

onUnmounted(() => {
  store.stopRealtime()
})

async function handleSkip() {
  if (!storyId.value) return
  try {
    await skipStory(name.value, storyId.value)
    message.success(`Skipped ${storyId.value}`)
    store.loadProject(name.value)
  } catch {
    message.error(`Failed to skip ${storyId.value}`)
  }
}

async function handleRetry() {
  if (!storyId.value) return
  try {
    await retryStory(name.value, storyId.value)
    message.success(`Retried ${storyId.value}`)
    store.loadProject(name.value)
  } catch {
    message.error(`Failed to retry ${storyId.value}`)
  }
}

function statusFor(s: any) {
  if (!s) return 'unknown'
  if (s.skipped) return 'stopped_all_skipped'
  if (s.passes) return 'complete'
  return 'running'
}
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0;">{{ store.currentState?.project }}</h2>
        <div style="margin-top: 4px; color: #888;">Story: {{ storyId }}</div>
      </div>
      <Button @click="router.push({ name: 'stories', params: { name } })">Back to Stories</Button>
    </div>

    <Card title="Story Info" style="margin-bottom: 16px;">
      <div v-if="story">
        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 12px; flex-wrap: wrap;">
          <strong>{{ story.id }}</strong>
          <StatusBadge :status="statusFor(story)" />
          <Space>
            <Popconfirm
              title="Skip this story?"
              ok-text="Skip"
              @confirm="handleSkip"
            >
              <Button type="primary" danger size="small">Skip</Button>
            </Popconfirm>
            <Popconfirm
              title="Retry this story?"
              ok-text="Retry"
              @confirm="handleRetry"
            >
              <Button type="primary" size="small">Retry</Button>
            </Popconfirm>
          </Space>
        </div>
        <div><strong>Title:</strong> {{ story.title || 'Untitled' }}</div>
        <div><strong>Phase:</strong> {{ story.phase }}</div>
        <div><strong>Attempts:</strong> {{ story.attempts }}</div>
        <div><strong>Duration:</strong> {{ story.duration_seconds ? `${story.duration_seconds}s` : 'N/A' }}</div>
      </div>
      <Empty v-else description="Story not found" />
    </Card>

    <Card title="Failure History" style="margin-bottom: 16px;">
      <div v-if="failures.length">
        <Timeline>
          <TimelineItem v-for="(f, idx) in failures" :key="idx">
            <div><Tag color="red">Failure #{{ idx + 1 }}</Tag></div>
            <div style="margin-top: 4px; color: #555;">
              {{ f.error || 'No error message' }}
            </div>
            <div v-if="f.timestamp" style="color: #888; font-size: 12px;">
              {{ new Date(f.timestamp as string).toLocaleString() }}
            </div>
          </TimelineItem>
        </Timeline>
      </div>
      <Empty v-else description="No failures recorded" />
    </Card>

    <Card title="Diagnostics">
      <div v-if="diagnostics.length">
        <div
          v-for="d in diagnostics"
          :key="d.name as string"
          style="display: flex; justify-content: space-between; padding: 8px 0; border-bottom: 1px solid #f0f0f0;"
        >
          <div>
            <Tag :color="d.type === 'crash' ? 'red' : 'orange'">{{ d.type }}</Tag>
            <span style="margin-left: 8px;">{{ d.name }}</span>
          </div>
          <Button
            type="link"
            size="small"
            @click="openDiagModal(d)"
          >View Content</Button>
        </div>
      </div>
      <Empty v-else description="No diagnostics" />
    </Card>

    <Modal
      v-model:visible="diagModalVisible"
      :title="diagModalTitle"
      width="800px"
      :footer="null"
    >
      <Spin :spinning="diagModalLoading">
        <pre style="margin: 0; padding: 12px; background: #f6f8fa; border-radius: 6px; font-size: 12px; line-height: 1.5; overflow: auto; max-height: 60vh; white-space: pre-wrap; word-break: break-word;">{{ diagModalContent }}</pre>
      </Spin>
    </Modal>
  </div>
</template>
