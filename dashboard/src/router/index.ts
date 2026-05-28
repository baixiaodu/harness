import { createRouter, createWebHistory } from 'vue-router'
import DashboardOverview from '@/views/DashboardOverview.vue'
import ProjectDetail from '@/views/ProjectDetail.vue'
import StoryBoard from '@/views/StoryBoard.vue'
import StoryDetail from '@/views/StoryDetail.vue'
import LogCenter from '@/views/LogCenter.vue'
import SandboxView from '@/views/SandboxView.vue'
import WorktreeView from '@/views/WorktreeView.vue'
import LoginView from '@/views/LoginView.vue'

// Platform pages
import PlatformHome from '@/views/platform/PlatformHome.vue'
import WorkspaceDashboard from '@/views/platform/WorkspaceDashboard.vue'
import ProjectKanban from '@/views/platform/ProjectKanban.vue'
import IssueDetail from '@/views/platform/IssueDetail.vue'
import AgentRegistry from '@/views/platform/AgentRegistry.vue'
import KnowledgeBase from '@/views/platform/KnowledgeBase.vue'
import TeamView from '@/views/platform/TeamView.vue'
import RuntimesView from '@/views/platform/RuntimesView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: LoginView },

    // Local dashboard routes (existing)
    { path: '/', name: 'overview', component: DashboardOverview },
    { path: '/project/:name', name: 'project', component: ProjectDetail },
    { path: '/project/:name/stories', name: 'stories', component: StoryBoard },
    { path: '/project/:name/stories/:id', name: 'story', component: StoryDetail },
    { path: '/project/:name/logs', name: 'logs', component: LogCenter },
    { path: '/project/:name/sandbox', name: 'sandbox', component: SandboxView },
    { path: '/project/:name/worktrees', name: 'worktrees', component: WorktreeView },

    // Platform routes (multi-workspace collaboration)
    { path: '/platform', name: 'platform-home', component: PlatformHome, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace', name: 'workspace-dashboard', component: WorkspaceDashboard, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/p/:project', name: 'project-kanban', component: ProjectKanban, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/p/:project/i/:issueId', name: 'issue-detail', component: IssueDetail, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/agents', name: 'agent-registry', component: AgentRegistry, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/knowledge', name: 'knowledge-base', component: KnowledgeBase, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/team', name: 'team-view', component: TeamView, meta: { requiresAuth: true } },
    { path: '/platform/w/:workspace/runtimes', name: 'runtimes', component: RuntimesView, meta: { requiresAuth: true } },
  ],
})

router.beforeEach((to, _from, next) => {
  const token = localStorage.getItem('platform_token')
  if (to.meta.requiresAuth && !token) {
    next({ name: 'login', query: { redirect: to.fullPath } })
  } else if (to.name === 'login' && token) {
    next({ path: '/platform' })
  } else {
    next()
  }
})

export default router
