<script setup>
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'

import { auth } from '../api/client'
import { initConsole } from '../prototype/console'
import { consoleShell } from '../prototype/shell'

const router = useRouter()

onMounted(() => {
  initConsole()

  const user = document.getElementById('pwUser')
  if (user) user.textContent = auth.user?.username || ''

  const logout = () => {
    auth.clear()
    router.replace({ name: 'login' })
  }
  window.__pwLogoutHook = logout
  document.getElementById('pwLogout')?.addEventListener('click', logout)
})
</script>

<template>
  <!-- 管理端界面：结构与样式来自界面原型，交互由 prototype/console.js 接管 -->
  <div class="pw-console-host" v-html="consoleShell"></div>
</template>

<style>
.pw-console-host {
  min-height: 100vh;
}

.topbar-right .pw-user {
  font-size: 12px;
  color: var(--ink-3);
  margin-right: 2px;
}

.topbar-right .pw-logout {
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  background: #fff;
  color: var(--ink-2);
  font-size: 12px;
  cursor: pointer;
  transition: 0.16s;
}

.topbar-right .pw-logout:hover {
  border-color: var(--orange);
  color: var(--orange-deep);
}
</style>
