/**
 * Platform API client for the Agent + Human collaboration platform.
 */
import axios from 'axios'

const platformApi = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// Request interceptor: attach JWT token
platformApi.interceptors.request.use((config) => {
  const token = localStorage.getItem('platform_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// --- Types ---

export interface Workspace {
  id: string
  slug: string
  name: string
  description: string
  member_count: number
  project_count: number
  agent_count: number
  created_at: string
}

export interface Project {
  id: string
  workspace_id: string
  slug: string
  name: string
  description: string
  status: string
  repo_url: string
  issue_count: number
  created_at: string
}

export interface Issue {
  id: string
  project_id: string
  number: number
  title: string
  description: string
  status: string
  priority: string
  issue_type: string
  assignee_type: string | null
  assignee_id: string | null
  assignee_name: string | null
  reporter_id: string | null
  labels: string[]
  due_date: string | null
  created_at: string
  updated_at: string
}

export interface Agent {
  id: string
  workspace_id: string
  name: string
  display_name: string
  description: string
  runtime: string
  capabilities: string[]
  status: string
  config: Record<string, unknown>
  daemon_count: number
  created_at: string
}

export interface KnowledgeEntry {
  id: string
  workspace_id: string
  project_id: string | null
  title: string
  content: string
  source_type: string
  source_name: string | null
  issue_id: string | null
  tags: string[]
  created_at: string
}

export interface MemberWorkload {
  id: string
  name: string
  type: 'human' | 'agent'
  status: string
  active_tasks: number
  completed_tasks: number
  max_tasks: number | null
}

export interface Activity {
  id: string
  actor_type: string
  actor_name: string
  action: string
  description: string
  created_at: string
}

export interface Runtime {
  id: string
  workspace_id: string
  daemon_id: string
  name: string
  runtime_mode: string
  provider: string
  status: string
  device_info: Record<string, unknown>
  extra: Record<string, unknown>
  timezone: string
  last_seen_at: string | null
  created_at: string
  updated_at: string
}

// --- Auth ---

export async function login(email: string, password: string) {
  const { data } = await platformApi.post('/auth/login', { email, password })
  localStorage.setItem('platform_token', data.access_token)
  return data
}

export async function getMe() {
  const { data } = await platformApi.get('/auth/me')
  return data
}

// --- Workspaces ---

export async function listWorkspaces() {
  const { data } = await platformApi.get<Workspace[]>('/workspaces')
  return data
}

export async function createWorkspace(body: { slug: string; name: string; description?: string }) {
  const { data } = await platformApi.post<Workspace>('/workspaces', body)
  return data
}

// --- Projects ---

export async function listProjects(workspaceId: string) {
  const { data } = await platformApi.get<Project[]>(`/workspaces/${workspaceId}/projects`)
  return data
}

export async function createProject(workspaceId: string, body: { slug: string; name: string; description?: string }) {
  const { data } = await platformApi.post<Project>(`/workspaces/${workspaceId}/projects`, body)
  return data
}

// --- Issues ---

export async function listIssues(workspaceId: string, projectId: string, params?: Record<string, string>) {
  const { data } = await platformApi.get<Issue[]>(
    `/workspaces/${workspaceId}/projects/${projectId}/issues`,
    { params },
  )
  return data
}

export async function createIssue(workspaceId: string, projectId: string, body: Partial<Issue>) {
  const { data } = await platformApi.post<Issue>(
    `/workspaces/${workspaceId}/projects/${projectId}/issues`,
    body,
  )
  return data
}

export async function assignIssue(workspaceId: string, projectId: string, issueId: string, assigneeType: string, assigneeId: string) {
  const { data } = await platformApi.post<Issue>(
    `/workspaces/${workspaceId}/projects/${projectId}/issues/${issueId}/assign`,
    { assignee_type: assigneeType, assignee_id: assigneeId },
  )
  return data
}

export async function changeIssueStatus(workspaceId: string, projectId: string, issueId: string, status: string) {
  const { data } = await platformApi.post<Issue>(
    `/workspaces/${workspaceId}/projects/${projectId}/issues/${issueId}/status`,
    { status },
  )
  return data
}

// --- Agents ---

export async function listAgents(workspaceId: string) {
  const { data } = await platformApi.get<Agent[]>(`/workspaces/${workspaceId}/agents`)
  return data
}

export async function registerAgent(workspaceId: string, body: { name: string; display_name: string; runtime: string; capabilities?: string[] }) {
  const { data } = await platformApi.post(`/workspaces/${workspaceId}/agents/register`, body)
  return data
}

// --- Knowledge ---

export async function searchKnowledge(workspaceId: string, q?: string, params?: Record<string, string>) {
  const { data } = await platformApi.get(`/workspaces/${workspaceId}/knowledge`, {
    params: { q, ...params },
  })
  return data
}

export async function createKnowledge(workspaceId: string, body: { title: string; content: string; source_type: string; tags?: string[] }) {
  const { data } = await platformApi.post<KnowledgeEntry>(`/workspaces/${workspaceId}/knowledge`, body)
  return data
}

// --- Team ---

export async function getTeamWorkload(workspaceId: string) {
  const { data } = await platformApi.get<{ members: MemberWorkload[] }>(`/workspaces/${workspaceId}/team/workload`)
  return data
}

// --- Activities ---

export async function listActivities(workspaceId: string, limit = 20) {
  const { data } = await platformApi.get<Activity[]>(`/workspaces/${workspaceId}/activities`, {
    params: { limit },
  })
  return data
}

// --- Runtimes ---

export async function listRuntimes(workspaceId: string) {
  const { data } = await platformApi.get<Runtime[]>(`/runtimes?workspace_id=${workspaceId}`)
  return data
}

export async function removeRuntime(runtimeId: string) {
  await platformApi.delete(`/runtimes/${runtimeId}`)
}

export { platformApi }
