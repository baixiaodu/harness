<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Button, List, Tag, Spin, Empty } from 'ant-design-vue'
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

const logs = computed(() => (store.currentState?.logs ?? []) as any[])

async function loadLog(logName: string) {
  selectedLog.value = logName
  loadingLog.value = true
  try {
    logContent.value = await getLog(name.value, logName)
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
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0;">{{ store.currentState?.project }}</h2>
        <div style="margin-top: 4px; color: #888;">Logs</div>
      </div>
      <Button @click="router.push({ name: 'project', params: { name } })">Back to Project</Button>
    </div>

    <div style="display: flex; gap: 16px;">
      <Card title="Log Files" style="width: 320px; flex-shrink: 0;">
        <List
          v-if="logs.length"
          size="small"
          :data-source="logs"
          :pagination="false"
        >
          <template #renderItem="{ item }">
            <List.Item
              :class="{ 'log-active': item.name === selectedLog }"
              style="cursor: pointer; padding: 8px 12px;"
              @click="loadLog(item.name)"
            >
              <div style="display: flex; align-items: center; gap: 8px;">
                <FileTextOutlined />
                <span style="font-size: 13px;">{{ item.name }}</span>
              </div>
              <Tag size="small">{{ (item.size / 1024).toFixed(1) }} KB</Tag>
            </List.Item>
          </template>
        </List>
        <Empty v-else description="No log files" />
      </Card>

      <Card title="Content" style="flex: 1; min-width: 0;">
        <Spin :spinning="loadingLog">
          <pre
            v-if="logContent"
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
</style>
