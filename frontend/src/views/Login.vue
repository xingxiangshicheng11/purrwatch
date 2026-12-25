<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, auth } from '../api/client'

const router = useRouter()
const mode = ref('login')
const username = ref('demo')
const password = ref('demo123456')
const loading = ref(false)
const error = ref('')

async function submit() {
  if (!username.value.trim() || !password.value) {
    error.value = '请输入用户名和密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const payload =
      mode.value === 'login'
        ? await api.login(username.value.trim(), password.value)
        : await api.register(username.value.trim(), password.value)
    auth.save(payload)
    router.replace({ name: 'console' })
  } catch (err) {
    if (err.name === 'NetworkError') {
      error.value = '连不上后台，请先启动服务（127.0.0.1:8000）'
    } else if (err.name === 'AuthError') {
      error.value = '用户名或密码不正确'
    } else {
      error.value = err.message || '请求失败'
    }
  } finally {
    loading.value = false
  }
}

function switchMode() {
  mode.value = mode.value === 'login' ? 'register' : 'login'
  error.value = ''
}
</script>

<template>
  <div class="login-page">
    <form class="login-card" @submit.prevent="submit">
      <div class="login-brand">PurrWatch</div>
      <p class="login-sub">居家智能监测 · 管理端</p>

      <label class="field">
        <span>用户名</span>
        <input v-model="username" autocomplete="username" placeholder="demo" />
      </label>
      <label class="field">
        <span>密码</span>
        <input v-model="password" type="password" autocomplete="current-password" placeholder="至少 6 位" />
      </label>

      <p v-if="error" class="login-err">{{ error }}</p>

      <button class="login-btn" type="submit" :disabled="loading">
        {{ loading ? '处理中…' : mode === 'login' ? '登录' : '注册并登录' }}
      </button>

      <button class="login-switch" type="button" @click="switchMode">
        {{ mode === 'login' ? '没有账号？注册一个' : '已有账号？返回登录' }}
      </button>

      <p class="login-hint">演示账号 demo / demo123456</p>
    </form>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg);
}

.login-card {
  width: 348px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  padding: 28px 26px 22px;
  box-shadow: 0 12px 32px rgba(24, 58, 92, 0.06);
}

.login-brand {
  font-size: 21px;
  font-weight: 700;
  color: var(--ink);
  letter-spacing: 0.2px;
}

.login-sub {
  margin: 3px 0 22px;
  font-size: 12px;
  color: var(--ink-3);
}

.field {
  display: block;
  margin-bottom: 13px;
}

.field span {
  display: block;
  font-size: 12px;
  color: var(--ink-2);
  margin-bottom: 5px;
}

.field input {
  width: 100%;
  height: 36px;
  padding: 0 11px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  font-size: 13px;
  color: var(--ink);
  background: #fff;
}

.field input:focus {
  outline: none;
  border-color: var(--orange);
  box-shadow: 0 0 0 3px var(--orange-soft);
}

.login-err {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--rose);
}

.login-btn {
  width: 100%;
  height: 38px;
  border: 0;
  border-radius: var(--radius-md);
  background: var(--orange);
  color: #fff;
  font-size: 14px;
  cursor: pointer;
}

.login-btn:disabled {
  opacity: 0.6;
  cursor: default;
}

.login-switch {
  width: 100%;
  margin-top: 10px;
  border: 0;
  background: transparent;
  color: var(--orange-deep);
  font-size: 12px;
  cursor: pointer;
}

.login-hint {
  margin: 16px 0 0;
  font-size: 11px;
  color: var(--ink-3);
}
</style>
