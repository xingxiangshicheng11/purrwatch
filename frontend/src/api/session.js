import { reactive } from 'vue'

const TOKEN_KEY = 'purrwatch_access_token'
const USER_KEY = 'purrwatch_user'

function getStorage() {
  if (typeof localStorage === 'undefined') return null
  return localStorage
}

function readUser() {
  const storage = getStorage()
  if (!storage) return null
  try {
    const raw = storage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readToken() {
  const storage = getStorage()
  return storage ? storage.getItem(TOKEN_KEY) || '' : ''
}

export const session = reactive({
  token: readToken(),
  user: readUser()
})

export function getToken() {
  return session.token
}

export function setSession(token, user) {
  session.token = token || ''
  session.user = user || null
  const storage = getStorage()
  if (!storage) return
  if (session.token) storage.setItem(TOKEN_KEY, session.token)
  else storage.removeItem(TOKEN_KEY)
  if (session.user) storage.setItem(USER_KEY, JSON.stringify(session.user))
  else storage.removeItem(USER_KEY)
}

export function setUser(user) {
  session.user = user || null
  const storage = getStorage()
  if (!storage) return
  if (session.user) storage.setItem(USER_KEY, JSON.stringify(session.user))
  else storage.removeItem(USER_KEY)
}

export function clearSession() {
  session.token = ''
  session.user = null
  const storage = getStorage()
  if (!storage) return
  storage.removeItem(TOKEN_KEY)
  storage.removeItem(USER_KEY)
}
