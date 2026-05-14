<script setup lang="ts">
import { onMounted, onUnmounted, computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Card, Row, Col, Button, Spin, Progress, Tag, Radio, message, Popconfirm, Collapse, CollapsePanel,
} from 'ant-design-vue'
import {
  CheckCircleOutlined, ClockCircleOutlined, PauseCircleOutlined,
  FileTextOutlined, LineChartOutlined, ThunderboltOutlined,
  SettingOutlined, UserOutlined, TeamOutlined,
  PlayCircleOutlined, StopOutlined, CloseCircleOutlined,
  DownOutlined, RightOutlined, BranchesOutlined, ScheduleOutlined,
  RedoOutlined, RollbackOutlined, ExclamationCircleOutlined,
} from '@ant-design/icons-vue'
import { useProjectStore } from '@/stores/project'
import { getRunMode, setRunMode, startProject, stopProject, pauseProject, resumeProject, getPendingApproval, approveRequest, rejectRequest, getRecovery, getPhases, getContextHistory, lifecycleRetryStory, lifecycleRollbackStory, resetProject, type ApprovalRequest, type RecoveryStatus, type PhaseInfo, type ContextHistoryEntry } from '@/api/client'
import StatusBadge from '@/components/StatusBadge.vue'
import ProjectCharts from '@/components/ProjectCharts.vue'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const runMode = ref('single')
const runModeLoading = ref(false)

const controlLoading = ref<'start' | 'stop' | 'pause' | 'resume' | 'reset' | null>(null)
const approvalState = ref<ApprovalRequest>({ pending: false })
const showProgress = ref<string[]>([])
const recoveryState = ref<RecoveryStatus>({ blocked: false, reason: '', retry_after: 0 })
const phases = ref<PhaseInfo[]>([])
const phasesLoading = ref(false)
const expandedPhases = ref<Set<number>>(new Set())
const contextHistory = ref<ContextHistoryEntry[]>([])
const contextHistoryLoading = ref(false)
let approvalInterval: ReturnType<typeof setInterval> | null = null
let recoveryInterval: ReturnType<typeof setInterval> | null = null

const progressSections = computed(() => {
  const text = store.currentState?.progress || ''
  if (!text) return null
  const lines = text.split('\n')
  const patterns: string[] = []
  const recentLogs: string[] = []
  let inPatterns = false
  for (const line of lines) {
    if (line.startsWith('## Codebase Patterns')) {
      inPatterns = true
      continue
    }
    if (inPatterns) {
      if (line.startsWith('## ') || line.startsWith('Iteration ') || line.trim() === '') {
        inPatterns = false
      } else {
        patterns.push(line)
      }
    }
    if (line.startsWith('Iteration ')) {
      recentLogs.push(line)
    }
  }
  return {
    patterns: patterns.slice(0, 20),
    recentLogs: recentLogs.slice(-5),
    raw: text,
  }
})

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

const enrichedPhases = computed(() => {
  const stories = store.currentState?.stories ?? []
  return phases.value.map(p => {
    const phaseStories = stories.filter(s => s.phase === p.number)
    const completed = phaseStories.filter(s => s.passes && !s.skipped).length
    const total = phaseStories.length || p.story_count
    const percent = total > 0 ? Math.round((completed / total) * 100) : 0
    return {
      ...p,
      completed,
      total,
      percent,
      stories: phaseStories,
    }
  })
})

function togglePhaseExpand(phaseNum: number) {
  const next = new Set(expandedPhases.value)
  if (next.has(phaseNum)) {
    next.delete(phaseNum)
  } else {
    next.add(phaseNum)
  }
  expandedPhases.value = next
}

function statusColor(status: string) {
  switch (status) {
    case 'done': return '#52c41a'
    case 'in_progress': return '#1890ff'
    case 'failed': return '#ff4d4f'
    default: return '#d9d9d9'
  }
}

function statusLabel(status: string) {
  switch (status) {
    case 'done': return 'Done'
    case 'in_progress': return 'In Progress'
    case 'failed': return 'Failed'
    default: return 'Pending'
  }
}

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
    await store.loadProject(name.value)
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

async function handleRetryStory(storyId: string) {
  try {
    await lifecycleRetryStory(name.value, storyId)
    message.success(`Story ${storyId} will retry from initial state`)
    store.loadProject(name.value)
  } catch (err: any) {
    message.error(err?.response?.data?.detail || `Failed to retry ${storyId}`)
  }
}

async function handleRollbackStory(storyId: string) {
  try {
    await lifecycleRollbackStory(name.value, storyId)
    message.success(`Story ${storyId} rolled back and skipped`)
    store.loadProject(name.value)
  } catch (err: any) {
    message.error(err?.response?.data?.detail || `Failed to rollback ${storyId}`)
  }
}

async function handleReset(keepPrd: boolean = false) {
  try {
    await resetProject(name.value, keepPrd)
    message.success(`Project reset (keep_prd=${keepPrd})`)
    store.loadProject(name.value)
  } catch (err: any) {
    message.error(err?.response?.data?.detail || 'Failed to reset project')
  }
}

async function handleForceStop() {
  controlLoading.value = 'stop'
  try {
    await stopProject(name.value, true)
    message.warning('Ralph force stopped (SIGTERM)')
    store.loadProject(name.value)
  } catch {
    message.error('Failed to stop Ralph')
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

async function pollRecovery() {
  try {
    recoveryState.value = await getRecovery(name.value)
  } catch { /* ignore */ }
}

async function loadPhases() {
  phasesLoading.value = true
  try {
    const res = await getPhases(name.value)
    phases.value = res.phases
  } catch {
    phases.value = []
  } finally {
    phasesLoading.value = false
  }
}

async function loadContextHistory() {
  contextHistoryLoading.value = true
  try {
    contextHistory.value = await getContextHistory(name.value, 20)
  } catch {
    contextHistory.value = []
  } finally {
    contextHistoryLoading.value = false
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
  loadPhases()
  loadContextHistory()
  approvalInterval = setInterval(pollApproval, 5000)
  recoveryInterval = setInterval(pollRecovery, 10000)
  pollRecovery()
})

onUnmounted(() => {
  store.stopRealtime()
  if (approvalInterval) clearInterval(approvalInterval)
  if (recoveryInterval) clearInterval(recoveryInterval)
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
            <Popconfirm
              title="Reset project state?"
              ok-text="Reset"
              ok-type="danger"
              @confirm="handleReset(false)"
            >
              <Button danger>
                <ExclamationCircleOutlined />
                Reset
              </Button>
            </Popconfirm>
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
              title="Graceful Stop"
              description="Stop at the next iteration boundary. Resumable later."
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
            <Popconfirm
              title="Force Stop"
              description="Send SIGTERM immediately. This will kill the running process."
              ok-text="Force Stop"
              ok-type="danger"
              @confirm="handleForceStop"
            >
              <Button
                danger
                type="dashed"
                :loading="controlLoading === 'stop'"
              >
                <ThunderboltOutlined />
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
              title="Graceful Stop"
              description="Stop the session. Resumable later."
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

      <!-- Recovery Banner -->
      <Card v-if="recoveryState.blocked" style="margin-bottom: 20px; border-radius: 12px; border: 2px solid #ff4d4f;">
        <div style="display: flex; align-items: center; gap: 16px;">
          <div style="flex: 1;">
            <div style="font-size: 16px; font-weight: 600; color: #cf1322;">
              Recovery Blocked
            </div>
            <div style="margin-top: 8px; color: #595959; font-size: 13px;">
              {{ recoveryState.reason }}
            </div>
            <div v-if="recoveryState.retry_after > 0" style="margin-top: 4px; color: #888; font-size: 12px;">
              Retry after: {{ Math.ceil(recoveryState.retry_after / 60) }}m {{ recoveryState.retry_after % 60 }}s
            </div>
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

      <!-- Phase Roadmap -->
      <Row :gutter="[16, 16]" style="margin-top: 20px;" v-if="phases.length">
        <Col :span="24">
          <Card
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <template #title>
              <div style="display: flex; align-items: center; gap: 10px;">
                <ScheduleOutlined style="color: #1890ff; font-size: 18px;" />
                <span>Phase Roadmap</span>
                <Tag color="blue" style="margin-left: 4px;">{{ phases.length }} phases</Tag>
              </div>
            </template>
            <Spin :spinning="phasesLoading">
              <div class="phase-timeline">
                <div
                  v-for="(p, idx) in enrichedPhases"
                  :key="p.number"
                  class="phase-timeline-item"
                  :class="{ 'phase-last': idx === enrichedPhases.length - 1 }"
                >
                  <!-- Timeline node -->
                  <div class="phase-timeline-node">
                    <div
                      class="phase-timeline-dot"
                      :style="{
                        borderColor: statusColor(p.status),
                        background: p.status === 'in_progress' ? statusColor(p.status) : '#fff',
                      }"
                    >
                      <CheckCircleOutlined
                        v-if="p.status === 'done'"
                        :style="{ color: statusColor(p.status), fontSize: '14px' }"
                      />
                      <CloseCircleOutlined
                        v-else-if="p.status === 'failed'"
                        :style="{ color: statusColor(p.status), fontSize: '14px' }"
                      />
                      <ClockCircleOutlined
                        v-else-if="p.status === 'pending'"
                        :style="{ color: statusColor(p.status), fontSize: '14px' }"
                      />
                      <div
                        v-else
                        class="phase-pulse"
                        :style="{ background: statusColor(p.status) }"
                      />
                    </div>
                    <div
                      v-if="idx < enrichedPhases.length - 1"
                      class="phase-timeline-line"
                      :style="{
                        background: p.status === 'done'
                          ? statusColor('done')
                          : `${statusColor('done')}40`,
                      }"
                    />
                  </div>

                  <!-- Phase card -->
                  <div
                    class="phase-card"
                    :class="{ 'phase-card-active': p.status === 'in_progress' }"
                    :style="{
                      borderLeftColor: statusColor(p.status),
                    }"
                  >
                    <!-- Header row -->
                    <div
                      class="phase-card-header"
                      @click="togglePhaseExpand(p.number)"
                    >
                      <div style="display: flex; align-items: center; gap: 10px; flex: 1; min-width: 0;">
                        <span
                          class="phase-number-badge"
                          :style="{ background: statusColor(p.status), color: '#fff' }"
                        >
                          {{ p.number }}
                        </span>
                        <div style="flex: 1; min-width: 0;">
                          <div style="display: flex; align-items: center; gap: 8px;">
                            <strong
                              style="font-size: 14px; color: #1f1f1f; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;"
                            >
                              {{ p.title }}
                            </strong>
                            <Tag
                              :color="p.status === 'done' ? 'green' : p.status === 'in_progress' ? 'blue' : p.status === 'failed' ? 'red' : 'default'"
                              style="flex-shrink: 0; font-size: 11px;"
                            >
                              {{ statusLabel(p.status) }}
                            </Tag>
                          </div>
                          <div style="display: flex; align-items: center; gap: 12px; margin-top: 4px; font-size: 12px; color: #888;">
                            <span style="display: flex; align-items: center; gap: 4px;">
                              <BranchesOutlined />
                              <code style="font-size: 11px; background: #f5f5f5; padding: 1px 5px; border-radius: 3px;">{{ p.branch }}</code>
                            </span>
                            <span>{{ p.completed }}/{{ p.total }} stories</span>
                          </div>
                        </div>
                      </div>
                      <component
                        :is="expandedPhases.has(p.number) ? DownOutlined : RightOutlined"
                        style="color: #bfbfbf; font-size: 12px; flex-shrink: 0;"
                      />
                    </div>

                    <!-- Progress bar -->
                    <div style="padding: 0 16px 8px;">
                      <div style="display: flex; align-items: center; gap: 8px;">
                        <Progress
                          :percent="p.percent"
                          :stroke-color="statusColor(p.status)"
                          :trail-color="p.status === 'done' ? '#f6ffed' : '#f5f5f5'"
                          :stroke-width="6"
                          :show-info="false"
                          style="flex: 1;"
                        />
                        <span
                          style="font-size: 12px; font-weight: 500; color: #595959; flex-shrink: 0; min-width: 36px; text-align: right;"
                        >
                          {{ p.percent }}%
                        </span>
                      </div>
                    </div>

                    <!-- Description -->
                    <div v-if="p.description" style="padding: 0 16px 8px; font-size: 12px; color: #888; line-height: 1.5;">
                      {{ p.description }}
                    </div>

                    <!-- Expandable story list -->
                    <div v-if="expandedPhases.has(p.number)" class="phase-stories">
                      <div
                        v-if="p.stories.length === 0"
                        style="padding: 16px; text-align: center; color: #bfbfbf; font-size: 12px;"
                      >
                        No stories loaded yet
                      </div>
                      <div
                        v-for="story in p.stories"
                        :key="story.id"
                        class="phase-story-item"
                        @click="router.push({ name: 'story', params: { name, id: story.id } })"
                      >
                        <div style="display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0;">
                          <CheckCircleOutlined
                            v-if="story.passes && !story.skipped"
                            style="color: #52c41a; font-size: 14px; flex-shrink: 0;"
                          />
                          <CloseCircleOutlined
                            v-else-if="story.skipped"
                            style="color: #ff4d4f; font-size: 14px; flex-shrink: 0;"
                          />
                          <ClockCircleOutlined
                            v-else
                            style="color: #faad14; font-size: 14px; flex-shrink: 0;"
                          />
                          <span style="font-family: monospace; font-size: 11px; color: #8c8c8c; flex-shrink: 0;">{{ story.id }}</span>
                          <span
                            style="font-size: 13px; color: #262626; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;"
                          >
                            {{ story.title }}
                          </span>
                        </div>
                        <div style="display: flex; align-items: center; gap: 4px; flex-shrink: 0;" @click.stop>
                          <Popconfirm
                            title="Retry this story?"
                            description="Rollback to pre-story state and re-execute."
                            ok-text="Retry"
                            @confirm="handleRetryStory(story.id)"
                          >
                            <Button
                              size="small"
                              type="text"
                              :title="'Retry ' + story.id"
                              style="color: #1890ff; padding: 0 4px;"
                            >
                              <RedoOutlined style="font-size: 14px;" />
                            </Button>
                          </Popconfirm>
                          <Popconfirm
                            title="Rollback this story?"
                            description="Restore pre-story state and skip this story."
                            ok-text="Rollback"
                            ok-type="danger"
                            @confirm="handleRollbackStory(story.id)"
                          >
                            <Button
                              size="small"
                              type="text"
                              :title="'Rollback ' + story.id"
                              style="color: #ff4d4f; padding: 0 4px;"
                            >
                              <RollbackOutlined style="font-size: 14px;" />
                            </Button>
                          </Popconfirm>
                          <span style="font-size: 11px; color: #bfbfbf;">
                            {{ story.attempts }} attempt{{ story.attempts !== 1 ? 's' : '' }}
                          </span>
                        </div>
                      </div>
                    </div>

                    <!-- Footer actions -->
                    <div
                      v-if="p.stories.length > 0"
                      style="padding: 6px 16px 12px; display: flex; gap: 8px;"
                    >
                      <Button
                        size="small"
                        type="link"
                        @click="router.push({ name: 'stories', params: { name }, query: { phase: String(p.number) } })"
                      >
                        View in Story Board
                      </Button>
                    </div>
                  </div>
                </div>
              </div>
            </Spin>
          </Card>
        </Col>
      </Row>

      <!-- Charts -->
      <Row :gutter="[16, 16]" style="margin-top: 20px;" v-if="store.currentState?.stories.length">
        <Col :span="24">
          <Card
            title="Analytics"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <ProjectCharts :stories="store.currentState.stories" />
          </Card>
        </Col>
      </Row>

      <!-- Context History -->
      <Row :gutter="[16, 16]" style="margin-top: 20px;" v-if="contextHistory.length">
        <Col :span="24">
          <Card
            title="Context History"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <Spin :spinning="contextHistoryLoading">
              <div style="display: flex; flex-direction: column; gap: 12px;">
                <div
                  v-for="entry in contextHistory"
                  :key="entry.iteration"
                  style="padding: 12px; background: #f6f8fa; border-radius: 8px; border-left: 3px solid;"
                  :style="{ borderLeftColor: entry.exit_code === 0 ? '#52c41a' : '#ff4d4f' }"
                >
                  <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 6px; flex-wrap: wrap;">
                    <Tag :color="entry.exit_code === 0 ? 'green' : 'red'">
                      Iteration {{ entry.iteration }}
                    </Tag>
                    <Tag color="blue">{{ entry.story_id }}</Tag>
                    <span style="font-size: 12px; color: #888;">{{ entry.story_title }}</span>
                    <span style="font-size: 12px; color: #888; margin-left: auto;">
                      {{ entry.duration_seconds }}s · {{ new Date(entry.timestamp).toLocaleString() }}
                    </span>
                  </div>
                  <div v-if="entry.git_diff?.files" style="font-size: 12px; color: #666; margin-bottom: 4px;">
                    Files: {{ entry.git_diff.files }}
                    <span style="color: #52c41a;">+{{ entry.git_diff.insertions || 0 }}</span>
                    <span style="color: #ff4d4f;">-{{ entry.git_diff.deletions || 0 }}</span>
                    <span v-if="entry.git_diff.changed_files?.length" style="color: #888;">
                      · {{ entry.git_diff.changed_files.slice(0, 5).join(', ') }}
                    </span>
                  </div>
                  <div v-if="entry.approach" style="font-size: 12px; color: #595959; margin-bottom: 4px;">
                    <strong>Approach:</strong> {{ entry.approach }}
                  </div>
                  <div v-if="entry.blockers?.length" style="font-size: 12px; color: #cf1322;">
                    <strong>Blockers:</strong> {{ entry.blockers.join('; ') }}
                  </div>
                  <div v-if="entry.key_decisions?.length" style="font-size: 12px; color: #0958d9; margin-top: 4px;">
                    <div v-for="d in entry.key_decisions.slice(0, 3)" :key="d" style="margin-top: 2px;">
                      {{ d }}
                    </div>
                  </div>
                </div>
              </div>
            </Spin>
          </Card>
        </Col>
      </Row>

      <!-- Progress -->
      <Row :gutter="[16, 16]" style="margin-top: 20px;">
        <Col :span="24">
          <Card
            title="Progress"
            style="border-radius: 12px;"
            :head-style="{ fontWeight: 600, fontSize: '15px' }"
          >
            <div v-if="progressSections">
              <Collapse v-model:activeKey="showProgress">
                <CollapsePanel key="patterns" header="Codebase Patterns">
                  <pre style="margin: 0; padding: 12px; background: #f6f8fa; border-radius: 6px; font-size: 12px; line-height: 1.6; overflow: auto; max-height: 300px;">
{{ progressSections.patterns.join('\n') || 'No patterns recorded' }}
                  </pre>
                </CollapsePanel>
                <CollapsePanel key="logs" header="Recent Iterations">
                  <pre style="margin: 0; padding: 12px; background: #f6f8fa; border-radius: 6px; font-size: 12px; line-height: 1.6; overflow: auto; max-height: 200px;">
{{ progressSections.recentLogs.join('\n') || 'No iteration logs' }}
                  </pre>
                </CollapsePanel>
              </Collapse>
            </div>
            <div v-else style="color: #888; text-align: center; padding: 20px;">
              No progress data
            </div>
          </Card>
        </Col>
      </Row>
    </div>
  </Spin>
</template>

<style scoped>
.phase-timeline {
  position: relative;
  padding: 4px 0;
}

.phase-timeline-item {
  display: flex;
  gap: 16px;
}

.phase-timeline-item + .phase-timeline-item {
  margin-top: 0;
}

/* Timeline node (dot + line) */
.phase-timeline-node {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 32px;
  flex-shrink: 0;
  padding-top: 16px;
}

.phase-timeline-dot {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 2.5px solid;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #fff;
  flex-shrink: 0;
  z-index: 1;
}

.phase-timeline-line {
  width: 2.5px;
  flex: 1;
  min-height: 24px;
  margin: 4px 0;
  border-radius: 2px;
}

.phase-last .phase-timeline-line {
  display: none;
}

/* Pulse animation for active phase */
.phase-pulse {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  animation: phase-pulse-anim 1.5s ease-in-out infinite;
}

@keyframes phase-pulse-anim {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.5; transform: scale(0.75); }
}

/* Phase card */
.phase-card {
  flex: 1;
  min-width: 0;
  background: #fff;
  border: 1px solid #f0f0f0;
  border-left: 3px solid;
  border-radius: 10px;
  margin-bottom: 16px;
  transition: box-shadow 0.2s, border-color 0.2s;
  overflow: hidden;
}

.phase-card:hover {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.06);
}

.phase-card-active {
  border-color: #e6f7ff;
  box-shadow: 0 0 0 2px rgba(24, 144, 255, 0.08);
}

.phase-card-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px 8px;
  cursor: pointer;
  user-select: none;
}

.phase-number-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 700;
  flex-shrink: 0;
}

/* Expandable story list */
.phase-stories {
  border-top: 1px solid #f5f5f5;
  background: #fafafa;
}

.phase-story-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 16px;
  cursor: pointer;
  transition: background 0.15s;
  border-bottom: 1px solid #f5f5f5;
}

.phase-story-item:last-child {
  border-bottom: none;
}

.phase-story-item:hover {
  background: #f0f5ff;
}
</style>
