<template>
  <div class="knowledge-base">
    <h1 class="page-title">Knowledge Base</h1>

    <a-input-search
      v-model:value="searchQuery"
      placeholder="Search knowledge..."
      enter-button
      @search="doSearch"
      style="max-width: 500px; margin-bottom: 24px"
    />

    <a-space style="margin-bottom: 16px">
      <a-tag
        v-for="source in sourceTypes"
        :key="source.value"
        :color="activeFilter === source.value ? 'blue' : 'default'"
        style="cursor: pointer"
        @click="filterBySource(source.value)"
      >
        {{ source.label }}
      </a-tag>
    </a-space>

    <a-list :data-source="store.knowledgeResults.entries" bordered>
      <template #renderItem="{ item }">
        <a-list-item>
          <a-list-item-meta :title="item.title" :description="item.content.slice(0, 200) + '...'">
            <template #avatar>
              <a-tag :color="sourceColor(item.source_type)">{{ item.source_type }}</a-tag>
            </template>
          </a-list-item-meta>
          <template #actions>
            <span>{{ item.source_name || 'Unknown' }}</span>
            <span>{{ formatTime(item.created_at) }}</span>
          </template>
        </a-list-item>
      </template>
    </a-list>

    <div style="margin-top: 16px; color: #999">
      Total: {{ store.knowledgeResults.total }} entries
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { usePlatformStore } from '../../stores/platform'

const store = usePlatformStore()

const searchQuery = ref('')
const activeFilter = ref('')

const sourceTypes = [
  { value: '', label: 'All' },
  { value: 'agent_output', label: 'Agent Output' },
  { value: 'decision', label: 'Decisions' },
  { value: 'summary', label: 'Summaries' },
  { value: 'wiki', label: 'Wiki' },
  { value: 'manual', label: 'Manual' },
]

onMounted(() => {
  store.searchKnowledge()
})

function doSearch() {
  store.searchKnowledge(searchQuery.value || undefined)
}

function filterBySource(sourceType: string) {
  activeFilter.value = sourceType
  store.searchKnowledge(searchQuery.value || undefined)
}

function sourceColor(type: string) {
  const map: Record<string, string> = { agent_output: 'purple', decision: 'blue', summary: 'green', wiki: 'orange', manual: 'default' }
  return map[type] || 'default'
}

function formatTime(dateStr: string) {
  return new Date(dateStr).toLocaleDateString()
}
</script>
