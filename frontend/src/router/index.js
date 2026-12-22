import { createRouter, createWebHistory } from 'vue-router'

import Dashboard from '../views/Dashboard.vue'
import Live from '../views/Live.vue'
import Playback from '../views/Playback.vue'
import Events from '../views/Events.vue'
import Cats from '../views/Cats.vue'
import Environment from '../views/Environment.vue'
import Devices from '../views/Devices.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: Dashboard },
    { path: '/live', name: 'live', component: Live },
    { path: '/playback', name: 'playback', component: Playback },
    { path: '/events', name: 'events', component: Events },
    { path: '/cats', name: 'cats', component: Cats },
    { path: '/environment', name: 'environment', component: Environment },
    { path: '/devices', name: 'devices', component: Devices }
  ]
})

export default router
