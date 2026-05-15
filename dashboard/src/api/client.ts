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
  paused: boolean
  approval_pending?: Record<string, unknown>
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

export async function lifecycleRetryStory(name: string, storyId: string): Promise<{ status: string; story_id: string }> {
  const res = await api.post(`/projects/${name}/retry/${storyId}`)
  return res.data
}

export async function lifecycleRollbackStory(name: string, storyId: string): Promise<{ status: string; story_id: string }> {
  const res = await api.post(`/projects/${name}/rollback/${storyId}`)
  return res.data
}

export async function resetProject(name: string, keepPrd: boolean = false): Promise<{ status: string; keep_prd: boolean }> {
  const res = await api.post(`/projects/${name}/reset?keep_prd=${keepPrd}`)
  return res.data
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

export async function startProject(
  name: string,
  options?: { tool?: string; max_iterations?: number },
): Promise<{ status: string; pid?: number }> {
  const res = await api.post(`/projects/${name}/start`, options || {})
  return res.data
}

export async function stopProject(name: string, force: boolean = false): Promise<{ status: string }> {
  const res = await api.post(`/projects/${name}/stop${force ? '?force=true' : ''}`)
  return res.data
}

export async function pauseProject(name: string): Promise<{ status: string }> {
  const res = await api.post(`/projects/${name}/pause`)
  return res.data
}

export async function resumeProject(name: string): Promise<{ status: string; pid?: number; message?: string }> {
  const res = await api.post(`/projects/${name}/resume`)
  return res.data
}

export interface ApprovalRequest {
  pending: boolean
  type?: string
  story_id?: string
  title?: string
  acceptance_criteria?: string[]
  diff_stat?: string
  changed_files?: string[]
  requested_at?: string
}

export interface RecoveryStatus {
  blocked: boolean
  reason: string
  retry_after: number
}

export interface PhaseInfo {
  number: number
  id: string
  title: string
  branch: string
  description: string
  status: 'done' | 'in_progress' | 'pending' | 'failed'
  story_count: number
}

export interface PhasesResponse {
  phases: PhaseInfo[]
  total: number
  plan_title: string
}

export async function getPendingApproval(name: string): Promise<ApprovalRequest> {
  const res = await api.get(`/projects/${name}/pending-approval`)
  return res.data
}

export async function approveRequest(name: string, type: string): Promise<{ status: string }> {
  const res = await api.post(`/projects/${name}/approve`, { type })
  return res.data
}

export async function rejectRequest(name: string, type: string, reason?: string): Promise<{ status: string }> {
  const res = await api.post(`/projects/${name}/reject`, { type, reason: reason || 'Human rejected' })
  return res.data
}

export async function getRecovery(name: string): Promise<RecoveryStatus> {
  const res = await api.get(`/projects/${name}/recovery`)
  return res.data
}

export async function getPhases(name: string): Promise<PhasesResponse> {
  const res = await api.get(`/projects/${name}/phases`)
  return res.data
}

export interface ContextHistoryEntry {
  iteration: number
  story_id: string
  story_title: string
  exit_code: number
  duration_seconds: number
  timestamp: string
  git_diff: {
    files: number
    insertions: number
    deletions: number
    changed_files?: string[]
  }
  key_decisions: string[]
  approach: string
  blockers: string[]
}

export async function getContextHistory(name: string, limit?: number): Promise<ContextHistoryEntry[]> {
  const res = await api.get(`/projects/${name}/context-history`, { params: { limit } })
  return res.data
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

export async function createProject(name: string): Promise<{ name: string; path: string }> {
  const res = await api.post('/projects', { name })
  return res.data
}

export interface WorkspaceInfo {
  path: string
  project_count: number
}

export async function getWorkspaceInfo(): Promise<WorkspaceInfo> {
  const res = await api.get('/workspace')
  return res.data
}

export async function reinitWorkspace(): Promise<{ status: string; path: string }> {
  const res = await api.post('/workspace/reinit')
  return res.data
}

export default api
