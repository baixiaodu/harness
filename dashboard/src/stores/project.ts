import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { listProjects, getProjectState, connectEvents, createProject, type ProjectMeta, type ProjectState } from '@/api/client'

export const useProjectStore = defineStore('project', () => {
  const projects = ref<ProjectMeta[]>([])
  const currentState = ref<ProjectState | null>(null)
  const currentName = ref('')
  const loading = ref(false)
  const sseClose = ref<(() => void) | null>(null)
  let _refreshTimer: ReturnType<typeof setTimeout> | null = null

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

  function _debouncedRefresh(name: string) {
    if (_refreshTimer) {
      clearTimeout(_refreshTimer)
    }
    _refreshTimer = setTimeout(() => {
      _refreshTimer = null
      loadProject(name).catch(() => { /* ignore background refresh errors */ })
    }, 3000)
  }

  function startRealtime(name: string) {
    stopRealtime()
    sseClose.value = connectEvents(name, (msg: any) => {
      if (msg.type === 'state_changed') {
        // Lightweight event: debounce full state refresh
        _debouncedRefresh(name)
      }
    })
  }

  function stopRealtime() {
    if (sseClose.value) {
      sseClose.value()
      sseClose.value = null
    }
    if (_refreshTimer) {
      clearTimeout(_refreshTimer)
      _refreshTimer = null
    }
  }

  async function createProjectAction(name: string): Promise<{ name: string; path: string }> {
    const result = await createProject(name)
    await loadProjects()
    return result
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
    createProject: createProjectAction,
    startRealtime,
    stopRealtime,
  }
})
