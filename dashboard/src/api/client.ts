import axios from 'axios'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

export interface ProjectMeta {
  name: string
  status: string
  phase: number
  total_phases: number
  total_stories: number
  completed_stories: number
  pending_stories: number
  last_updated: string
  run_mode: string
}

export interface StorySummary {
  id: string
  title: string
  passes: boolean
  skipped: boolean
  duration_seconds: number
  attempts: number
  phase: number
}

export interface ProjectState {
  project: string
  status: string
  current_story: Record<string, unknown>
  pending_stories: string[]
  completed_stories: Array<Record<string, unknown>>
  failure_history: Array<Record<string, unknown>>
  stories: StorySummary[]
  phase: Record<string, unknown>
  overseer: Record<string, unknown>
  progress: string
  diagnostics: Array<Record<string, unknown>>
  logs: Array<Record<string, unknown>>
  run_mode: string
}

export async function listProjects(): Promise<ProjectMeta[]> {
  const res = await api.get('/projects')
  return res.data
}

export async function getProjectState(name: string): Promise<ProjectState> {
  const res = await api.get(`/projects/${name}/state`)
  return res.data
}

export async function getProgress(name: string): Promise<string> {
  const res = await api.get(`/projects/${name}/progress`)
  return res.data
}

export async function getLog(name: string, logName: string): Promise<string> {
  const res = await api.get(`/projects/${name}/logs/${logName}`, {
    responseType: 'text',
  })
  return res.data
}

export async function getDiagnostic(name: string, diagPath: string): Promise<string> {
  const res = await api.get(`/projects/${name}/diagnostics/${diagPath}`, {
    responseType: 'text',
  })
  return res.data
}

export async function skipStory(name: string, storyId: string): Promise<void> {
  await api.post(`/projects/${name}/stories/${storyId}/skip`)
}

export async function retryStory(name: string, storyId: string): Promise<void> {
  await api.post(`/projects/${name}/stories/${storyId}/retry`)
}

export async function getSandbox(name: string): Promise<Record<string, unknown>> {
  const res = await api.get(`/projects/${name}/sandbox`)
  return res.data
}

export async function getWorktrees(name: string): Promise<Record<string, unknown>> {
  const res = await api.get(`/projects/${name}/worktrees`)
  return res.data
}

export async function removeWorktree(name: string, wtPath: string): Promise<void> {
  await api.delete(`/projects/${name}/worktrees/${encodeURIComponent(wtPath)}`)
}

export async function getRunMode(name: string): Promise<string> {
  const res = await api.get(`/projects/${name}/run-mode`)
  return res.data.run_mode as string
}

export async function setRunMode(name: string, mode: 'single' | 'multi'): Promise<void> {
  await api.post(`/projects/${name}/run-mode`, { run_mode: mode })
}

export function connectEvents(name: string, onMessage: (data: unknown) => void): () => void {
  const es = new EventSource(`/api/projects/${name}/events`)
  es.onmessage = (e) => {
    try {
      onMessage(JSON.parse(e.data))
    } catch {
      onMessage(e.data)
    }
  }
  return () => es.close()
}

export default api
