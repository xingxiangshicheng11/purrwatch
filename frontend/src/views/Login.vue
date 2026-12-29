<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, auth } from '../api/client'

const router = useRouter()
const mode = ref('login')
const account = ref('')
const password = ref('')
const confirmPassword = ref('')
const remember = ref(true)
const loading = ref(false)
const error = ref('')

function switchMode(next) {
  mode.value = next === 'register' ? 'register' : 'login'
  error.value = ''
  password.value = ''
  confirmPassword.value = ''
}

function doAuth(kind, username, pwd) {
  error.value = ''
  loading.value = true
  const run = kind === 'register' ? api.register(username, pwd) : api.login(username, pwd)
  return run
    .then((payload) => {
      auth.save(payload, remember.value)
      router.replace({ name: 'console' })
    })
    .catch((err) => {
      if (err.name === 'NetworkError') {
        error.value = '连不上后台服务，确认后端已启动（默认 8000 端口）且页面是通过 Vite/Nginx 代理访问'
      } else if (kind === 'login' && err.name === 'AuthError') {
        error.value = '用户名或密码不正确'
      } else if (err.status === 409 || /exists/i.test(err.message || '')) {
        error.value = '账号已存在，请直接登录或换一个账号'
      } else {
        error.value = err.message || (kind === 'register' ? '注册失败，请稍后重试' : '登录失败，请稍后重试')
      }
    })
    .finally(() => {
      loading.value = false
    })
}

function submit() {
  const u = account.value.trim()
  if (!u) {
    error.value = '请输入账号'
    return
  }
  if (mode.value === 'register') {
    if (u.length < 2 || u.length > 32) {
      error.value = '账号长度需为 2–32 位'
      return
    }
    if (!/^[A-Za-z0-9_.\-\u4e00-\u9fff]+$/.test(u)) {
      error.value = '账号仅支持字母、数字、下划线、横线、点和中文'
      return
    }
    if (!password.value || password.value.length < 6) {
      error.value = '密码至少 6 位'
      return
    }
    if (password.value !== confirmPassword.value) {
      error.value = '两次输入的密码不一致'
      return
    }
    doAuth('register', u, password.value)
    return
  }
  if (!password.value) {
    error.value = '请输入密码'
    return
  }
  doAuth('login', u, password.value)
}

function loginDemo() {
  mode.value = 'login'
  confirmPassword.value = ''
  account.value = 'demo'
  password.value = 'demo123456'
  remember.value = true
  doAuth('login', 'demo', 'demo123456')
}

function enterOfflineDemo() {
  error.value = ''
  localStorage.setItem('pw_mock', '1')
  auth.save(
    {
      access_token: 'mock-offline',
      user: { id: 0, username: '离线演示', role: 'demo', created_ts_ms: Date.now() }
    },
    true
  )
  router.replace({ name: 'console' })
}
</script>

<template>
  <div class="login-screen">
    <div class="login-layout">
      <div class="login-aside">
        <div class="login-scene" aria-hidden="true">
          <svg class="login-window" viewBox="0 0 260 320" fill="none" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <linearGradient id="lwSky" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stop-color="#DCECFB" />
                <stop offset="1" stop-color="#F5FAFE" />
              </linearGradient>
              <linearGradient id="lwBeam" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stop-color="#FFFFFF" stop-opacity=".9" />
                <stop offset="1" stop-color="#FFFFFF" stop-opacity="0" />
              </linearGradient>
              <clipPath id="lwClip"><path d="M26 282V132a104 104 0 0 1 208 0v150Z" /></clipPath>
            </defs>
            <g clip-path="url(#lwClip)">
              <path d="M26 282V132a104 104 0 0 1 208 0v150Z" fill="url(#lwSky)" />
              <circle class="lw-sun" cx="176" cy="96" r="24" fill="#FFFFFF" fill-opacity=".92" />
              <path class="lw-beam" d="M96 28h88L126 282H42Z" fill="url(#lwBeam)" />
              <path d="M26 246h42v-22h30v22h34v-32h38v32h64v36H26Z" fill="#E4EEF8" />
              <path
                d="M62 74c8-7 18-7 26 0 7-5 15-5 22 0"
                stroke="#FFFFFF"
                stroke-width="3"
                stroke-linecap="round"
                opacity=".75"
              />
              <path d="M130 28v254M26 178h208" stroke="#CFDCEB" stroke-width="1.2" />
            </g>
            <path d="M26 282V132a104 104 0 0 1 208 0v150Z" stroke="#B5CBE0" stroke-width="1.6" />
            <rect x="14" y="282" width="232" height="9" rx="4.5" fill="#DCE8F3" />
            <path d="M14 292h232" stroke="#C6D8E9" stroke-width="1" />
            <path d="M56 282l3-19h24l3 19Z" fill="#CFE0EF" />
            <path
              d="M71 263c-2-14-11-20-16-25 12 0 19 7 19 19M71 263c3-13 11-18 17-21-2 12-8 18-17 21"
              fill="#A8D3C6"
            />
            <path
              class="lw-tail"
              d="M204 278c15-3 22-16 13-27"
              stroke="#7D9CB8"
              stroke-width="3"
              stroke-linecap="round"
            />
            <path d="M170 282c0-23 10-38 25-38s25 15 25 38Z" fill="#FFFFFF" stroke="#7D9CB8" stroke-width="1.5" />
            <circle cx="195" cy="238" r="16" fill="#FFFFFF" stroke="#7D9CB8" stroke-width="1.5" />
            <path
              d="M182 227l-2-13 11 7m17 6 2-13-11 7"
              fill="#FFFFFF"
              stroke="#7D9CB8"
              stroke-width="1.5"
              stroke-linejoin="round"
            />
            <path d="M189 238h.01M201 238h.01" stroke="#5A7086" stroke-width="2" stroke-linecap="round" />
            <path d="M193 244c1.2 1.2 2.8 1.2 4 0" stroke="#5A7086" stroke-width="1.2" stroke-linecap="round" />
          </svg>
          <div class="login-day">
            <div class="login-day-row">
              <i class="login-day-dot"></i><span class="num">07:30</span><span>出粮</span>
            </div>
            <div class="login-day-row">
              <i class="login-day-dot"></i><span class="num">11:40</span><span>睡眠</span>
            </div>
            <div class="login-day-row">
              <i class="login-day-dot"></i><span class="num">18:30</span><span>晚餐</span>
            </div>
          </div>
        </div>
      </div>

      <div class="login-panel">
        <div class="login-card">
          <h2>{{ mode === 'register' ? '注册新账号' : '登录' }}</h2>
          <p class="login-sub">
            {{ mode === 'register' ? '注册后自动登录，可配置自己的摄像头与传感器节点' : '登录后进入居家监测管理端' }}
          </p>
          <div class="login-mode-tabs" role="tablist" aria-label="登录或注册">
            <button type="button" class="login-mode-tab" :class="{ on: mode === 'login' }" @click="switchMode('login')">
              登录
            </button>
            <button
              type="button"
              class="login-mode-tab"
              :class="{ on: mode === 'register' }"
              @click="switchMode('register')"
            >
              注册
            </button>
          </div>
          <form novalidate @submit.prevent="submit">
            <div class="login-field">
              <label for="loginAccount">{{ mode === 'register' ? '账号' : '手机号 / 邮箱 / 账号' }}</label>
              <input
                id="loginAccount"
                v-model="account"
                type="text"
                :placeholder="mode === 'register' ? '2–32 位，字母/数字/中文' : 'demo 或你的账号'"
                autocomplete="username"
                spellcheck="false"
              />
            </div>
            <div class="login-field">
              <label for="loginPassword">密码</label>
              <input
                id="loginPassword"
                v-model="password"
                type="password"
                :placeholder="mode === 'register' ? '至少 6 位' : '至少 6 位'"
                :autocomplete="mode === 'register' ? 'new-password' : 'current-password'"
              />
            </div>
            <div v-if="mode === 'register'" class="login-field">
              <label for="loginConfirm">确认密码</label>
              <input
                id="loginConfirm"
                v-model="confirmPassword"
                type="password"
                placeholder="再输入一次密码"
                autocomplete="new-password"
              />
            </div>
            <label class="login-remember"><input v-model="remember" type="checkbox" /> 记住我</label>
            <p v-if="error" class="login-error">{{ error }}</p>
            <button class="login-submit" type="submit" :disabled="loading">
              {{
                loading ? (mode === 'register' ? '注册中…' : '登录中…') : mode === 'register' ? '注册并登录' : '登录'
              }}
            </button>
          </form>
          <button class="login-demo" type="button" @click="loginDemo">用演示账号直接进入 →</button>
          <button class="login-demo login-demo-offline" type="button" @click="enterOfflineDemo">
            离线演示模式（MOCK，内置样例，只读）
          </button>
          <p class="login-hint">当前演示环境账号为 <code>demo</code>，密码 <code>demo123456</code></p>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.login-screen {
  position: fixed;
  inset: 0;
  background: var(--bg);
  display: grid;
  place-items: center;
  padding: 28px;
}

.login-layout {
  width: 100%;
  max-width: 1020px;
  min-height: 540px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 16px;
  overflow: hidden;
  box-shadow: 0 12px 40px rgba(27, 43, 61, 0.06);
}

.login-aside {
  position: relative;
  overflow: hidden;
  background: #f4f9fd;
  border-right: 1px solid var(--line);
  padding: 36px 34px 30px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}

.login-aside::before {
  content: '';
  position: absolute;
  inset: 0;
  background: radial-gradient(
    circle at 58% 42%,
    rgba(255, 255, 255, 0.95) 0%,
    rgba(228, 241, 252, 0.35) 48%,
    transparent 76%
  );
  pointer-events: none;
}

.login-scene {
  position: relative;
  z-index: 1;
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 26px;
  padding: 20px 0;
}

.login-window {
  width: min(300px, 62%);
  height: auto;
  flex: 0 1 300px;
}

.lw-sun {
  animation: sunDrift 9s ease-in-out infinite;
}

.lw-beam {
  animation: beamBreathe 9s ease-in-out infinite;
}

.lw-tail {
  transform-origin: 204px 278px;
  animation: tailSway 4s ease-in-out infinite;
}

@keyframes sunDrift {
  0%,
  100% {
    transform: translate(0, 0);
  }
  50% {
    transform: translate(-30px, 18px);
  }
}

@keyframes beamBreathe {
  0%,
  100% {
    opacity: 0.65;
  }
  50% {
    opacity: 1;
  }
}

@keyframes tailSway {
  0%,
  100% {
    transform: rotate(0deg);
  }
  50% {
    transform: rotate(-7deg);
  }
}

.login-day {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 46px;
  padding-left: 24px;
}

.login-day::before {
  content: '';
  position: absolute;
  left: 7px;
  top: 12px;
  bottom: 12px;
  width: 1px;
  background: var(--line-strong);
}

.login-day-row {
  display: flex;
  align-items: center;
  gap: 11px;
  font-size: 14px;
  color: var(--ink-3);
  position: relative;
}

.login-day-row .num {
  font-size: 17px;
  color: var(--ink-2);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

.login-day-row > span:last-child {
  writing-mode: vertical-rl;
  letter-spacing: 0.22em;
  font-size: 13px;
}

.login-day-dot {
  position: absolute;
  left: -21px;
  top: 50%;
  transform: translateY(-50%);
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--line-strong);
  border: 2px solid #f4f9fd;
}

.login-day-row:nth-child(2) .login-day-dot {
  animation: dotCycle 2.8s ease-in-out infinite;
}

@keyframes dotCycle {
  0%,
  100% {
    background: var(--line-strong);
    box-shadow: none;
  }
  50% {
    background: var(--orange);
    box-shadow: 0 0 0 4px rgba(43, 130, 201, 0.16);
  }
}

.login-panel {
  display: grid;
  place-items: center;
  padding: 40px;
}

.login-card {
  width: 100%;
  max-width: 320px;
}

.login-card h2 {
  margin: 0 0 4px;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: 0.01em;
}

.login-sub {
  margin: 0 0 18px;
  font-size: 12px;
  color: var(--ink-3);
}

.login-mode-tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 18px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface-soft);
}

.login-mode-tab {
  flex: 1;
  padding: 7px 10px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-3);
  transition: 0.16s;
}

.login-mode-tab.on {
  background: #fff;
  color: var(--ink);
  box-shadow: 0 1px 4px rgba(27, 43, 61, 0.08);
}

.login-field {
  margin-bottom: 16px;
}

.login-field label {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-2);
  margin-bottom: 6px;
}

.login-field input {
  width: 100%;
  border: 1px solid var(--line-strong);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--surface-soft);
  outline: none;
  font-size: 13px;
  transition: 0.16s;
}

.login-field input:focus {
  border-color: var(--orange);
  background: #fff;
}

.login-remember {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  color: var(--ink-2);
  margin-bottom: 18px;
  cursor: pointer;
}

.login-remember input {
  accent-color: var(--orange);
}

.login-error {
  margin: -6px 0 14px;
  font-size: 12px;
  color: var(--rose);
}

.login-submit {
  width: 100%;
  padding: 11px;
  border-radius: 8px;
  background: var(--orange);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.04em;
  transition: 0.16s;
}

.login-submit:hover {
  background: var(--orange-deep);
}

.login-submit:disabled {
  opacity: 0.62;
  cursor: default;
}

.login-demo {
  display: block;
  margin: 18px auto 0;
  font-size: 12px;
  color: var(--orange-deep);
  font-weight: 600;
}

.login-demo:hover {
  text-decoration: underline;
}

.login-demo-offline {
  margin-top: 10px;
  color: var(--ink-3);
  font-weight: 500;
}

.login-hint {
  margin: 14px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--ink-3);
  text-align: center;
}

.login-hint code {
  font-family: inherit;
  color: var(--ink-2);
}

@media (max-width: 860px) {
  .login-screen {
    padding: 18px;
    align-items: start;
    overflow: auto;
  }

  .login-layout {
    grid-template-columns: 1fr;
    min-height: 0;
    max-width: 420px;
    margin: 24px auto;
  }

  .login-aside {
    display: none;
  }

  .login-panel {
    padding: 30px 26px 26px;
  }
}
</style>
