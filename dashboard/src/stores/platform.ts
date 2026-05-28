/**
 * Platform Pinia store for workspace/project/issue state.
 */
import { defineStore } from 'pinia'
import { ref } from 'vue'
import type {
  Activity,
  Agent,
  Issue,
  KnowledgeEntry,
  MemberWorkload,
  Project,
  Runtime,
  Workspace,
} from '../api/platform-client'
import * as api from '../api/platform-client'

export const usePlatformStore = defineStore('platform', () => {
  // --- State ---
  const workspaces = ref<Workspace[]>([])
  const currentWorkspace = ref<Workspace | null>(null)
  const projects = ref<Project[]>([])
  const currentProject = ref<Project | null>(null)
  const issues = ref<Issue[]>([])
  const agents = ref<Agent[]>([])
  const runtimes = ref<Runtime[]>([])
  const activities = ref<Activity[]>([])
  const teamWorkload = ref<MemberWorkload[]>([])
  const knowledgeResults = ref<{ total: number; entries: KnowledgeEntry[] }>({ total: 0, entries: [] })

  const loading = ref(false)
  const error = ref<string | null>(null)

  // --- Actions ---

  async function fetchWorkspaces() {
    loading.value = true
    try {
      workspaces.value = await api.listWorkspaces()
    } catch (e: any) {
      error.value = e.message
    } finally {
      loading.value = false
    }
  }

  async function selectWorkspace(ws: Workspace) {
    currentWorkspace.value = ws
    await Promise.all([fetchProjects(), fetchAgents(), fetchRuntimes(), fetchActivities()])
  }

  async function fetchProjects() {
    if (!currentWorkspace.value) return
    try {
      projects.value = await api.listProjects(currentWorkspace.value.id)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function selectProject(proj: Project) {
    currentProject.value = proj
    await fetchIssues()
  }

  async function fetchIssues() {
    if (!currentWorkspace.value || !currentProject.value) return
    try {
      issues.value = await api.listIssues(currentWorkspace.value.id, currentProject.value.id)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function fetchAgents() {
    if (!currentWorkspace.value) return
    try {
      agents.value = await api.listAgents(currentWorkspace.value.id)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function fetchRuntimes() {
    if (!currentWorkspace.value) return
    try {
      runtimes.value = await api.listRuntimes(currentWorkspace.value.id)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function fetchActivities() {
    if (!currentWorkspace.value) return
    try {
      activities.value = await api.listActivities(currentWorkspace.value.id)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function fetchTeamWorkload() {
    if (!currentWorkspace.value) return
    try {
      const data = await api.getTeamWorkload(currentWorkspace.value.id)
      teamWorkload.value = data.members
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function searchKnowledge(query?: string) {
    if (!currentWorkspace.value) return
    try {
      knowledgeResults.value = await api.searchKnowledge(currentWorkspace.value.id, query)
    } catch (e: any) {
      error.value = e.message
    }
  }

  async function assignIssueToAgent(issueId: string, agentId: string) {
    if (!currentWorkspace.value || !currentProject.value) return
    try {
      const updated = await api.assignIssue(
        currentWorkspace.value.id,
        currentProject.value.id,
        issueId,
        'agent',
        agentId,
      )
      const idx = issues.value.findIndex((i) => i.id === issueId)
      if (idx >= 0) issues.value[idx] = updated
    } catch (e: any) {
      error.value = e.message
    }
  }

  return {
    workspaces,
    currentWorkspace,
    projects,
    currentProject,
    issues,
    agents,
    runtimes,
    activities,
    teamWorkload,
    knowledgeResults,
    loading,
    error,
    fetchWorkspaces,
    selectWorkspace,
    selectProject,
    fetchIssues,
    fetchAgents,
    fetchRuntimes,
    fetchActivities,
    fetchTeamWorkload,
    searchKnowledge,
    assignIssueToAgent,
  }
})
