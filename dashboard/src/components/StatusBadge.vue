<script setup lang="ts">
import { Badge } from 'ant-design-vue'

const props = defineProps<{ status: string }>()

const statusMap: Record<string, { color: string; text: string }> = {
  running: { color: 'blue', text: 'Running' },
  complete: { color: 'green', text: 'Complete' },
  recovering: { color: 'orange', text: 'Recovering' },
  stopped_max_iterations: { color: 'red', text: 'Max Iterations' },
  stopped_all_skipped: { color: 'red', text: 'All Skipped' },
  stopped_empty_run: { color: 'red', text: 'Empty Run' },
  stopped_memory_starvation: { color: 'red', text: 'Memory Starvation' },
  timed_out: { color: 'red', text: 'Timed Out' },
  crashed: { color: 'red', text: 'Crashed' },
  needs_review: { color: 'purple', text: 'Needs Review' },
  stopped: { color: 'default', text: 'Stopped' },
  paused: { color: 'orange', text: 'Paused' },
  unknown: { color: 'default', text: 'Unknown' },
}

const mapped = statusMap[props.status] || { color: 'default', text: props.status }
</script>

<template>
  <Badge :status="mapped.color as 'success' | 'processing' | 'default' | 'error' | 'warning'" :text="mapped.text" />
</template>
