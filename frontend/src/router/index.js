import { createRouter, createWebHistory } from 'vue-router'

import Login from '../views/Login.vue'
import Dashboard from '../views/Dashboard.vue'
import Live from '../views/Live.vue'
import Playback from '../views/Playback.vue'
import Events from '../views/Events.vue'
import Cats from '../views/Cats.vue'
import Environment from '../views/Environment.vue'
import Devices from '../views/Devices.vue'
import { session } from '../api/session'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: Login, meta: { public: true } },
    { path: '/', name: 'dashboard', component: Dashboard },
    { path: '/live', name: 'live', component: Live },
    { path: '/playback', name: 'playback', component: Playback },
    { path: '/events', name: 'events', component: Events },
    { path: '/cats', name: 'cats', component: Cats },
    { path: '/environment', name: 'environment', component: Environment },
    { path: '/devices', name: 'devices', component: Devices }
  ]
})

router.beforeEach((to) => {
  if (to.meta.public) {
    if (to.name === 'login' && session.token) return { name: 'dashboard' }
    return true
  }
  if (!session.token) return { name: 'login', query: { redirect: to.fullPath } }
  return true
})

if (typeof window !== 'undefined') {
  window.addEventListener('purrwatch:unauthorized', () => {
    const current = router.currentRoute.value
    if (current.name === 'login') return
    router.replace({ name: 'login', query: { redirect: current.fullPath, reason: 'expired' } })
  })
}

export default router
