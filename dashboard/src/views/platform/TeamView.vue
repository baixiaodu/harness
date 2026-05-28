<template>
  <div class="team-view">
    <h1 class="page-title">Team Overview</h1>

    <a-row :gutter="[16, 16]">
      <a-col v-for="member in store.teamWorkload" :key="member.id" :span="8">
        <a-card>
          <template #title>
            <span v-if="member.type === 'agent'">🤖</span>
            <span v-else>👤</span>
            {{ member.name }}
          </template>
          <template #extra>
            <a-tag :color="member.status === 'online' ? 'green' : member.status === 'busy' ? 'blue' : 'default'">
              {{ member.status }}
            </a-tag>
          </template>

          <a-row :gutter="8">
            <a-col :span="8">
              <a-statistic title="Active" :value="member.active_tasks" />
            </a-col>
            <a-col :span="8">
              <a-statistic title="Completed" :value="member.completed_tasks" />
            </a-col>
            <a-col :span="8">
              <a-statistic title="Max" :value="member.max_tasks ?? '∞'" />
            </a-col>
          </a-row>

          <a-progress
            v-if="member.max_tasks"
            :percent="Math.round((member.active_tasks / member.max_tasks) * 100)"
            :status="member.active_tasks >= (member.max_tasks ?? Infinity) ? 'exception' : 'active'"
            style="margin-top: 12px"
          />
        </a-card>
      </a-col>
    </a-row>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { usePlatformStore } from '../../stores/platform'

const store = usePlatformStore()

onMounted(() => {
  store.fetchTeamWorkload()
})
</script>
