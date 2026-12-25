<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { api, auth } from '../api/client'

const router = useRouter()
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
    const payload = await api.login(username.value.trim(), password.value)
    auth.save(payload)
    router.replace({ name: 'console' })
  } catch (err) {
    if (err.name === 'NetworkError') {
      error.value = '连不上后台（127.0.0.1:8000），确认服务已启动'
    } else if (err.name === 'AuthError') {
      error.value = '用户名或密码不正确'
    } else {
      error.value = err.message || '登录失败，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-panel">
      <aside class="login-aside">
        <div class="aside-brand">PurrWatch</div>
        <p class="aside-name">多宠物居家智能监测与远程管理</p>

        <svg class="aside-cat" viewBox="0 0 200 150" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
          <ellipse cx="100" cy="132" rx="62" ry="9" fill="rgba(10,45,80,.22)" />
          <path
            d="M56 128c-14 0-22-8-22-19 0-13 10-22 26-22h78c16 0 26 9 26 22 0 11-8 19-22 19Z"
            fill="rgba(255,255,255,.94)"
          />
          <path d="M100 87c-17 0-30 11-30 26h60c0-15-13-26-30-26Z" fill="#fff" />
          <path d="M74 92c-6-9-14-14-22-15 2 9 5 15 10 19Z" fill="rgba(255,255,255,.85)" />
          <path d="M126 92c6-9 14-14 22-15-2 9-5 15-10 19Z" fill="rgba(255,255,255,.85)" />
          <path d="M62 74 56 52c-.4-4 4-6 7-3l13 12Z" fill="#fff" />
          <path d="M138 74l6-22c.4-4-4-6-7-3l-13 12Z" fill="#fff" />
          <path d="m63 66-2-11 8 6Z" fill="#F6C0B6" />
          <path d="m137 66 2-11-8 6Z" fill="#F6C0B6" />
          <ellipse cx="100" cy="80" rx="38" ry="33" fill="#fff" />
          <path d="M74 56c2-9 10-14 18-15-3 8-9 12-18 15Z" fill="#F0A35E" opacity=".9" />
          <path d="M126 56c-2-9-10-14-18-15 3 8 9 12 18 15Z" fill="#F0A35E" opacity=".9" />
          <ellipse cx="86" cy="78" rx="4.6" ry="5.8" fill="#3D4F60" />
          <ellipse cx="114" cy="78" rx="4.6" ry="5.8" fill="#3D4F60" />
          <circle cx="87.6" cy="76" r="1.6" fill="#fff" />
          <circle cx="115.6" cy="76" r="1.6" fill="#fff" />
          <path d="M96 89h8l-4 4Z" fill="#E89296" />
          <path
            d="M100 93v2m0 0c-2 3-5 3-7 1m7-1c2 3 5 3 7 1"
            stroke="#8FA3B8"
            stroke-width="1.5"
            fill="none"
            stroke-linecap="round"
          />
          <g stroke="#C9DCEE" stroke-width="1.4" stroke-linecap="round">
            <path d="M70 86 50 82M70 92 50 94M130 86l20-4M130 92l20 2" />
          </g>
        </svg>

        <ul class="aside-list">
          <li>传感器数据每 10 秒同步一次</li>
          <li>只识别猫，不做个体身份识别</li>
          <li>事件保存 7 天，异常片段单独留</li>
        </ul>
      </aside>

      <form class="login-main" @submit.prevent="submit">
        <h1 class="login-title">登录管理端</h1>
        <p class="login-desc">手机连 2.4GHz 热点后用浏览器访问同一个页面即可。</p>

        <label class="login-field">
          <span>用户名</span>
          <input v-model="username" autocomplete="username" spellcheck="false" />
        </label>
        <label class="login-field">
          <span>密码</span>
          <input v-model="password" type="password" autocomplete="current-password" />
        </label>

        <p v-if="error" class="login-msg err">{{ error }}</p>

        <button class="login-submit" type="submit" :disabled="loading">
          {{ loading ? '登录中…' : '登录' }}
        </button>

        <p class="login-foot">
          演示账号 <code>demo</code> / <code>demo123456</code>。登录会向 <code>127.0.0.1:8000</code> 换取
          token，之后所有请求都带这个 token。
        </p>
      </form>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px 24px;
  background: var(--surface-soft);
}

.login-panel {
  display: grid;
  grid-template-columns: 340px 400px;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 22px;
  overflow: hidden;
  box-shadow: 0 24px 60px rgba(24, 58, 92, 0.09);
}

.login-aside {
  position: relative;
  padding: 34px 30px 28px;
  background: linear-gradient(158deg, #1f5c92 0%, #2b82c9 62%, #3e97d6 100%);
  color: #fff;
  display: flex;
  flex-direction: column;
}

.login-aside::after {
  content: '';
  position: absolute;
  inset: 0;
  background-image:
    radial-gradient(circle at 82% 12%, rgba(255, 255, 255, 0.2) 0, transparent 42%),
    linear-gradient(to right, rgba(255, 255, 255, 0.1) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255, 255, 255, 0.1) 1px, transparent 1px);
  background-size:
    auto,
    34px 34px,
    34px 34px;
  pointer-events: none;
}

.login-aside > * {
  position: relative;
  z-index: 1;
}

.aside-brand {
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 0.4px;
}

.aside-name {
  margin: 6px 0 0;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.78);
}

.aside-cat {
  margin: 26px auto 18px;
  width: 168px;
  opacity: 0.96;
}

.aside-list {
  list-style: none;
  margin: auto 0 0;
  padding: 0;
  font-size: 12px;
  line-height: 1.9;
  color: rgba(255, 255, 255, 0.88);
}

.aside-list li {
  position: relative;
  padding-left: 14px;
}

.aside-list li::before {
  content: '';
  position: absolute;
  left: 0;
  top: 9px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.6);
}

.login-main {
  padding: 38px 38px 30px;
}

.login-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: var(--ink);
}

.login-desc {
  margin: 6px 0 26px;
  font-size: 12px;
  color: var(--ink-3);
}

.login-field {
  display: block;
  margin-bottom: 15px;
}

.login-field span {
  display: block;
  font-size: 12px;
  color: var(--ink-2);
  margin-bottom: 6px;
}

.login-field input {
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: #fff;
  font-size: 13px;
  transition: 0.16s;
}

.login-field input:focus {
  outline: none;
  border-color: var(--orange);
  box-shadow: 0 0 0 3px var(--orange-soft);
}

.login-msg {
  margin: 0 0 12px;
  padding: 7px 10px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}

.login-msg.err {
  background: var(--rose-soft);
  color: #a63f4e;
}

.login-submit {
  width: 100%;
  height: 42px;
  border: 0;
  border-radius: 10px;
  background: var(--orange);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.5px;
  cursor: pointer;
  transition: 0.16s;
}

.login-submit:hover {
  background: var(--orange-deep);
}

.login-submit:disabled {
  opacity: 0.62;
  cursor: default;
}

.login-foot {
  margin: 20px 0 0;
  font-size: 11px;
  line-height: 1.75;
  color: var(--ink-3);
  border-top: 1px solid var(--line);
  padding-top: 14px;
}

.login-foot code {
  font-family: inherit;
  color: var(--ink-2);
  background: var(--surface-soft);
  border-radius: 4px;
  padding: 1px 5px;
}

@media (max-width: 820px) {
  .login-panel {
    grid-template-columns: 1fr;
    width: 100%;
    max-width: 400px;
  }

  .login-aside {
    padding: 24px 24px 20px;
  }

  .aside-cat {
    display: none;
  }

  .aside-list {
    margin-top: 16px;
  }

  .login-main {
    padding: 26px 24px 22px;
  }
}
</style>
