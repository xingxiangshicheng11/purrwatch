import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

class MemoryStorage {
  constructor() {
    this.values = new Map()
  }

  getItem(key) {
    return this.values.has(key) ? this.values.get(key) : null
  }

  setItem(key, value) {
    this.values.set(key, String(value))
  }

  removeItem(key) {
    this.values.delete(key)
  }

  clear() {
    this.values.clear()
  }
}

const storage = new MemoryStorage()
globalThis.localStorage = storage
const dispatchCalls = []
globalThis.window = {
  dispatchEvent: (event) => {
    dispatchCalls.push(event)
    return true
  }
}
if (typeof globalThis.CustomEvent === 'undefined') {
  globalThis.CustomEvent = class CustomEvent {
    constructor(type, init = {}) {
      this.type = type
      this.detail = init.detail
    }
  }
}

const { api, ApiError } = await import('../src/api/client.js')
const { clearSession, getToken, session, setSession } = await import('../src/api/session.js')

function resetAuth() {
  clearSession()
  storage.clear()
  dispatchCalls.length = 0
}

function mockFetch(handler) {
  globalThis.fetch = async (url, options = {}) => {
    const response = await handler(String(url), options)
    if (response instanceof Response) return response
    return new Response(JSON.stringify(response.body ?? response), {
      status: response.status ?? 200,
      headers: { 'Content-Type': 'application/json' }
    })
  }
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' }
  })
}

test('登录成功保存 Token 和用户信息，登录请求不附带旧 Token', async () => {
  resetAuth()
  setSession('old-token', { username: 'old' })
  let captured = null
  mockFetch(async (url, options) => {
    captured = { url, options }
    return {
      access_token: 'new-token',
      token_type: 'bearer',
      user: { id: 1, username: 'demo', role: 'user' }
    }
  })

  const result = await api.login({ username: 'demo', password: 'secret' })
  assert.equal(captured.url, '/api/auth/login')
  assert.equal(captured.options.method, 'POST')
  assert.equal(captured.options.headers.get('Authorization'), null)
  assert.deepEqual(JSON.parse(captured.options.body), { username: 'demo', password: 'secret' })

  setSession(result.access_token, result.user)
  assert.equal(getToken(), 'new-token')
  assert.equal(session.user.username, 'demo')
  assert.equal(storage.getItem('purrwatch_access_token'), 'new-token')
  assert.match(storage.getItem('purrwatch_user'), /demo/)
})

test('登录失败返回 401 认证错误且不写入登录状态', async () => {
  resetAuth()
  mockFetch(() => jsonResponse({ detail: 'invalid username or password' }, 401))
  await assert.rejects(
    () => api.login({ username: 'demo', password: 'wrong' }),
    (error) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.status, 401)
      assert.equal(error.code, 'HTTP_401')
      assert.equal(error.message, 'invalid username or password')
      return true
    }
  )
  assert.equal(getToken(), '')
})

test('API 请求自动注入 Authorization Bearer Token', async () => {
  resetAuth()
  setSession('token-123', { id: 1, username: 'demo' })
  let authHeader = null
  mockFetch(async (_url, options) => {
    authHeader = options.headers.get('Authorization')
    return [{ node_id: 'env-01', online: true }]
  })
  const nodes = await api.getSensorNodes()
  assert.equal(authHeader, 'Bearer token-123')
  assert.equal(nodes[0].node_id, 'env-01')
})

test('401 会清理 Token 并触发全局未授权事件，不会回退 Mock', async () => {
  resetAuth()
  setSession('expired-token', { id: 1, username: 'demo' })
  mockFetch(() => jsonResponse({ detail: 'invalid or expired token' }, 401))
  await assert.rejects(
    () => api.getAlerts(),
    (error) => {
      assert.equal(error.status, 401)
      assert.equal(error.message, 'invalid or expired token')
      return true
    }
  )
  assert.equal(getToken(), '')
  assert.equal(session.user, null)
  assert.equal(storage.getItem('purrwatch_access_token'), null)
  assert.equal(dispatchCalls.length, 1)
  assert.equal(dispatchCalls[0].type, 'purrwatch:unauthorized')
})

test('403/404/500 与网络错误均明确失败，不返回 Mock 数据', async () => {
  resetAuth()
  setSession('valid-token', { id: 1, username: 'demo' })

  for (const status of [403, 404, 500]) {
    mockFetch(() => jsonResponse({ detail: `failure-${status}` }, status))
    await assert.rejects(
      () => api.getCameras(),
      (error) => error.status === status && error.message === `failure-${status}`
    )
  }

  globalThis.fetch = async () => {
    throw new TypeError('network down')
  }
  await assert.rejects(
    () => api.getSensorNodes(),
    (error) => error.status === 0 && error.code === 'NETWORK' && error.message.includes('网络异常')
  )
})

test('Mock fallback 已从 API 客户端移除', async () => {
  const source = await readFile(new URL('../src/api/client.js', import.meta.url), 'utf8')
  assert.equal(source.includes('getWithFallback'), false)
  assert.equal(source.includes('../mock/data'), false)
  const apiSource = await readFile(new URL('../src/api/client.js', import.meta.url), 'utf8')
  assert.equal(typeof api.getSensorNodes, 'function')
  assert.equal(api.dataSource, 'REAL')
  assert.equal(apiSource.includes('dataSource: DATA_SOURCE'), true)
})

test('空数组响应按真实空结果返回', async () => {
  resetAuth()
  setSession('token-empty', { id: 1, username: 'demo' })
  mockFetch(() => [])
  const nodes = await api.getSensorNodes()
  const series = await api.getTelemetrySeries('env-01', 24)
  assert.deepEqual(nodes, [])
  assert.deepEqual(series, [])
})

test('历史数据查询必须携带 node_id 与 hours', async () => {
  resetAuth()
  setSession('token-series', { id: 1, username: 'demo' })
  const urls = []
  mockFetch(async (url) => {
    urls.push(url)
    return []
  })

  await api.getTelemetrySeries('smoke-01', 24)
  assert.equal(urls[0], '/api/telemetry/series?node_id=smoke-01&hours=24')

  await api.getLatestTelemetry('pir-01')
  assert.equal(urls[1], '/api/telemetry/latest?node_id=pir-01')

  await assert.rejects(
    () => api.getLatestTelemetry(''),
    (error) => error.code === 'VALIDATION' && error.message.includes('缺少节点 ID')
  )
})

test('页面刷新后 session 可从 localStorage 恢复 Token', async () => {
  storage.clear()
  storage.setItem('purrwatch_access_token', 'restored-token')
  storage.setItem('purrwatch_user', JSON.stringify({ id: 1, username: 'demo' }))
  const restored = await import(`../src/api/session.js?restore=${Date.now()}`)
  assert.equal(restored.session.token, 'restored-token')
  assert.equal(restored.session.user.username, 'demo')
  restored.clearSession()
  assert.equal(storage.getItem('purrwatch_access_token'), null)
})
