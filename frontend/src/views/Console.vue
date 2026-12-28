<script setup>
import { onBeforeUnmount, onMounted } from 'vue'
import { useRouter } from 'vue-router'

import { auth } from '../api/client'
import { initConsole, teardownConsole } from '../prototype/console'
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

onBeforeUnmount(() => {
  teardownConsole()
  window.__pwLogoutHook = null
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

.cam-live-video {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  /* 摄像头原图是 4:3（640×480），容器是 16:9：用 contain 保留整幅画面，
     检测框叠层由 console.js 按视频内容矩形对齐，不再裁掉画面上下 25% */
  object-fit: contain;
  background: #0e1b2a;
}

.cam-tab-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--line-strong);
  margin-left: 6px;
  vertical-align: middle;
}

.cam-tab-dot.on {
  background: var(--sage);
}

.ref-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.seg-row:hover {
  border-color: var(--orange) !important;
}

.seg-row.off {
  opacity: 0.72;
}

.day-more:not([open]) .day-menu {
  display: none;
}

/* 告警/事件卡片头：不固定列数，手机/平板自动换行，操作按钮不再把卡片撑出屏幕 */
.alert-head {
  display: flex !important;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 8px;
  grid-template-columns: none !important;
}

.alert-head .alert-ico {
  flex: 0 0 auto;
}

.alert-head h3 {
  grid-column: auto !important;
  flex: 1 1 160px;
  min-width: 0;
  margin: 0;
}

.alert-head .chip {
  justify-self: auto !important;
  flex: 0 0 auto;
}

.alert-head .alert-time {
  margin-left: auto !important;
  flex: 0 0 auto;
}

.alert-head .alert-actions {
  flex: 0 0 auto;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  justify-content: flex-end;
  padding-left: 0;
  margin-left: 0;
}

@media (max-width: 1180px) {
  .grid-2[style*='grid-template-columns'] {
    grid-template-columns: 1fr !important;
  }

  .hero {
    grid-template-columns: 1fr;
    gap: 28px;
  }

  .hero-art {
    height: 230px;
    order: -1;
  }

  .hero-copy h2 {
    font-size: 27px;
  }
}

.modal-backdrop {
  overflow-y: auto;
}

.modal {
  max-height: calc(100vh - 40px);
  overflow-y: auto;
}

.replay-layout > * {
  min-width: 0;
}

@media (max-width: 768px) {
  .page-area {
    padding: 24px 18px 48px;
  }

  .topbar {
    padding: 0 18px;
  }

  .pw-data-note {
    margin: 10px 18px -4px;
  }

  .modal {
    padding: 22px 20px;
  }

  .filter-right {
    flex-wrap: wrap;
    gap: 8px;
  }

  .cam-side > * {
    min-width: 0;
  }
}

@media (max-width: 560px) {
  .section-head {
    flex-wrap: wrap;
    gap: 8px;
  }

  .stack {
    min-width: 0;
    width: 100%;
  }

  .replay-bar {
    flex-wrap: wrap;
    gap: 8px;
  }

  .day-menu {
    left: 0;
    right: auto;
    width: min(216px, calc(100vw - 60px));
  }

  .day-picker {
    margin-left: 0;
    flex-wrap: wrap;
  }

  .hero-art {
    height: 190px;
  }

  .hero-copy h2 {
    font-size: 23px;
  }

  .alert-head h3 {
    flex-basis: calc(100% - 58px);
  }

  .alert-head .alert-time {
    margin-left: 0 !important;
    order: 10;
  }

  .alert-head .alert-actions {
    flex: 1 1 100%;
    justify-content: flex-start;
    order: 20;
    padding-left: 28px;
  }

  .alert-head .alert-actions .btn {
    padding-left: 10px;
    padding-right: 10px;
  }

  .modal {
    padding: 18px 16px;
    border-radius: 13px;
  }

  .modal-actions {
    flex-wrap: wrap;
    gap: 10px;
  }

  .toast-stack {
    left: 12px;
    right: 12px;
    bottom: 14px;
    align-items: stretch;
  }

  .toast {
    max-width: none;
  }
}

@media (max-width: 480px) {
  .page-area {
    padding: 18px 14px 40px;
  }

  .topbar {
    padding: 0 12px;
    height: 58px;
  }

  .topbar-right {
    gap: 8px;
  }

  .topbar-right .pw-user {
    display: none;
  }

  .topbar-right .pw-logout {
    height: 28px;
    padding: 0 9px;
  }

  .pw-data-note {
    margin: 8px 14px -4px;
  }
}
</style>
