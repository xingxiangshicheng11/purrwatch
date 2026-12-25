import { createRouter, createWebHistory } from 'vue-router'

import { auth } from '../api/client'
import Console from '../views/Console.vue'
import Login from '../views/Login.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: Login, meta: { public: true } },
    { path: '/:pathMatch(.*)*', name: 'console', component: Console }
  ]
})

router.beforeEach((to) => {
  if (!to.meta.public && !auth.loggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.loggedIn) return { name: 'console' }
  return true
})

export default router
