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

const localStorageStub = new MemoryStorage()
const sessionStorageStub = new MemoryStorage()
globalThis.localStorage = localStorageStub
globalThis.sessionStorage = sessionStorageStub
globalThis.window = {
  dispatchEvent: () => true
}

const { api, auth, setUnauthorizedHandler, AuthError, NetworkError } = await import(
  '../src/api/client.js'
)

let unauthorizedCalls = 0
setUnauthorizedHandler(() => {
  unauthorizedCalls += 1
})

function resetAuth() {
  auth.clear()
  localStorageStub.clear()
  sessionStorageStub.clear()
  unauthorizedCalls = 0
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

test('登录成功保存 main 兼容的 Token 会话（pw_token/pw_user/pw_login）', async () => {
  resetAuth()
  let captured = null
  mockFetch(async (url, options) => {
    captured = { url, options }
    return {
      access_token: 'new-token',
      token_type: 'bearer',
      user: { id: 1, username: 'demo', role: 'user' }
    }
  })

  const result = await api.login('demo', 'secret')
  assert.equal(captured.url, '/api/auth/login')
  assert.equal(captured.options.method, 'POST')
  assert.equal(captured.options.headers.get('Authorization'), null)
  assert.deepEqual(JSON.parse(captured.options.body), { username: 'demo', password: 'secret' })

  auth.save(result, true)
  assert.equal(auth.token, 'new-token')
  assert.equal(auth.user.username, 'demo')
  assert.equal(auth.loggedIn, true)
  assert.equal(localStorageStub.getItem('pw_token'), 'new-token')
  assert.match(localStorageStub.getItem('pw_user'), /demo/)
  assert.equal(JSON.parse(localStorageStub.getItem('pw_login')).mode, 'api')
  assert.equal(localStorageStub.getItem('purrwatch_access_token'), null)
})

test('登录失败返回 401 AuthError 且不写入登录状态', async () => {
  resetAuth()
  mockFetch(() => jsonResponse({ detail: 'invalid username or password' }, 401))
  await assert.rejects(
    () => api.login('demo', 'wrong'),
    (error) => {
      assert.ok(error instanceof AuthError)
      assert.equal(error.name, 'AuthError')
      assert.equal(error.status, 401)
      assert.equal(error.message, '登录已失效，请重新登录')
      return true
    }
  )
  assert.equal(auth.token, '')
})

test('API 请求自动注入 Authorization Bearer Token', async () => {
  resetAuth()
  auth.save({ access_token: 'token-123', user: { id: 1, username: 'demo' } }, true)
  let authHeader = null
  mockFetch(async (_url, options) => {
    authHeader = options.headers.get('Authorization')
    return [{ node_id: 'env-01', online: true }]
  })
  const nodes = await api.getSensorNodes()
  assert.equal(authHeader, 'Bearer token-123')
  assert.equal(nodes[0].node_id, 'env-01')
})

test('401 清理全部会话键并触发未授权处理，不会回退 Mock', async () => {
  resetAuth()
  auth.save({ access_token: 'expired-token', user: { id: 1, username: 'demo' } }, true)
  localStorageStub.setItem('pw_mock', '1')
  mockFetch(() => jsonResponse({ detail: 'invalid or expired token' }, 401))
  await assert.rejects(
    () => api.getAlerts(),
    (error) => {
      assert.ok(error instanceof AuthError)
      assert.equal(error.status, 401)
      return true
    }
  )
  assert.equal(auth.token, '')
  assert.equal(auth.user, null)
  assert.equal(localStorageStub.getItem('pw_token'), null)
  assert.equal(localStorageStub.getItem('pw_user'), null)
  assert.equal(localStorageStub.getItem('pw_login'), null)
  assert.equal(localStorageStub.getItem('pw_mock'), null)
  assert.equal(unauthorizedCalls, 1)
})

test('403/404/500 与网络错误均明确失败，不静默返回 Mock 数据', async () => {
  resetAuth()
  auth.save({ access_token: 'valid-token', user: { id: 1, username: 'demo' } }, true)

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
    (error) => error instanceof NetworkError && error.status === 0 && error.message.includes('网络异常')
  )
})

test('API 客户端已移除静默 Mock fallback 与 Mock 导入', async () => {
  const source = await readFile(new URL('../src/api/client.js', import.meta.url), 'utf8')
  assert.equal(source.includes('getWithFallback'), false)
  assert.equal(source.includes('../mock/data'), false)
  assert.equal(api.dataSource, 'REAL')
  assert.equal(typeof api.getSensorNodes, 'function')
})

test('空数组响应按真实空结果返回', async () => {
  resetAuth()
  auth.save({ access_token: 'token-empty', user: { id: 1, username: 'demo' } }, true)
  mockFetch(() => [])
  const nodes = await api.getSensorNodes()
  const series = await api.getTelemetrySeries('env-01', 24)
  assert.deepEqual(nodes, [])
  assert.deepEqual(series, [])
})

test('三节点接口必须携带 node_id 与 hours，禁止退化为全局查询', async () => {
  resetAuth()
  auth.save({ access_token: 'token-series', user: { id: 1, username: 'demo' } }, true)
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
    (error) => error.message.includes('缺少节点 ID')
  )
  await assert.rejects(
    () => api.getTelemetrySeries(null, 24),
    (error) => error.message.includes('缺少节点 ID')
  )
})

test('退出登录清空会话并恢复未登录状态', () => {
  resetAuth()
  auth.save({ access_token: 'logout-token', user: { id: 1, username: 'demo' } }, true)
  auth.clear()
  assert.equal(auth.loggedIn, false)
  assert.equal(auth.token, '')
  assert.equal(auth.user, null)
  assert.equal(localStorageStub.getItem('pw_token'), null)
  assert.equal(localStorageStub.getItem('pw_login'), null)
})

test('页面刷新后可恢复 main Token 会话，并兼容 N6-C 旧键迁移', async () => {
  localStorageStub.clear()
  sessionStorageStub.clear()
  localStorageStub.setItem('pw_token', 'restored-token')
  localStorageStub.setItem('pw_user', JSON.stringify({ id: 1, username: 'demo' }))
  localStorageStub.setItem('pw_login', JSON.stringify({ token: 'restored-token', mode: 'api' }))
  const restored = await import(`../src/api/client.js?restore=${Date.now()}`)
  assert.equal(restored.auth.token, 'restored-token')
  assert.equal(restored.auth.user.username, 'demo')
  restored.auth.clear()

  localStorageStub.setItem('purrwatch_access_token', 'legacy-token')
  localStorageStub.setItem('purrwatch_user', JSON.stringify({ id: 2, username: 'demo2' }))
  const migrated = await import(`../src/api/client.js?legacy=${Date.now()}`)
  assert.equal(migrated.auth.token, 'legacy-token')
  assert.equal(migrated.auth.user.username, 'demo2')
  assert.equal(localStorageStub.getItem('pw_token'), 'legacy-token')
  migrated.auth.clear()
})
