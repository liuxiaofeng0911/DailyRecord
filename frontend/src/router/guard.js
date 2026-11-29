import { message } from 'antdv-next'

import store from '@/store'

const LOGIN_PATH = '/Login'
const HOME_PATH = '/Main/Today'
const PUBLIC_PATHS = ['/', '/Login', '/Register', '/404']

export function setupGuard(router) {
  router.beforeEach(async (to) => {
    document.title = to.meta?.title ? `${to.meta.title} · 每日记录` : '每日记录'
    // 登录态在 HttpOnly Cookie 里，前端只凭缓存的用户信息判断是否已登录
    const signedIn = Boolean(localStorage.getItem('dr:user'))

    if (PUBLIC_PATHS.includes(to.path)) {
      if (signedIn && (to.path === '/Login' || to.path === '/Register')) {
        return HOME_PATH
      }
      return true
    }

    if (!signedIn) {
      return { path: LOGIN_PATH, query: { redirect: to.fullPath } }
    }

    if (!store.state.auth.userInfo) {
      try {
        await store.dispatch('auth/fetchMe')
        store.dispatch('dict/load')
      } catch {
        store.dispatch('auth/clear')
        return { path: LOGIN_PATH }
      }
    }

    if (to.meta?.owner && !store.getters['auth/isOwner']) {
      message.error('无权限访问该页面')
      return HOME_PATH
    }
    return true
  })
}

export { HOME_PATH, LOGIN_PATH, PUBLIC_PATHS }
