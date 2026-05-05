<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Button, List, Tag, Spin, Empty, Timeline, Collapse, CollapsePanel } from 'ant-design-vue'
import { FileTextOutlined } from '@ant-design/icons-vue'
import { getLog } from '@/api/client'
import { useProjectStore } from '@/stores/project'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const selectedLog = ref('')
const logContent = ref('')
const loadingLog = ref(false)
const parsedEntries = ref<any[]>([])
const filterLevel = ref<string | null>(null)
const filterScope = ref<string | null>(null)

const logs = computed(() => (store.currentState?.logs ?? []) as any[])

const isJsonl = computed(() => selectedLog.value.endsWith('.jsonl'))

const levelColors: Record<string, string> = {
  INFO: 'blue',
  WARN: 'orange',
  ERROR: 'red',
  DEBUG: 'default',
}

const scopeColors: Record<string, string> = {
  ralph: 'blue',
  overseer: 'purple',
  system: 'default',
}

function parseJsonl(content: string) {
  const entries = []
  for (const line of content.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed) continue
    try {
      entries.push(JSON.parse(trimmed))
    } catch {
      // skip invalid lines
    }
  }
  return entries
}

const filteredEntries = computed(() => {
  let list = parsedEntries.value
  if (filterLevel.value) {
    list = list.filter((e) => e.level === filterLevel.value)
  }
  if (filterScope.value) {
    list = list.filter((e) => e.scope === filterScope.value)
  }
  return list
})

const allLevels = computed(() => {
  const set = new Set<string>()
  for (const e of parsedEntries.value) {
    if (e.level) set.add(e.level)
  }
  return Array.from(set)
})

const allScopes = computed(() => {
  const set = new Set<string>()
  for (const e of parsedEntries.value) {
    if (e.scope) set.add(e.scope)
  }
  return Array.from(set)
})

async function loadLog(logName: string) {
  selectedLog.value = logName
  loadingLog.value = true
  parsedEntries.value = []
  try {
    const content = await getLog(name.value, logName)
    logContent.value = content
    if (logName.endsWith('.jsonl')) {
      parsedEntries.value = parseJsonl(content)
    }
  } catch {
    logContent.value = 'Error loading log file.'
  } finally {
    loadingLog.value = false
  }
}

watch(
  () => store.currentState?.logs,
  (newLogs) => {
    if (newLogs?.length && !selectedLog.value) {
      loadLog((newLogs[0] as any).name)
    }
  },
  { immediate: true }
)

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
})

onUnmounted(() => {
  store.stopRealtime()
})

function formatTime(ts: any) {
  try {
    return new Date(ts).toLocaleTimeString()
  } catch {
    return ts
  }
}

function formatData(data: any) {
  if (!data || typeof data !== 'object') return String(data)
  return JSON.stringify(data, null, 2)
}
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0; font-size: 22px; font-weight: 600; color: #1f1f1f;">
          <FileTextOutlined style="margin-right: 10px; color: #1890ff;" />
          {{ store.currentState?.project }}
        </h2>
        <div style="margin-top: 4px; color: #888;">Logs</div>
      </div>
      <Button @click="router.push({ name: 'project', params: { name } })">Back to Project</Button>
    </div>

    <div style="display: flex; gap: 16px; height: calc(100vh - 140px);">
      <!-- 左侧文件列表 -->
      <Card
        title="Log Files"
        style="width: 280px; flex-shrink: 0; border-radius: 12px; height: 100%;"
        :body-style="{ overflowY: 'auto', height: 'calc(100% - 46px)' }"
      >
        <List
          v-if="logs.length"
          size="small"
          :data-source="logs"
          :pagination="false"
        >
          <template #renderItem="{ item }">
            <List.Item
              :class="{ 'log-active': item.name === selectedLog }"
              style="cursor: pointer; padding: 10px 12px; border-radius: 8px;"
              @click="loadLog(item.name)"
            >
              <div style="display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0;">
                <FileTextOutlined style="color: #1890ff;" />
                <span style="font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">
                  {{ item.name }}
                </span>
              </div>
              <Tag size="small" style="flex-shrink: 0;">{{ (item.size / 1024).toFixed(1) }} KB</Tag>
            </List.Item>
          </template>
        </List>
        <Empty v-else description="No log files" />
      </Card>

      <!-- 右侧内容 -->
      <Card
        :title="selectedLog || 'Content'"
        style="flex: 1; min-width: 0; border-radius: 12px; height: 100%; display: flex; flex-direction: column;"
        :body-style="{ flex: '1 1 0%', overflow: 'auto', padding: '16px' }"
      >
        <Spin :spinning="loadingLog" style="height: 100%;">
          <!-- JSONL 结构化展示 -->
          <div v-if="isJsonl && filteredEntries.length">
            <!-- 过滤器 -->
            <div style="display: flex; gap: 8px; margin-bottom: 16px; flex-wrap: wrap;">
              <Tag
                :color="filterLevel === null ? 'blue' : undefined"
                style="cursor: pointer;"
                @click="filterLevel = null"
              >All Levels</Tag>
              <Tag
                v-for="lv in allLevels"
                :key="lv"
                :color="filterLevel === lv ? levelColors[lv] || 'default' : undefined"
                style="cursor: pointer;"
                @click="filterLevel = filterLevel === lv ? null : lv"
              >{{ lv }}</Tag>

              <div style="width: 1px; background: #e8e8e8; margin: 0 4px;" />

              <Tag
                :color="filterScope === null ? 'blue' : undefined"
                style="cursor: pointer;"
                @click="filterScope = null"
              >All Scopes</Tag>
              <Tag
                v-for="sc in allScopes"
                :key="sc"
                :color="filterScope === sc ? scopeColors[sc] || 'default' : undefined"
                style="cursor: pointer;"
                @click="filterScope = filterScope === sc ? null : sc"
              >{{ sc }}</Tag>
            </div>

            <!-- 结构化时间线 -->
            <Timeline>
              <Timeline.Item
                v-for="(entry, idx) in filteredEntries"
                :key="idx"
                :color="levelColors[entry.level] || 'gray'"
              >
                <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px; flex-wrap: wrap;">
                  <span style="font-size: 12px; color: #888; font-family: monospace;">
                    {{ formatTime(entry.ts) }}
                  </span>
                  <Tag :color="levelColors[entry.level] || 'default'" size="small">
                    {{ entry.level }}
                  </Tag>
                  <Tag :color="scopeColors[entry.scope] || 'default'" size="small">
                    {{ entry.scope }}
                  </Tag>
                  <span style="font-weight: 500; font-size: 13px; color: #1f1f1f;">
                    {{ entry.event }}
                  </span>
                </div>

                <Collapse
                  v-if="entry.data && typeof entry.data === 'object' && Object.keys(entry.data).length > 0"
                  ghost
                  style="margin-left: -16px;"
                >
                  <CollapsePanel
                    :header="`Data (${Object.keys(entry.data).length} fields)`"
                    key="1"
                    style="font-size: 12px;"
                  >
                    <pre style="margin: 0; padding: 10px; background: #f6f8fa; border-radius: 6px; font-size: 11px; line-height: 1.5; overflow: auto; max-height: 200px;">
{{ formatData(entry.data) }}
                    </pre>
                  </CollapsePanel>
                </Collapse>

                <div v-else-if="entry.data" style="font-size: 12px; color: #666; padding: 4px 0;">
                  {{ entry.data }}
                </div>
              </Timeline.Item>
            </Timeline>

            <div style="text-align: center; color: #888; font-size: 12px; margin-top: 16px;">
              {{ filteredEntries.length }} entries
              <span v-if="parsedEntries.length !== filteredEntries.length">
                (filtered from {{ parsedEntries.length }})
              </span>
            </div>
          </div>

          <!-- 纯文本展示 -->
          <pre
            v-else-if="logContent"
            style="margin: 0; padding: 12px; background: #f6f8fa; border-radius: 6px; overflow: auto; max-height: 70vh; font-size: 12px; line-height: 1.5; white-space: pre-wrap; word-break: break-word;"
          >{{ logContent }}</pre>

          <Empty v-else description="Select a log file" />
        </Spin>
      </Card>
    </div>
  </div>
</template>

<style scoped>
.log-active {
  background: #e6f7ff;
}
:deep(.ant-spin-nested-loading) {
  height: 100%;
}
:deep(.ant-spin-container) {
  height: 100%;
  overflow: auto;
}
</style>
