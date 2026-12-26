import { reactive } from 'vue'

import * as mock from '../mock/data'

const TOKEN_KEY = 'pw_token'
const USER_KEY = 'pw_user'
const LOGIN_AT_KEY = 'pw_login_at'

const clone = (value) => JSON.parse(JSON.stringify(value))

/** 401：未登录或 token 过期，必须跳登录页，不能回退 Mock */
export class AuthError extends Error {
  constructor(message = '登录已失效，请重新登录') {
    super(message)
    this.name = 'AuthError'
  }
}

/** 连不上后台（没启动 / 网络断），演示时可以回退 Mock */
export class NetworkError extends Error {
  constructor(message = '后台未启动或网络不可达') {
    super(message)
    this.name = 'NetworkError'
  }
}

function readStored(key) {
  return localStorage.getItem(key) || sessionStorage.getItem(key) || ''
}

function readUser() {
  try {
    return JSON.parse(readStored(USER_KEY) || 'null')
  } catch {
    return null
  }
}

// 响应式会话，登录/退出后顶栏能立刻更新
const session = reactive({
  token: readStored(TOKEN_KEY),
  user: readUser()
})

export const auth = {
  get token() {
    return session.token
  },
  get user() {
    return session.user
  },
  get loggedIn() {
    return Boolean(session.token)
  },
  save(payload, persist = true) {
    session.token = payload.access_token || ''
    session.user = payload.user || null
    const store = persist ? localStorage : sessionStorage
    const other = persist ? sessionStorage : localStorage
    store.setItem(TOKEN_KEY, session.token)
    store.setItem(USER_KEY, JSON.stringify(session.user))
    store.setItem(LOGIN_AT_KEY, String(Date.now()))
    other.removeItem(TOKEN_KEY)
    other.removeItem(USER_KEY)
    other.removeItem(LOGIN_AT_KEY)
    if (session.token === 'mock-offline') {
      localStorage.setItem('pw_mock', '1')
      sessionStorage.removeItem('pw_mock')
    } else {
      localStorage.removeItem('pw_mock')
      sessionStorage.removeItem('pw_mock')
    }
  },
  /** 最近一次登录时间（毫秒） */
  get loginAt() {
    return Number(readStored(LOGIN_AT_KEY)) || 0
  },
  clear() {
    session.token = ''
    session.user = null
    for (const store of [localStorage, sessionStorage]) {
      store.removeItem(TOKEN_KEY)
      store.removeItem(USER_KEY)
      store.removeItem(LOGIN_AT_KEY)
      store.removeItem('pw_mock')
    }
  }
}

let onUnauthorized = null
/** 由 main.js 注入：收到 401 时跳登录页 */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

async function request(path, options = {}) {
  const { skipAuth = false, ...rest } = options
  const headers = { ...(rest.headers || {}) }
  if (!skipAuth && auth.token) headers.Authorization = `Bearer ${auth.token}`

  let response
  try {
    response = await fetch(path, { ...rest, headers })
  } catch {
    throw new NetworkError()
  }

  if (response.status === 401) {
    auth.clear()
    if (onUnauthorized) onUnauthorized()
    throw new AuthError()
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail || detail
    } catch {
      // 保留默认提示
    }
    throw new Error(detail)
  }

  if (response.status === 204) return null
  return response.json()
}

/**
 * 只有「连不上后台」才回退 Mock；401 与业务错误一律抛给页面，
 * 否则真实接口出错会被 Mock 掩盖（演示看着正常、其实一条真数据都没有）。
 */
async function getWithFallback(path, mockKey) {
  try {
    return await request(path)
  } catch (error) {
    if (error instanceof NetworkError) return clone(mock[mockKey])
    throw error
  }
}

const jsonPost = (path, body) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body)
})

export const api = {
  // ---- 认证 ----
  login: (username, password) =>
    request('/api/auth/login', { ...jsonPost('/api/auth/login', { username, password }), skipAuth: true }),
  register: (username, password) =>
    request('/api/auth/register', { ...jsonPost('/api/auth/register', { username, password }), skipAuth: true }),
  me: () => request('/api/auth/me'),

  // ---- 业务 ----
  getCameras: () => getWithFallback('/api/cameras', 'cameras'),
  getCats: () => getWithFallback('/api/cats', 'cats'),
  createCat: (payload) => request('/api/cats', jsonPost('/api/cats', payload)),
  getEvents: (params = {}) => {
    const query = new URLSearchParams()
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') query.set(key, value)
    })
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return getWithFallback(`/api/events${suffix}`, 'events')
  },
  getLatestTelemetry: () => getWithFallback('/api/telemetry/latest', 'latestTelemetry'),
  getTelemetrySeries: () => getWithFallback('/api/telemetry/series?hours=24', 'telemetrySeries'),
  getRecordings: (cameraId, date) => {
    const query = new URLSearchParams()
    if (cameraId) query.set('camera_id', cameraId)
    if (date) query.set('date', date)
    return getWithFallback(`/api/recordings?${query.toString()}`, 'recordings')
  },
  getDevices: () => getWithFallback('/api/devices', 'devices'),
  getAutoRules: () => getWithFallback('/api/auto-rules', 'autoRules'),
  updateAuthorization: (deviceId, authorized) =>
    request(`/api/devices/${deviceId}/authorization`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ authorized })
    }),
  sendCommand: (deviceId, command, params = {}) =>
    request(`/api/devices/${deviceId}/commands`, jsonPost(`/api/devices/${deviceId}/commands`, { command, params })),
  getCommands: (deviceId) => getWithFallback(`/api/devices/${deviceId}/commands`, 'commands'),
  getAlerts: () => getWithFallback('/api/alerts', 'alerts'),
  markAlertRead: (alertId) => request(`/api/alerts/${alertId}/read`, { method: 'POST' })
}
