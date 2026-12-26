<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { clearSession, session } from './api/session'

const route = useRoute()
const router = useRouter()

const isLoginPage = computed(() => route.name === 'login')
const items = [
  { to: '/', label: '首页' },
  { to: '/live', label: '实时监控' },
  { to: '/playback', label: '回放与标记' },
  { to: '/events', label: '事件告警' },
  { to: '/cats', label: '猫档案' },
  { to: '/environment', label: '三节点历史' },
  { to: '/devices', label: '设备控制' }
]

function logout() {
  clearSession()
  router.replace({ name: 'login' })
}
</script>

<template>
  <div class="app-shell">
    <header v-if="!isLoginPage" class="topbar">
      <div class="brand-row">
        <div>
          <div class="brand">PurrWatch</div>
          <div class="brand-sub">多猫居家智能监测与远程管理系统</div>
        </div>
        <div class="row user-row">
          <span class="tag ok">真实数据模式 REAL</span>
          <span class="brand-sub">{{ session.user?.username || '已登录用户' }}</span>
          <button class="btn small" type="button" @click="logout">退出登录</button>
        </div>
      </div>
      <nav class="nav">
        <RouterLink
          v-for="item in items"
          :key="item.to"
          :to="item.to"
          class="nav-link"
          :class="{ active: route.path === item.to }"
        >
          {{ item.label }}
        </RouterLink>
      </nav>
    </header>
    <main :class="isLoginPage ? 'login-main' : 'page'">
      <RouterView />
    </main>
  </div>
</template>
