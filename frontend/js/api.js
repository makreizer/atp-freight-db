const TOKEN_KEY = 'atp_access_token'
const USER_KEY = 'atp_current_user'

const Api = {
  getToken() {
    return localStorage.getItem(TOKEN_KEY)
  },

  getUser() {
    const raw = localStorage.getItem(USER_KEY)
    if (!raw) return null
    try {
      return JSON.parse(raw)
    } catch {
      return null
    }
  },

  setSession(token, user) {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  },

  clearSession() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  },

  async request(url, options = {}) {
    const headers = new Headers(options.headers || {})
    if (!headers.has('Content-Type') && options.body && !(options.body instanceof FormData)) {
      headers.set('Content-Type', 'application/json')
    }

    const token = this.getToken()
    if (token) {
      headers.set('Authorization', `Bearer ${token}`)
    }

    const response = await fetch(url, { ...options, headers })

    if (response.status === 401 && !url.includes('/api/auth/login')) {
      this.clearSession()
      window.dispatchEvent(new CustomEvent('auth:unauthorized'))
      throw new Error('Сессия истекла. Выполните вход повторно.')
    }

    const contentType = response.headers.get('content-type') || ''
    const data = contentType.includes('application/json')
      ? await response.json()
      : await response.text()

    if (!response.ok) {
      const detail = typeof data === 'object' && data !== null ? data.detail : data
      if (Array.isArray(detail)) {
        const msg = detail
          .map((item) => {
            const field = Array.isArray(item.loc) ? item.loc[item.loc.length - 1] : ''
            return field ? `${field}: ${item.msg}` : item.msg
          })
          .join('; ')
        throw new Error(msg || 'Ошибка валидации данных')
      }
      throw new Error(detail || `Ошибка сервера (${response.status})`)
    }

    return data
  },

  async login(username, password) {
    const data = await this.request('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    })
    this.setSession(data.access_token, data.user)
    return data
  },

  async logout() {
    try {
      await this.request('/api/auth/logout', { method: 'POST' })
    } catch {
      // Токен очищаем в любом случае
    } finally {
      this.clearSession()
    }
  },

  async downloadFile(url, fallbackFilename) {
    const headers = {}
    const token = this.getToken()
    if (token) {
      headers.Authorization = `Bearer ${token}`
    }

    const response = await fetch(url, { headers })
    if (!response.ok) {
      throw new Error(`Не удалось скачать файл (${response.status})`)
    }

    const blob = await response.blob()
    const blobUrl = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = blobUrl
    link.download = fallbackFilename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(blobUrl)
  },
}
