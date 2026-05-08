<script setup lang="ts">
import { computed } from 'vue'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { PieChart, BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent } from 'echarts/components'
import VChart from 'vue-echarts'
import type { StorySummary } from '@/api/client'

use([CanvasRenderer, PieChart, BarChart, GridComponent, TooltipComponent, LegendComponent])

const props = defineProps<{
  stories: StorySummary[]
}>()

const pieOption = computed(() => {
  const passed = props.stories.filter((s) => s.passes && !s.skipped).length
  const pending = props.stories.filter((s) => !s.passes && !s.skipped).length
  const skipped = props.stories.filter((s) => s.skipped).length

  return {
    tooltip: { trigger: 'item' },
    legend: { bottom: '0%', left: 'center' },
    series: [
      {
        name: 'Story Status',
        type: 'pie',
        radius: ['40%', '70%'],
        avoidLabelOverlap: false,
        itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
        label: { show: false },
        emphasis: { label: { show: true, fontSize: 14, fontWeight: 'bold' } },
        data: [
          { value: passed, name: 'Passed', itemStyle: { color: '#52c41a' } },
          { value: pending, name: 'Pending', itemStyle: { color: '#faad14' } },
          { value: skipped, name: 'Skipped', itemStyle: { color: '#ff4d4f' } },
        ],
      },
    ],
  }
})

const barOption = computed(() => {
  const withDuration = props.stories
    .filter((s) => s.duration_seconds > 0)
    .sort((a, b) => b.duration_seconds - a.duration_seconds)
    .slice(0, 15)

  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: '3%', right: '4%', bottom: '3%', containLabel: true },
    xAxis: { type: 'category', data: withDuration.map((s) => s.id), axisLabel: { rotate: 45, fontSize: 10 } },
    yAxis: { type: 'value', name: 'Seconds' },
    series: [
      {
        name: 'Duration',
        type: 'bar',
        data: withDuration.map((s) => s.duration_seconds),
        itemStyle: { color: '#1890ff', borderRadius: [4, 4, 0, 0] },
      },
    ],
  }
})
</script>

<template>
  <div style="display: grid; grid-template-columns: 1fr 2fr; gap: 16px;">
    <div>
      <div style="font-size: 13px; color: #888; margin-bottom: 8px; text-align: center;">Status Distribution</div>
      <v-chart :option="pieOption" style="width: 100%; height: 260px;" />
    </div>
    <div>
      <div style="font-size: 13px; color: #888; margin-bottom: 8px; text-align: center;">Top Duration (seconds)</div>
      <v-chart :option="barOption" style="width: 100%; height: 260px;" />
    </div>
  </div>
</template>
