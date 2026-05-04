import { createRouter, createWebHistory } from 'vue-router'
import DashboardOverview from '@/views/DashboardOverview.vue'
import ProjectDetail from '@/views/ProjectDetail.vue'
import StoryBoard from '@/views/StoryBoard.vue'
import StoryDetail from '@/views/StoryDetail.vue'
import LogCenter from '@/views/LogCenter.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: DashboardOverview },
    { path: '/project/:name', name: 'project', component: ProjectDetail },
    { path: '/project/:name/stories', name: 'stories', component: StoryBoard },
    { path: '/project/:name/stories/:id', name: 'story', component: StoryDetail },
    { path: '/project/:name/logs', name: 'logs', component: LogCenter },
  ],
})

export default router
