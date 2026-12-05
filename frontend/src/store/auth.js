import { authApi } from '@/api/api'
import { markAuthFresh } from '@/api/axios'
import { encrypt } from '@/api/crypto'

const USER_KEY = 'dr:user'

function readUser() {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  } catch {
    return null
  }
}

export default {
  namespaced: true,
  state: () => ({
    userInfo: readUser(),
    menus: [],
    menusLoaded: false,
    // 站点业务配置（仅用于展示上传上限、回收站天数等，OWNER 可在系统设置修改）
    settings: { uploadMaxMb: 200, trashKeepDays: 30, aiEnabled: false, mapRadiusKm: 5 },
  }),
  getters: {
    isLoggedIn: (state) => Boolean(state.userInfo),
    isOwner: (state) =>
      state.userInfo?.roleCode === 'OWNER' || state.userInfo?.userType === '2',
  },
  mutations: {
    setUserInfo(state, info) {
      state.userInfo = info || null
      if (info) localStorage.setItem(USER_KEY, JSON.stringify(info))
      else localStorage.removeItem(USER_KEY)
    },
    setMenus(state, menus) {
      state.menus = menus || []
      state.menusLoaded = true
    },
    setSettings(state, settings) {
      if (settings) state.settings = { ...state.settings, ...settings }
    },
  },
  actions: {
    async login({ commit }, { identifier, password, rememberMe }) {
      const encrypted = await encrypt(password)
      const data = await authApi.login({ identifier, password: encrypted, rememberMe })
      markAuthFresh()
      commit('setUserInfo', data.userInfo)
      return data
    },
    async register({ commit }, { userid, username, email, password, inviteCode }) {
      const payload = {
        userid,
        username,
        email,
        password: await encrypt(password),
        confirmPassword: await encrypt(password),
        inviteCode: inviteCode || '',
      }
      const data = await authApi.register(payload)
      markAuthFresh()
      commit('setUserInfo', data.userInfo)
      return data
    },
    async fetchMe({ commit }) {
      const data = await authApi.me()
      commit('setUserInfo', data.userInfo)
      commit('setMenus', data.menus)
      commit('setSettings', data.settings)
      return data
    },
    async loadMenus({ commit }) {
      try {
        const data = await authApi.me({ silent: true })
        commit('setUserInfo', data.userInfo)
        commit('setMenus', data.menus)
        commit('setSettings', data.settings)
      } catch {
        commit('setMenus', [])
      }
    },
    async logout({ commit }) {
      try {
        await authApi.logout()
      } catch {
        // 忽略退出失败，本地状态仍然清理
      }
      markAuthFresh()
      commit('setUserInfo', null)
      commit('setMenus', [])
      commit('setSettings', { uploadMaxMb: 200, trashKeepDays: 30, aiEnabled: false, mapRadiusKm: 5 })
    },
    clear({ commit }) {
      commit('setUserInfo', null)
      commit('setMenus', [])
      commit('setSettings', { uploadMaxMb: 200, trashKeepDays: 30, aiEnabled: false, mapRadiusKm: 5 })
    },
  },
}
