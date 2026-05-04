<script setup lang="ts">
import { onMounted, onUnmounted, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Row, Col, Statistic, Button, Spin } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
})

onUnmounted(() => {
  store.stopRealtime()
})
</script>

<template>
  <Spin :spinning="store.loading">
    <div v-if="store.currentState">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
        <div>
          <h2 style="margin: 0;">{{ store.currentState.project }}</h2>
          <div style="margin-top: 8px;">
            <StatusBadge :status="store.currentState.status" />
            <span v-if="store.currentState.phase" style="margin-left: 12px; color: #888;">
              Phase {{ store.currentState.phase.current }}/{{ store.currentState.phase.total }} — {{ store.currentState.phase.title }}
            </span>
          </div>
        </div>
        <div style="display: flex; gap: 8px;">
          <Button @click="router.push({ name: 'stories', params: { name } })">Stories</Button>
          <Button @click="router.push({ name: 'logs', params: { name } })">Logs</Button>
        </div>
      </div>

      <Row :gutter="[16, 16]">
        <Col :xs="12" :sm="6">
          <Card>
            <Statistic title="Completed" :value="store.completedCount" />
          </Card>
        </Col>
        <Col :xs="12" :sm="6">
          <Card>
            <Statistic title="Pending" :value="store.pendingCount" />
          </Card>
        </Col>
        <Col :xs="12" :sm="6">
          <Card>
            <Statistic title="Skipped" :value="store.skippedCount" />
          </Card>
        </Col>
        <Col :xs="12" :sm="6">
          <Card>
            <Statistic title="Total" :value="store.currentState.stories.length" />
          </Card>
        </Col>
      </Row>

      <Card title="Current Story" style="margin-top: 16px;">
        <div v-if="store.currentState.current_story?.id">
          <strong>{{ store.currentState.current_story.id }}</strong>
          — {{ store.currentState.current_story.title || 'Untitled' }}
          <div style="color: #888; margin-top: 4px;">
            Attempt #{{ store.currentState.current_story.attemptNumber || 1 }}
            | Timeout: {{ store.currentState.current_story.timeoutSeconds || 900 }}s
          </div>
        </div>
        <div v-else style="color: #888;">No active story</div>
      </Card>

      <Card title="Overseer Status" style="margin-top: 16px;">
        <div v-if="store.currentState.overseer">
          <Row :gutter="16">
            <Col :span="8">Health: <strong>{{ store.currentState.overseer.health || 'unknown' }}</strong></Col>
            <Col :span="8">Spin Count: <strong>{{ store.currentState.overseer.spinCount ?? 0 }}</strong></Col>
            <Col :span="8">Memory: <strong>{{ store.currentState.overseer.memoryFreeMB ?? '?' }} MB</strong></Col>
          </Row>
        </div>
        <div v-else style="color: #888;">No overseer data</div>
      </Card>
    </div>
  </Spin>
</template>
