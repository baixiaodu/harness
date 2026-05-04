import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { listProjects, getProjectState, connectEvents, type ProjectMeta, type ProjectState } from '@/api/client'

export const useProjectStore = defineStore('project', () => {
  const projects = ref<ProjectMeta[]>([])
  const currentState = ref<ProjectState | null>(null)
  const currentName = ref('')
  const loading = ref(false)
  const sseClose = ref<(() => void) | null>(null)

  const completedCount = computed(() =>
    currentState.value?.stories.filter((s: any) => s.passes && !s.skipped).length ?? 0
  )
  const pendingCount = computed(() =>
    currentState.value?.stories.filter((s: any) => !s.passes && !s.skipped).length ?? 0
  )
  const skippedCount = computed(() =>
    currentState.value?.stories.filter((s: any) => s.skipped).length ?? 0
  )

  async function loadProjects() {
    projects.value = await listProjects()
  }

  async function loadProject(name: string) {
    loading.value = true
    currentName.value = name
    try {
      currentState.value = await getProjectState(name)
    } finally {
      loading.value = false
    }
  }

  function startRealtime(name: string) {
    stopRealtime()
    sseClose.value = connectEvents(name, (msg: any) => {
      if (msg.type === 'state' && msg.data) {
        currentState.value = msg.data
      }
    })
  }

  function stopRealtime() {
    if (sseClose.value) {
      sseClose.value()
      sseClose.value = null
    }
  }

  return {
    projects,
    currentState,
    currentName,
    loading,
    completedCount,
    pendingCount,
    skippedCount,
    loadProjects,
    loadProject,
    startRealtime,
    stopRealtime,
  }
})
