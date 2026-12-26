<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/client'
import { setSession } from '../api/session'

const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const loading = ref(false)
const errorMessage = ref('')

function getRedirectPath() {
  const redirect = route.query.redirect
  return typeof redirect === 'string' && redirect.startsWith('/') && redirect !== '/login' ? redirect : '/'
}

async function submit() {
  if (loading.value) return
  errorMessage.value = ''
  if (!username.value.trim() || !password.value) {
    errorMessage.value = '请输入用户名和密码'
    return
  }
  loading.value = true
  try {
    const result = await api.login({ username: username.value.trim(), password: password.value })
    setSession(result.access_token, result.user)
    await router.replace(getRedirectPath())
  } catch (error) {
    if (error?.status === 401) errorMessage.value = '用户名或密码错误'
    else if (error?.code === 'NETWORK') errorMessage.value = '网络异常，无法连接后端服务，请稍后重试'
    else errorMessage.value = error?.message || '登录失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <div class="card login-card">
      <div class="login-brand">PurrWatch</div>
      <div class="brand-sub login-sub">多猫居家智能监测与远程管理系统</div>
      <h2 class="page-title login-title">登录</h2>
      <div v-if="route.query.reason === 'expired'" class="alert-banner danger">登录状态已失效，请重新登录。</div>
      <div v-if="errorMessage" class="alert-banner danger">{{ errorMessage }}</div>
      <form class="list" @submit.prevent="submit">
        <label class="field-label" for="login-username">用户名</label>
        <input
          id="login-username"
          v-model="username"
          name="username"
          autocomplete="username"
          placeholder="请输入用户名"
          :disabled="loading"
        />
        <label class="field-label" for="login-password">密码</label>
        <input
          id="login-password"
          v-model="password"
          name="password"
          type="password"
          autocomplete="current-password"
          placeholder="请输入密码"
          :disabled="loading"
        />
        <button class="btn primary login-btn" type="submit" :disabled="loading">
          {{ loading ? '登录中...' : '登录' }}
        </button>
      </form>
      <p class="muted login-tip">登录状态仅保存在本浏览器，请勿在公共电脑保存登录信息。</p>
    </div>
  </div>
</template>
