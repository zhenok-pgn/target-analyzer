import { createRouter, createWebHistory } from 'vue-router'
import { token } from './api'

import AuthView from './views/AuthView.vue'
import SessionsView from './views/SessionsView.vue'
import ProfilesView from './views/ProfilesView.vue'
import WorkspaceView from './views/WorkspaceView.vue'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/sessions' },
    { path: '/login', name: 'login', component: AuthView },
    { path: '/sessions', name: 'sessions', component: SessionsView },
    { path: '/profiles', name: 'profiles', component: ProfilesView },
    {
      path: '/sessions/:id',
      name: 'workspace',
      component: WorkspaceView,
      props: true,
    },
    { path: '/:pathMatch(.*)*', redirect: '/sessions' },
  ],
})

router.beforeEach((to) => {
  if (!token.value && to.name !== 'login') {
    return { name: 'login', query: { next: to.fullPath } }
  }
  if (token.value && to.name === 'login') return { name: 'sessions' }
})