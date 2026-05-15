<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Card, Row, Col, Progress, Spin, Tag, Modal, Input, message } from 'ant-design-vue'
import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  CloseCircleOutlined,
  FolderOpenOutlined,
  PlusOutlined,
} from '@ant-design/icons-vue'
import { useProjectStore } from '@/stores/project'

const store = useProjectStore()
const router = useRouter()

onMounted(() => {
  store.loadProjects()
})

const showNewProject = ref(false)
const newProjectName = ref('')
const creating = ref(false)
const createError = ref('')

function statusIcon(status: string) {
  if (status === 'complete') return CheckCircleOutlined
  if (status === 'running' || status === 'recovering') return ClockCircleOutlined
  return CloseCircleOutlined
}

function statusColor(status: string) {
  if (status === 'complete') return '#52c41a'
  if (status === 'running') return '#1890ff'
  if (status === 'recovering') return '#fa8c16'
  return '#ff4d4f'
}

function openNewProject() {
  newProjectName.value = ''
  createError.value = ''
  showNewProject.value = true
}

async function handleCreateProject() {
  const name = newProjectName.value.trim()
  if (!name) return
  if (!/^[a-zA-Z0-9_-]+$/.test(name)) {
    createError.value = 'Only letters, numbers, hyphens, and underscores allowed'
    return
  }
  creating.value = true
  createError.value = ''
  try {
    await store.createProject(name)
    showNewProject.value = false
    message.success(`Project '${name}' created`)
    router.push({ name: 'project', params: { name } })
  } catch (e: any) {
    const detail = e?.response?.data?.detail || e?.message || 'Unknown error'
    createError.value = typeof detail === 'string' ? detail : JSON.stringify(detail)
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <div>
    <div style="margin-bottom: 32px; display: flex; justify-content: space-between; align-items: flex-start;">
      <div>
        <h2 style="margin: 0; font-size: 24px; font-weight: 600; color: #1f1f1f;">
          <FolderOpenOutlined style="margin-right: 10px; color: #1890ff;" />
          Projects
        </h2>
        <p style="margin: 8px 0 0; color: #888; font-size: 14px;">
          {{ store.projects.length }} project(s) in workspace
        </p>
      </div>
      <a-button type="primary" size="large" @click="openNewProject">
        <template #icon><PlusOutlined /></template>
        New Project
      </a-button>
    </div>

    <!-- New Project Modal -->
    <Modal
      v-model:open="showNewProject"
      title="Create New Project"
      :confirm-loading="creating"
      :closable="!creating"
      @ok="handleCreateProject"
    >
      <div style="margin-bottom: 12px;">
        <label style="display: block; margin-bottom: 6px; font-weight: 500;">Project Name</label>
        <Input
          v-model:value="newProjectName"
          placeholder="e.g. my-app"
          :disabled="creating"
          :maxlength="64"
          @press-enter="handleCreateProject"
        />
      </div>
      <p v-if="createError" style="color: #ff4d4f; margin: 8px 0 0;">{{ createError }}</p>
    </Modal>

    <Spin :spinning="store.projects.length === 0" size="large">
      <Row :gutter="[20, 20]">
        <Col
          v-for="p in store.projects"
          :key="p.name"
          :xs="24"
          :sm="12"
          :md="8"
          :lg="6"
        >
          <Card
            :title="null"
            hoverable
            style="border-radius: 12px; overflow: hidden; transition: all 0.3s;"
            :body-style="{ padding: 0 }"
            @click="router.push({ name: 'project', params: { name: p.name } })"
          >
            <!-- 顶部色带 -->
            <div
              :style="{
                height: '4px',
                background: statusColor(p.status),
                borderRadius: '12px 12px 0 0',
              }"
            />

            <div style="padding: 20px;">
              <!-- 项目名 + 状态 -->
              <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 16px;">
                <div>
                  <h3 style="margin: 0 0 6px; font-size: 17px; font-weight: 600; color: #1f1f1f;">
                    {{ p.name }}
                  </h3>
                  <Tag :color="statusColor(p.status)" style="font-size: 12px;">
                    {{ p.status }}
                  </Tag>
                </div>
                <component
                  :is="statusIcon(p.status)"
                  style="font-size: 22px;"
                  :style="{ color: statusColor(p.status) }"
                />
              </div>

              <!-- Phase -->
              <div style="margin-bottom: 14px;">
                <div style="display: flex; justify-content: space-between; font-size: 12px; color: #888; margin-bottom: 6px;">
                  <span>Phase {{ p.phase }}/{{ p.total_phases }}</span>
                  <span>{{ p.completed_stories }}/{{ p.total_stories }} stories</span>
                </div>
                <Progress
                  :percent="p.total_stories > 0 ? Math.round((p.completed_stories / p.total_stories) * 100) : 0"
                  :stroke-color="statusColor(p.status)"
                  :show-info="false"
                  size="small"
                />
              </div>

              <!-- 底部统计 -->
              <div style="display: flex; justify-content: space-between; padding-top: 12px; border-top: 1px solid #f0f0f0;">
                <div style="text-align: center;">
                  <div style="font-size: 18px; font-weight: 600; color: #52c41a;">{{ p.completed_stories }}</div>
                  <div style="font-size: 11px; color: #888;">Done</div>
                </div>
                <div style="text-align: center;">
                  <div style="font-size: 18px; font-weight: 600; color: #fa8c16;">{{ p.pending_stories }}</div>
                  <div style="font-size: 11px; color: #888;">Pending</div>
                </div>
                <div style="text-align: center;">
                  <div style="font-size: 11px; color: #888; padding-top: 4px;">
                    {{ p.last_updated ? new Date(p.last_updated).toLocaleDateString() : 'N/A' }}
                  </div>
                  <div style="font-size: 11px; color: #bbb;">Last update</div>
                </div>
              </div>
            </div>
          </Card>
        </Col>
      </Row>
    </Spin>
  </div>
</template>
