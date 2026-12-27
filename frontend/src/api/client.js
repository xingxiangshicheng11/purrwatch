import { reactive } from 'vue'

export const DATA_SOURCE = 'REAL'

const TOKEN_KEY = 'pw_token'
const USER_KEY = 'pw_user'
const LOGIN_AT_KEY = 'pw_login_at'
const LOGIN_KEY = 'pw_login'
const LEGACY_TOKEN_KEY = 'purrwatch_access_token'
const LEGACY_USER_KEY = 'purrwatch_user'

/** 401：未登录或 token 过期，必须跳登录页；禁止回退 Mock。 */
export class AuthError extends Error {
  constructor(message = '登录已失效，请重新登录') {
    super(message)
    this.name = 'AuthError'
    this.status = 401
  }
}

/** 网络不可达：向上抛出给页面显示错误/离线状态；禁止静默回退 Mock。 */
export class NetworkError extends Error {
  constructor(message = '网络异常，无法连接后端服务') {
    super(message)
    this.name = 'NetworkError'
    this.status = 0
  }
}

function readStored(key) {
  return localStorage.getItem(key) || sessionStorage.getItem(key) || ''
}

function readJson(key) {
  try {
    return JSON.parse(readStored(key) || 'null')
  } catch {
    return null
  }
}

function migrateLegacyAuth() {
  const token = readStored(TOKEN_KEY)
  if (token) return token
  const legacy = readStored(LEGACY_TOKEN_KEY)
  if (!legacy) return ''
  try {
    localStorage.setItem(TOKEN_KEY, legacy)
    localStorage.removeItem(LEGACY_TOKEN_KEY)
    const legacyUser = readStored(LEGACY_USER_KEY)
    if (legacyUser) {
      localStorage.setItem(USER_KEY, legacyUser)
      localStorage.removeItem(LEGACY_USER_KEY)
    }
  } catch {
    // 忽略浏览器存储异常，仍使用内存会话
  }
  return legacy
}

// 兼容 main 的 Token key（pw_token/pw_user）与 N6-C 旧 key，刷新后保持会话。
const session = reactive({
  token: migrateLegacyAuth(),
  user: readJson(USER_KEY)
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
    const token = payload.access_token || ''
    const user = payload.user || null
    session.token = token
    session.user = user
    const store = persist ? localStorage : sessionStorage
    const other = persist ? sessionStorage : localStorage
    const now = Date.now()
    store.setItem(TOKEN_KEY, token)
    store.setItem(USER_KEY, JSON.stringify(user))
    store.setItem(LOGIN_AT_KEY, String(now))
    store.setItem(LOGIN_KEY, JSON.stringify({ token, mode: token === 'mock-offline' ? 'mock' : 'api', at: now }))
    for (const key of [TOKEN_KEY, USER_KEY, LOGIN_AT_KEY, LOGIN_KEY]) other.removeItem(key)
    for (const key of [LEGACY_TOKEN_KEY, LEGACY_USER_KEY]) {
      localStorage.removeItem(key)
      sessionStorage.removeItem(key)
    }
    if (token === 'mock-offline') {
      localStorage.setItem('pw_mock', '1')
      sessionStorage.removeItem('pw_mock')
    } else {
      localStorage.removeItem('pw_mock')
      sessionStorage.removeItem('pw_mock')
    }
  },
  get loginAt() {
    return Number(readStored(LOGIN_AT_KEY)) || 0
  },
  clear() {
    session.token = ''
    session.user = null
    for (const store of [localStorage, sessionStorage]) {
      for (const key of [TOKEN_KEY, USER_KEY, LOGIN_AT_KEY, LOGIN_KEY, LEGACY_TOKEN_KEY, LEGACY_USER_KEY, 'pw_mock']) {
        store.removeItem(key)
      }
    }
  }
}

let onUnauthorized = null
/** 由 main.js 注入：收到 401 时清会话并回登录页。 */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

function buildQuery(params = {}) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, value)
  })
  const text = query.toString()
  return text ? `?${text}` : ''
}

function requireNodeId(nodeId) {
  if (typeof nodeId !== 'string' || !nodeId.trim()) {
    throw new Error('缺少节点 ID，无法查询节点数据')
  }
  return nodeId.trim()
}

async function request(path, options = {}) {
  const { skipAuth = false, signal, headers: rawHeaders, ...rest } = options
  const headers = new Headers(rawHeaders || {})
  if (!skipAuth && auth.token) headers.set('Authorization', `Bearer ${auth.token}`)

  let response
  try {
    response = await fetch(path, { ...rest, headers, signal })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new NetworkError()
  }

  const text = await response.text()
  let body = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = text
    }
  }

  if (response.status === 401) {
    auth.clear()
    if (onUnauthorized) onUnauthorized()
    throw new AuthError()
  }

  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    if (body && typeof body === 'object' && body.detail != null) {
      detail = Array.isArray(body.detail)
        ? body.detail.map((item) => item?.msg || item?.message || JSON.stringify(item)).join('；')
        : String(body.detail)
    } else if (typeof body === 'string' && body.trim()) {
      detail = body.trim()
    }
    const error = new Error(detail)
    error.status = response.status
    throw error
  }

  if (response.status === 204) return null
  return body
}

const jsonPost = (path, body) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body)
})

export const api = {
  dataSource: DATA_SOURCE,
  // ---- 认证 ----
  login: (username, password) => {
    const payload = username && typeof username === 'object' ? username : { username, password }
    return request('/api/auth/login', { ...jsonPost('/api/auth/login', payload), skipAuth: true })
  },
  register: (username, password) => {
    const payload = username && typeof username === 'object' ? username : { username, password }
    return request('/api/auth/register', {
      ...jsonPost('/api/auth/register', payload),
      skipAuth: true
    })
  },
  me: (options = {}) => request('/api/auth/me', options),

  // ---- 三节点真实数据（必须按 node_id 独立查询，禁止全局混用） ----
  getSensorNodes: (options = {}) => request('/api/sensor-nodes', options),
  getLatestTelemetry: async (nodeId, options = {}) =>
    request(`/api/telemetry/latest${buildQuery({ node_id: requireNodeId(nodeId) })}`, options),
  getTelemetrySeries: async (nodeId, hours = 24, options = {}) =>
    request(`/api/telemetry/series${buildQuery({ node_id: requireNodeId(nodeId), hours })}`, options),

  // ---- 业务 ----
  getCameras: (options = {}) => request('/api/cameras', options),
  getCats: (options = {}) => request('/api/cats', options),
  createCat: (payload) => request('/api/cats', jsonPost('/api/cats', payload)),
  getEvents: (params = {}, options = {}) => request(`/api/events${buildQuery(params)}`, options),
  getRecordings: (cameraId, date, options = {}) =>
    request(`/api/recordings${buildQuery({ camera_id: cameraId, date })}`, options),
  getDevices: (options = {}) => request('/api/devices', options),
  getAutoRules: (options = {}) => request('/api/auto-rules', options),
  updateAuthorization: (deviceId, authorized) =>
    request(`/api/devices/${deviceId}/authorization`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ authorized })
    }),
  sendCommand: (deviceId, command, params = {}) =>
    request(`/api/devices/${deviceId}/commands`, jsonPost(`/api/devices/${deviceId}/commands`, { command, params })),
  getCommands: (deviceId, options = {}) => request(`/api/devices/${deviceId}/commands`, options),
  getAlerts: (options = {}) => request('/api/alerts', options),
  markAlertRead: (alertId) => request(`/api/alerts/${alertId}/read`, { method: 'POST' })
}
