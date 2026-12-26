import { clearSession, getToken } from './session.js'

export const DATA_SOURCE = 'REAL'

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'ERROR', detail = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.detail = detail
  }
}

function getErrorDetail(body, status) {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = body.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => item?.msg || item?.message || JSON.stringify(item))
        .filter(Boolean)
        .join('；')
    }
    if (detail != null) return JSON.stringify(detail)
  }
  if (typeof body === 'string' && body.trim()) return body.trim()
  return `HTTP ${status}`
}

function notifyUnauthorized() {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent('purrwatch:unauthorized'))
  }
}

export async function request(path, options = {}) {
  const { auth = true, signal, headers: rawHeaders, ...fetchOptions } = options
  const headers = new Headers(rawHeaders || {})
  if (auth) {
    const token = getToken()
    if (token) headers.set('Authorization', `Bearer ${token}`)
  }

  let response
  try {
    response = await fetch(path, { ...fetchOptions, headers, signal })
  } catch (error) {
    if (error?.name === 'AbortError') throw error
    throw new ApiError('网络异常，无法连接后端服务', { status: 0, code: 'NETWORK' })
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

  if (!response.ok) {
    const detail = body && typeof body === 'object' ? body.detail : body
    const message = getErrorDetail(body, response.status)
    if (response.status === 401 && auth) {
      clearSession()
      notifyUnauthorized()
    }
    throw new ApiError(message, { status: response.status, code: `HTTP_${response.status}`, detail })
  }

  return body
}

function jsonRequest(path, method, payload, options = {}) {
  return request(path, {
    ...options,
    method,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    body: JSON.stringify(payload)
  })
}

function buildQuery(params) {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, value)
  })
  const value = query.toString()
  return value ? `?${value}` : ''
}

function requireNodeId(nodeId) {
  if (typeof nodeId !== 'string' || !nodeId.trim()) {
    throw new ApiError('缺少节点 ID，无法查询节点数据', { status: 0, code: 'VALIDATION' })
  }
  return nodeId.trim()
}

export const api = {
  dataSource: DATA_SOURCE,
  login: (payload) => jsonRequest('/api/auth/login', 'POST', payload, { auth: false }),
  getMe: (options = {}) => request('/api/auth/me', options),
  getSensorNodes: (options = {}) => request('/api/sensor-nodes', options),
  getLatestTelemetry: async (nodeId, options = {}) =>
    request(`/api/telemetry/latest${buildQuery({ node_id: requireNodeId(nodeId) })}`, options),
  getTelemetrySeries: async (nodeId, hours = 24, options = {}) =>
    request(`/api/telemetry/series${buildQuery({ node_id: requireNodeId(nodeId), hours })}`, options),
  getCameras: (options = {}) => request('/api/cameras', options),
  getCats: (options = {}) => request('/api/cats', options),
  createCat: (payload) => jsonRequest('/api/cats', 'POST', payload),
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
    jsonRequest(`/api/devices/${deviceId}/commands`, 'POST', { command, params }),
  getCommands: (deviceId, options = {}) => request(`/api/devices/${deviceId}/commands`, options),
  getAlerts: (options = {}) => request('/api/alerts', options),
  markAlertRead: (alertId) => request(`/api/alerts/${alertId}/read`, { method: 'POST' })
}
