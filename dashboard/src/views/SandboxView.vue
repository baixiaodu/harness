<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Card, Button, Tag, Spin, Empty, Descriptions, DescriptionsItem } from 'ant-design-vue'
import { ExperimentOutlined } from '@ant-design/icons-vue'
import { useProjectStore } from '@/stores/project'
import { getSandbox } from '@/api/client'

const route = useRoute()
const router = useRouter()
const store = useProjectStore()
const name = computed(() => route.params.name as string)

const sandboxData = ref<Record<string, any> | null>(null)
const loading = ref(false)

async function loadSandbox() {
  loading.value = true
  try {
    sandboxData.value = await getSandbox(name.value)
  } catch {
    sandboxData.value = { enabled: false, message: 'Failed to load sandbox info' }
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  store.loadProject(name.value)
  store.startRealtime(name.value)
  loadSandbox()
})

onUnmounted(() => {
  store.stopRealtime()
})

function statusColor(status: string) {
  if (status.includes('running') || status.includes('Up')) return 'green'
  if (status.includes('not running')) return 'red'
  return 'orange'
}
</script>

<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px;">
      <div>
        <h2 style="margin: 0; font-size: 22px; font-weight: 600; color: #1f1f1f;">
          <ExperimentOutlined style="margin-right: 10px; color: #1890ff;" />
          {{ store.currentState?.project }}
        </h2>
        <div style="margin-top: 4px; color: #888;">Sandbox</div>
      </div>
      <Button @click="router.push({ name: 'project', params: { name } })">Back to Project</Button>
    </div>

    <Spin :spinning="loading">
      <div v-if="sandboxData">
        <Card v-if="sandboxData.enabled" style="border-radius: 12px;">
          <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 20px;">
            <div
              style="width: 48px; height: 48px; border-radius: 12px; display: flex; align-items: center; justify-content: center; background: #e6f7ff;"
            >
              <ExperimentOutlined style="font-size: 24px; color: #1890ff;" />
            </div>
            <div>
              <div style="font-size: 18px; font-weight: 600; color: #1f1f1f;">{{ sandboxData.name }}</div>
              <Tag :color="statusColor(sandboxData.container_status)">
                {{ sandboxData.container_status }}
              </Tag>
            </div>
          </div>

          <Descriptions bordered size="small" :column="1">
            <DescriptionsItem label="Container Name">{{ sandboxData.name }}</DescriptionsItem>
            <DescriptionsItem label="User">{{ sandboxData.user }}</DescriptionsItem>
            <DescriptionsItem label="Workdir">{{ sandboxData.workdir }}</DescriptionsItem>
            <DescriptionsItem label="Status">
              <Tag :color="statusColor(sandboxData.container_status)">
                {{ sandboxData.container_status }}
              </Tag>
            </DescriptionsItem>
          </Descriptions>
        </Card>

        <Card v-else style="border-radius: 12px; text-align: center; padding: 40px;">
          <Empty :description="sandboxData.message || 'Sandbox not enabled'">
            <template #image>
              <ExperimentOutlined style="font-size: 48px; color: #d9d9d9;" />
            </template>
          </Empty>
          <div style="margin-top: 16px; color: #888; font-size: 13px;">
            Set <code>RALPH_SANDBOX_NAME</code> environment variable to enable sandbox mode.
          </div>
        </Card>
      </div>
    </Spin>
  </div>
</template>
