import * as mock from '../mock/data'

const clone = (value) => JSON.parse(JSON.stringify(value))

async function request(path, options = {}) {
  const response = await fetch(path, options)
  if (!response.ok) {
    let detail = `HTTP ${response.status}`
    try {
      const body = await response.json()
      detail = body.detail || detail
    } catch {
      return Promise.reject(new Error(detail))
    }
    throw new Error(detail)
  }
  return response.json()
}

async function getWithFallback(path, mockKey) {
  try {
    return await request(path)
  } catch {
    return clone(mock[mockKey])
  }
}

export const api = {
  getCameras: () => getWithFallback('/api/cameras', 'cameras'),
  getCats: () => getWithFallback('/api/cats', 'cats'),
  createCat: (payload) =>
    request('/api/cats', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    }),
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
    request(`/api/devices/${deviceId}/commands`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command, params })
    }),
  getCommands: (deviceId) => getWithFallback(`/api/devices/${deviceId}/commands`, 'commands'),
  getAlerts: () => getWithFallback('/api/alerts', 'alerts'),
  markAlertRead: (alertId) => request(`/api/alerts/${alertId}/read`, { method: 'POST' })
}
