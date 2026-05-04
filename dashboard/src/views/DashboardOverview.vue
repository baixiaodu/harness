<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { Card, Row, Col, Progress, Spin } from 'ant-design-vue'
import { useProjectStore } from '@/stores/project'
import StatusBadge from '@/components/StatusBadge.vue'

const store = useProjectStore()
const router = useRouter()

onMounted(() => {
  store.loadProjects()
})
</script>

<template>
  <div>
    <h2 style="margin-bottom: 24px;">Projects</h2>
    <Spin :spinning="store.projects.length === 0" />
    <Row :gutter="[16, 16]">
      <Col v-for="p in store.projects" :key="p.name" :xs="24" :sm="12" :md="8" :lg="6">
        <Card
          :title="p.name"
          hoverable
          @click="router.push({ name: 'project', params: { name: p.name } })"
        >
          <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 12px;">
            <StatusBadge :status="p.status" />
            <span style="color: #888; font-size: 12px;">Phase {{ p.phase }}/{{ p.total_phases }}</span>
          </div>
          <Progress
            :percent="p.total_stories > 0 ? Math.round((p.completed_stories / p.total_stories) * 100) : 0"
            :format="() => `${p.completed_stories}/${p.total_stories}`"
          />
          <div style="margin-top: 8px; color: #888; font-size: 12px;">
            Pending: {{ p.pending_stories }} | Last: {{ p.last_updated ? new Date(p.last_updated).toLocaleString() : 'N/A' }}
          </div>
        </Card>
      </Col>
    </Row>
  </div>
</template>
