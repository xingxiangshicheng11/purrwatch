<script setup>
import { useRoute } from 'vue-router'

const route = useRoute()

const items = [
  { to: '/', label: '首页' },
  { to: '/live', label: '实时监控' },
  { to: '/playback', label: '回放与标记' },
  { to: '/events', label: '事件告警' },
  { to: '/cats', label: '猫档案' },
  { to: '/environment', label: '环境曲线' },
  { to: '/devices', label: '设备控制' }
]
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand-row">
        <div>
          <div class="brand">PurrWatch</div>
          <div class="brand-sub">多猫居家智能监测与远程管理系统</div>
        </div>
        <span class="brand-sub">框架演示版 v0.1</span>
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
    <main class="page">
      <RouterView />
    </main>
  </div>
</template>
