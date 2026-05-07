<script setup lang="ts">
import { onMounted, onUnmounted, computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Card, Row, Col, Button, Spin, Progress, Tag, Radio, message, Popconfirm,
} from 'ant-design-vue'
import {
  CheckCircleOutlined, ClockCircleOutlined, PauseCircleOutlined,
  FileTextOutlined, LineChartOutlined, ThunderboltOutlined,
  SettingOutlined, UserOutlined, TeamOutlined,
  PlayCircleOutlined, StopOutlined,
} from '@ant-design/icons-vue'
import { useProjectStore } from '@/stores/project'
import { getRunMode, setRunMode, startProject, stopProject, pauseProject, resumeProject, getPendingApproval, approveRequest, rejectRequest, type ApprovalRequest } from '@/api/client'
import StatusBadge from '@/components/StatusBadge.vue'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const runMode = ref('single')
const runModeLoading = ref(false)

const controlLoading = ref<'start' | 'stop' | 'pause' | 'resume' | null>(null)
const approvalState = ref<ApprovalRequest>({ pending: false })
let approvalInterval: ReturnType<typeof setInterval> | null = null

const controlState = computed(() => {
  const status = store.currentState?.status
  const paused = store.currentState?.paused
  const approvalPending = approvalState.value?.pending

  if (approvalPending) return 'approval_pending'
  if (paused) return 'paused'
  if (status === 'running' || status === 'recovering') return 'running'
  return 'idle'
})

const progressPercent = computed(() => {
  const total = store.currentState?.stories.length ?? 0
  if (total === 0) return 0
  return Math.round((store.completedCount / total) * 100)
})

const stats = computed(() => {
  const s = store.currentState
  if (!s) return []
  return [
    { title: 'Completed', value: store.completedCount, icon: CheckCircleOutlined, color: '#52c41a', bg: '#f6ffed' },
    { title: 'Pending', value: store.pendingCount, icon: ClockCircleOutlined, color: '#faad14', bg: '#fffbe6' },
    { title: 'Skipped', value: store.skippedCount, icon: PauseCircleOutlined, color: '#ff4d4f', bg: '#fff2f0' },
    { title: 'Total', value: s.stories.length, icon: FileTextOutlined, color: '#1890ff', bg: '#e6f7ff' },
  ]
})

async function loadRunMode() {
  try {
    runMode.value = await getRunMode(name.value)
  } catch {
    runMode.value = store.currentState?.run_mode || 'single'
  }
}

async function handleRunModeChange(mode: string) {
  runModeLoading.value = true
  try {
    await setRunMode(name.value, mode as 'single' | 'multi')
    runMode.value = mode
    message.success(`Run mode set to ${mode === 'single' ? 'Single Agent' : 'Multi-Agent'}`)
  } catch {
    message.error('Failed to set run mode')
  } finally {
    runModeLoading.value = false
  }
}

async function handleStart() {
  controlLoading.value = 'start'
  try {
    const res = await startProject(name.value)
    message.success(`Ralph started (PID: ${res.pid})`)
    store.loadProject(name.value)
  } catch (err: any) {
    const msg = err?.response?.data?.detail || 'Failed to start Ralph'
    message.error(msg)
  } finally {
    controlLoading.value = null
  }
}

async function handleStop() {
  controlLoading.value = 'stop'
  try {
    await stopProject(name.value)
    message.success('Ralph stopped')
    store.loadProject(name.value)
  } catch {
    message.error('Failed to stop Ralph')
  } finally {
    controlLoading.value = null
  }
}

async function handlePause() {
  controlLoading.value = 'pause'
  try {
    await pauseProject(name.value)
    message.success('Ralph paused')
    store.loadProject(name.value)
  } catch {
    message.error('Failed to pause Ralph')
  } finally {
    controlLoading.value = null
  }
}

async function handleResume() {
  controlLoading.value = 'resume'
  try {
    const res = await resumeProject(name.value)
    if (res.status === 'idle') {
      message.warning(res.message || 'Ralph is no longer running')
    } else {
      message.success('Ralph resumed')
    }
    store.loadProject(name.value)
  } catch {
    message.error('Failed to resume Ralph')
  } finally {
    controlLoading.value = null
  }
}

async function pollApproval() {
  if (controlState.value === 'running' || controlState.value === 'approval_pending') {
    try {
      approvalState.value = await getPendingApproval(name.value)
    } catch { /* ignore */ }
  }
}

async function handleApprove() {
  try {
    await approveRequest(name.value, approvalState.value.type || '')
    message.success('Approved')
    approvalState.value = { pending: false }
    store.loadProject(name.value)
  } catch {
    message.error('Failed to approve')
  }
}

async function handleReject() {
  try {
    await rejectRequest(name.value, approvalState.value.type || '')
    message.warning('Rejected')
    approvalState.value = { pending: false }
    store.loadProject(name.value)
  } catch {
    message.error('Failed to reject')
  }
}

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
  loadRunMode()
  approvalInterval = setInterval(pollApproval, 5000)
})

onUnmounted(() => {
  store.stopRealtime()
  if (approvalInterval) clearInterval(approvalInterval)
})
</script>

<template>
  <Spin :spinning="store.loading">
    <div v-if="store.currentState">
      <!-- Header -->
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 28px;">
        <div>
          <h2 style="margin: 0; font-size: 24px; font-weight: 600; color: #1f1f1f;">
            <LineChartOutlined style="margin-right: 10px; color: #1890ff;" />
            {{ store.currentState.project }}
          </h2>
          <div style="margin-top: 10px; display: flex; align-items: center; gap: 12px;">
            <StatusBadge :status="store.currentState.status" />
            <span v-if="store.currentState.phase" style="color: #888; font-size: 13px;">
              Phase {{ store.currentState.phase.current }}/{{ store.currentState.phase.total }} —
              {{ store.currentState.phase.title }}
            </span>
          </div>
        </div>
        <div style="display: flex; gap: 10px; align-items: center;">
          <!-- Control Buttons -->
          <template v-if="controlState === 'idle'">
            <Button
              type="primary"
              :loading="controlLoading === 'start'"
              @click="handleStart"
            >
              <PlayCircleOutlined />
              Start
            </Button>
          </template>

          <template v-if="controlState === 'running'">
            <Button
              :loading="controlLoading === 'pause'"
              @click="handlePause"
            >
              <PauseCircleOutlined />
              Pause
            </Button>
            <Popconfirm
              title="Stop Ralph?"
              description="This will terminate the current session. Are you sure?"
              ok-text="Stop"
              ok-type="danger"
              @confirm="handleStop"
            >
              <Button
                danger
                :loading="controlLoading === 'stop'"
              >
                <StopOutlined />
                Stop
              </Button>
            </Popconfirm>
          </template>

          <template v-if="controlState === 'paused'">
            <Button
              type="primary"
              :loading="controlLoading === 'resume'"
              @click="handleResume"
            >
              <PlayCircleOutlined />
              Resume
            </Button>
            <Popconfirm
              title="Stop Ralph?"
              description="This will terminate the current session. Are you sure?"
              ok-text="Stop"
              ok-type="danger"
              @confirm="handleStop"
            >
              <Button
                danger
                :loading="controlLoading === 'stop'"
              >
                <StopOutlined />
                Stop
              </Button>
            </Popconfirm>
          </template>

          <div style="width: 1px; height: 24px; background: #e8e8e8; margin: 0 4px;" />

          <Button type="primary" @click="router.push({ name: 'stories', params: { name } })">
            <ThunderboltOutlined />
            Stories
          </Button>
          <Button @click="router.push({ name: 'logs', params: { name } })">
            <FileTextOutlined />
            Logs
          </Button>
        </div>
      </div>

      <!-- Approval Banner -->
      <Card v-if="controlState === 'approval_pending'" style="margin-bottom: 20px; border-radius: 12px; border: 2px solid #faad14;">
        <div style="display: flex; align-items: center; gap: 16px;">
          <div style="flex: 1;">
            <div style="font-size: 16px; font-weight: 600; color: #d46b08;">
              Approval Required
            </div>
            <div v-if="approvalState.type === 'story_approval'" style="margin-top: 8px;">
              Story: <Tag color="blue">{{ approvalState.story_id }}</Tag> {{ approvalState.title }}
            </div>
            <div v-else-if="approvalState.type === 'commit_approval'" style="margin-top: 8px;">
              Commit for: <Tag color="blue">{{ approvalState.story_id }}</Tag> {{ approvalState.title }}
              <pre style="margin-top: 8px; font-size: 12px; max-height: 200px; overflow: auto; background: #f5f5f5; padding: 8px; border-radius: 4px;">{{ approvalState.diff_stat }}</pre>
            </div>
          </div>
          <div style="display: flex; gap: 8px;">
            <Button type="primary" @click="handleApprove">Approve</Button>
            <Button danger @click="handleReject">Reject</Button>
          </div>
        </div>
      </Card>

      <!-- Overall Progress -->
      <Card style="margin-bottom: 20px; border-radius: 12px;">
        <div style="display: flex; align-items: center; gap: 24px;">
          <div style="flex: 1;">
            <div style="font-size: 14px; color: #888; margin-bottom: 8px;">
              Overall Progress — {{ progressPercent }}%
            </div>
            <Progress
              :percent="progressPercent"
              :stroke-color="{ '0%': '#1890ff', '100%': '#52c41a' }"
              :stroke-width="16"
              :show-info="false"
            />
            <div style="display: flex; gap: 24px; margin-top: 10px; font-size: 13px; color: #666;">
              <span><CheckCircleOutlined style="color: #52c41a; margin-right: 4px;" />{{ store.completedCount }} done</span>
              <span><ClockCircleOutlined style="color: #faad14; margin-right: 4px;" />{{ store.pendingCount }} pending</span>
              <span><PauseCircleOutlined style="color: #ff4d4f; margin-right: 4px;" />{{ store.skippedCount }} skipped</span>
            </div>
          </div>
        </div>
      </Card>

      <!-- Stats Cards -->
      <Row :gutter="[16, 16]" style="margin-bottom: 20px;">
        <Col v-for="s in stats" :key="s.title" :xs="12" :sm="6">
          <Card
            :body-style="{ padding: '20px' }"
            style="border-radius: 12px; border-left: 4px solid;"
            :style="{ borderLeftColor: s.color }"
          >
            <div style="display: flex; justify-content: space-between; align-items: center;">
              <div>
                <div style="font-size: 12px; color: #888; margin-bottom: 4px;">{{ s.title }}</div>
                <div style="font-size: 28px; font-weight: 700; color: #1f1f1f;">{{ s.value }}</div>
              </div>
              <div
                style="width: 48px; height: 48px; border-radius: 12px; display: flex; align-items: center; justify-content: center;"
                :style="{ background: s.bg }"
              >
                <component :is="s.icon" style="font-size: 24px;" :style="{ color: s.color }" />
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      <!-- Run Configuration -->
      <Row :gutter="[16, 16]" style="margin-bottom: 20px;">
        <Col :xs="24" :lg="12">
          <Card
            title="Run Configuration"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 16px;">
              <div
                style="width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: #f0f5ff;"
              >
                <SettingOutlined style="font-size: 20px; color: #1890ff;" />
              </div>
              <div>
                <div style="font-size: 14px; font-weight: 500; color: #1f1f1f;">Execution Mode</div>
                <div style="font-size: 12px; color: #888;">Choose how stories are executed</div>
              </div>
            </div>

            <Spin :spinning="runModeLoading">
              <Radio.Group
                v-model:value="runMode"
                style="width: 100%;"
                @change="(e: any) => handleRunModeChange(e.target.value)"
              >
                <div style="display: flex; gap: 12px;">
                  <div
                    :style="{
                      flex: 1,
                      border: runMode === 'single' ? '2px solid #1890ff' : '1px solid #d9d9d9',
                      borderRadius: '10px',
                      padding: '16px',
                      cursor: 'pointer',
                      background: runMode === 'single' ? '#f0f5ff' : '#fff',
                      transition: 'all 0.2s',
                    }"
                    @click="handleRunModeChange('single')"
                  >
                    <Radio value="single" style="display: none;" />
                    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
                      <UserOutlined style="font-size: 20px; color: #1890ff;" />
                      <strong style="font-size: 14px; color: #1f1f1f;">Single Agent</strong>
                    </div>
                    <div style="font-size: 12px; color: #888; line-height: 1.5;">
                      One agent executes all stories sequentially. Simple and reliable.
                    </div>
                  </div>

                  <div
                    :style="{
                      flex: 1,
                      border: runMode === 'multi' ? '2px solid #722ed1' : '1px solid #d9d9d9',
                      borderRadius: '10px',
                      padding: '16px',
                      cursor: 'pointer',
                      background: runMode === 'multi' ? '#f9f0ff' : '#fff',
                      transition: 'all 0.2s',
                    }"
                    @click="handleRunModeChange('multi')"
                  >
                    <Radio value="multi" style="display: none;" />
                    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
                      <TeamOutlined style="font-size: 20px; color: #722ed1;" />
                      <strong style="font-size: 14px; color: #1f1f1f;">Multi-Agent</strong>
                    </div>
                    <div style="font-size: 12px; color: #888; line-height: 1.5;">
                      Multiple agents collaborate via sandbox. Requires RALPH_SANDBOX_NAME.
                    </div>
                  </div>
                </div>
              </Radio.Group>
            </Spin>

            <div
              v-if="runMode === 'multi'"
              style="margin-top: 12px; padding: 10px 12px; background: #fff7e6; border-radius: 6px; font-size: 12px; color: #d46b08;"
            >
              Make sure <code style="background: #fff; padding: 1px 4px; border-radius: 3px;">RALPH_SANDBOX_NAME</code> is set in your environment before running <code style="background: #fff; padding: 1px 4px; border-radius: 3px;">harness implement</code>.
            </div>
          </Card>
        </Col>

        <Col :xs="24" :lg="12">
          <Card
            title="Quick Actions"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <div style="display: flex; flex-direction: column; gap: 12px;">
              <div style="display: flex; align-items: center; gap: 12px;">
                <div
                  style="width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: #f6ffed;"
                >
                  <ThunderboltOutlined style="font-size: 20px; color: #52c41a;" />
                </div>
                <div style="flex: 1;">
                  <div style="font-size: 14px; font-weight: 500; color: #1f1f1f;">Stories</div>
                  <div style="font-size: 12px; color: #888;">{{ store.currentState?.stories.length || 0 }} stories total</div>
                </div>
                <Button type="primary" size="small" @click="router.push({ name: 'stories', params: { name } })">
                  View Stories
                </Button>
              </div>
              <div style="display: flex; align-items: center; gap: 12px;">
                <div
                  style="width: 40px; height: 40px; border-radius: 10px; display: flex; align-items: center; justify-content: center; background: #e6f7ff;"
                >
                  <FileTextOutlined style="font-size: 20px; color: #1890ff;" />
                </div>
                <div style="flex: 1;">
                  <div style="font-size: 14px; font-weight: 500; color: #1f1f1f;">Logs</div>
                  <div style="font-size: 12px; color: #888;">View execution logs</div>
                </div>
                <Button size="small" @click="router.push({ name: 'logs', params: { name } })">
                  View Logs
                </Button>
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      <!-- Current Story + Overseer -->
      <Row :gutter="[16, 16]">
        <Col :xs="24" :lg="14">
          <Card
            title="Current Story"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <div v-if="store.currentState.current_story?.id">
              <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 10px;">
                <Tag color="blue">{{ store.currentState.current_story.id }}</Tag>
                <strong style="font-size: 15px;">
                  {{ store.currentState.current_story.title || 'Untitled' }}
                </strong>
              </div>
              <div style="color: #888; font-size: 13px; display: flex; gap: 16px;">
                <span><ClockCircleOutlined style="margin-right: 4px;" />Attempt #{{ store.currentState.current_story.attemptNumber || 1 }}</span>
                <span><ThunderboltOutlined style="margin-right: 4px;" />Timeout: {{ store.currentState.current_story.timeoutSeconds || 900 }}s</span>
              </div>
            </div>
            <div v-else style="color: #888; text-align: center; padding: 20px;">
              <PauseCircleOutlined style="font-size: 32px; color: #d9d9d9; margin-bottom: 8px; display: block;" />
              No active story
            </div>
          </Card>
        </Col>

        <Col :xs="24" :lg="10">
          <Card
            title="Overseer Status"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <div v-if="store.currentState.overseer">
              <Row :gutter="[16, 16]">
                <Col :span="8" style="text-align: center;">
                  <div style="font-size: 12px; color: #888; margin-bottom: 4px;">Health</div>
                  <Tag
                    :color="store.currentState.overseer.health === 'good' ? 'green' : store.currentState.overseer.health === 'degraded' ? 'orange' : 'red'"
                    style="font-size: 13px; font-weight: 500;"
                  >
                    {{ store.currentState.overseer.health || 'unknown' }}
                  </Tag>
                </Col>
                <Col :span="8" style="text-align: center;">
                  <div style="font-size: 12px; color: #888; margin-bottom: 4px;">Spin Count</div>
                  <div style="font-size: 20px; font-weight: 700; color: #1f1f1f;">
                    {{ store.currentState.overseer.spinCount ?? 0 }}
                  </div>
                </Col>
                <Col :span="8" style="text-align: center;">
                  <div style="font-size: 12px; color: #888; margin-bottom: 4px;">Free Memory</div>
                  <div style="font-size: 20px; font-weight: 700; color: #1f1f1f;">
                    {{ store.currentState.overseer.memoryFreeMB ?? '?' }} <span style="font-size: 12px; color: #888;">MB</span>
                  </div>
                </Col>
              </Row>
            </div>
            <div v-else style="color: #888; text-align: center; padding: 20px;">
              No overseer data
            </div>
          </Card>
        </Col>
      </Row>
    </div>
  </Spin>
</template>
