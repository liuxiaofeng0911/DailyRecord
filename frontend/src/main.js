import { createApp } from 'vue'
import Antd, { Modal } from 'antdv-next'
import 'antdv-next/dist/reset.css'
import 'antdv-next/dist/antd.css'
import { addCollection } from '@iconify/vue'
import lucide from '@iconify-json/lucide/icons.json'
import { registerSW } from 'virtual:pwa-register'

import App from './App.vue'
import router from './router/setup'
import store from './store'
import './styles/global.less'
import './styles/modules.css'
import { applyTheme } from './theme'

// 离线注册 Lucide 图标集，不请求 Iconify 公网 API
addCollection(lucide)

applyTheme(localStorage.getItem('dr:theme') || 'dark')

// PWA：新版本就绪后先询问再刷新，避免写记录途中被强制刷新
const updateSW = registerSW({
  immediate: true,
  onNeedRefresh() {
    Modal.confirm({
      title: '有新版本可用',
      content: '刷新后即可使用最新版本，当前未保存的内容会丢失。',
      okText: '立即刷新',
      cancelText: '稍后',
      onOk: () => updateSW(true),
    })
  },
})

createApp(App).use(store).use(router).use(Antd).mount('#app')
