import axios from 'axios'
import { message } from 'antdv-next'

// 旧版本把 Token 存在 localStorage；现在登录态只在 HttpOnly Cookie 里，启动时清掉历史残留
localStorage.removeItem('dr:token')

let expiring = false
// 登录成功后递增；用于忽略登录前发出的旧请求返回的 401，避免和“登录成功”同时弹错误
let authEpoch = 0

export function markAuthFresh() {
  authEpoch += 1
}

function handleLoginExpired() {
  if (expiring) return
  expiring = true
  // 登录态已失效，旧请求后续再返回 401 时不再重复弹提示
  authEpoch += 1
  localStorage.removeItem('dr:user')
  window.dispatchEvent(new CustomEvent('dr-login-expired'))
  setTimeout(() => {
    expiring = false
    if (!window.location.hash.startsWith('#/Login')) {
      window.location.hash = '#/Login'
    }
  }, 300)
}

const service = axios.create({ baseURL: '/api', timeout: 30000, withCredentials: true })

service.interceptors.request.use((config) => {
  config.authEpoch = authEpoch
  return config
})

service.interceptors.response.use(
  (response) => {
    const data = response.data
    if (data && typeof data === 'object' && 'code' in data) {
      if (data.code === 200) return data.data
      if (data.code === 401 || data.code === 1003) {
        // 登录前发出的请求晚到的 401 直接忽略，不能覆盖新的登录状态
        if (response.config?.authEpoch === authEpoch) {
          message.error(data.message || '登录已失效，请重新登录')
          handleLoginExpired()
        }
      } else if (!response.config?.silent) {
        message.error(data.message || '操作失败')
      }
      return Promise.reject(Object.assign(new Error(data.message || '操作失败'), data))
    }
    return data
  },
  (error) => {
    const status = error.response?.status
    const staleAuth =
      status === 401 &&
      Boolean(error.config) &&
      error.config.authEpoch !== authEpoch
    if (status === 401 && !staleAuth) {
      handleLoginExpired()
    }
    if (!error.config?.silent && !staleAuth) {
      const text = error.response?.data?.message || error.message || '网络异常，请稍后重试'
      message.error(text)
    }
    return Promise.reject(error)
  },
)

export function Post(url, data = {}, config = {}) {
  return service.post(url, data, config)
}

export function Get(url, config = {}) {
  return service.get(url, config)
}

export function Upload(url, formData, config = {}) {
  return service.post(url, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 300000,
    ...config,
  })
}

export default service
