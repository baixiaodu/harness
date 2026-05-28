<template>
  <div class="agent-registry">
    <div class="header">
      <h1>Agents</h1>
      <a-button type="primary" @click="showRegister = true">Register Agent</a-button>
    </div>

    <a-table :data-source="store.agents" :columns="columns" row-key="id">
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'status'">
          <a-badge
            :status="record.status === 'online' ? 'success' : record.status === 'busy' ? 'processing' : 'default'"
            :text="record.status"
          />
        </template>
        <template v-if="column.key === 'runtime'">
          <a-tag>{{ record.runtime }}</a-tag>
        </template>
        <template v-if="column.key === 'capabilities'">
          <a-tag v-for="cap in record.capabilities" :key="cap" size="small">{{ cap }}</a-tag>
        </template>
        <template v-if="column.key === 'actions'">
          <a @click="viewAgent(record)">Detail</a>
        </template>
      </template>
    </a-table>

    <a-modal v-model:open="showRegister" title="Register Agent" @ok="registerAgent">
      <a-alert v-if="errorMsg" type="error" :message="errorMsg" style="margin-bottom: 16px" />
      <a-form layout="vertical">
        <a-form-item label="Name">
          <a-input v-model:value="newAgent.name" placeholder="claude-code-agent-01" />
        </a-form-item>
        <a-form-item label="Display Name">
          <a-input v-model:value="newAgent.display_name" placeholder="Claude Code Agent #1" />
        </a-form-item>
        <a-form-item label="Runtime">
          <a-select v-model:value="newAgent.runtime">
            <a-select-option value="harness">Harness</a-select-option>
            <a-select-option value="claude-code">Claude Code</a-select-option>
            <a-select-option value="codex">Codex</a-select-option>
            <a-select-option value="cursor">Cursor</a-select-option>
            <a-select-option value="custom">Custom</a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="Capabilities">
          <a-select v-model:value="newAgent.capabilities" mode="tags" placeholder="Add capabilities" />
        </a-form-item>
      </a-form>
      <div v-if="daemonToken" style="margin-top: 16px">
        <a-alert type="success" message="Agent registered! Save this daemon token — it won't be shown again." />
        <a-typography-paragraph :copyable="true" code style="margin-top: 8px">{{ daemonToken }}</a-typography-paragraph>
      </div>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { usePlatformStore } from '../../stores/platform'
import * as api from '../../api/platform-client'

const store = usePlatformStore()
const route = useRoute()
const router = useRouter()

const showRegister = ref(false)
const errorMsg = ref('')
const newAgent = ref({ name: '', display_name: '', runtime: 'harness', capabilities: [] as string[] })
const daemonToken = ref('')

const columns = [
  { title: 'Name', dataIndex: 'display_name', key: 'name' },
  { title: 'Runtime', key: 'runtime' },
  { title: 'Status', key: 'status' },
  { title: 'Capabilities', key: 'capabilities' },
  { title: 'Daemons', dataIndex: 'daemon_count', key: 'daemons' },
  { title: 'Actions', key: 'actions' },
]

const wsId = route.params.workspace as string

onMounted(() => {
  store.fetchAgents()
})

function viewAgent(agent: any) {
  router.push(`/platform/w/${wsId}/agents/${agent.id}`)
}

async function registerAgent() {
  errorMsg.value = ''
  try {
    const result = await api.registerAgent(wsId, newAgent.value)
    daemonToken.value = result.daemon_token
    await store.fetchAgents()
  } catch (e: any) {
    errorMsg.value = e.response?.data?.detail || e.message || 'Failed to register agent'
  }
}
</script>

<style scoped>
.agent-registry {
  color: #fff;
}
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}
.header h1 {
  font-size: 28px;
  font-weight: 600;
  margin: 0;
  color: #fff;
}
</style>
