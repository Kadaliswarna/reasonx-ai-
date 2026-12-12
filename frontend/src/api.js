const API = (import.meta.env.VITE_API_URL || '').trim().replace(/\/+$/, '')

let onUnauthorized = null
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn
}

export function getApiBase() {
  return API
}

export function getToken() {
  return sessionStorage.getItem('token') || localStorage.getItem('token') || ''
}

export function getStoredUser() {
  try {
    const raw = sessionStorage.getItem('user') || localStorage.getItem('user')
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function setAuthSession(token, user, remember = false) {
  sessionStorage.setItem('token', token)
  if (user) sessionStorage.setItem('user', JSON.stringify(user))
  if (remember) {
    localStorage.setItem('token', token)
    if (user) localStorage.setItem('user', JSON.stringify(user))
  } else {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
  }
}

export function updateStoredUser(user) {
  if (!user) return
  if (sessionStorage.getItem('token')) {
    sessionStorage.setItem('user', JSON.stringify(user))
  }
  if (localStorage.getItem('token')) {
    localStorage.setItem('user', JSON.stringify(user))
  }
}

export function clearAuthSession() {
  sessionStorage.removeItem('token')
  sessionStorage.removeItem('user')
  localStorage.removeItem('token')
  localStorage.removeItem('user')
}

const AUTH_PUBLIC_PATHS = [
  '/api/login',
  '/api/register',
  '/api/auth/forgot-password',
  '/api/auth/reset-password',
  '/api/auth/change-password',
]

async function request(path, body, method) {
  const token = getToken()
  const res = await fetch(API + path, {
    method: method || (body !== undefined && body !== null ? 'POST' : 'GET'),
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body !== undefined && body !== null ? JSON.stringify(body) : undefined,
  }).catch(() => {
    throw new Error('Cannot reach the backend server. Ensure the FastAPI server is running.')
  })

  if (res.status === 401 && token && !AUTH_PUBLIC_PATHS.some(p => path.startsWith(p))) {
    clearAuthSession()
    if (onUnauthorized) {
      onUnauthorized('Your session expired or was revoked. Please log in again.')
    }
  }

  if (!res.ok) {
    const payload = await res.json().catch(() => null)
    const detail = payload?.detail
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${res.status}).`)
  }
  return res
}

export const call = async (path, body, method) => (await request(path, body, method)).json()

export async function download(id, kind, name) {
  const res = await request(`/api/projects/${id}/export/${kind}`, null, 'GET')
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const safe = (name || 'project_brief').replace(/[^a-zA-Z0-9._-]+/g, '_')
  const link = document.createElement('a')
  link.href = url
  link.download = `${safe}.${kind}`
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
