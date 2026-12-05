<template>
  <a-layout class="app-layout">
    <a-layout-sider
      v-if="!mobile"
      v-model:collapsed="collapsed"
      :width="220"
      :collapsed-width="64"
      collapsible
      :trigger="null"
      class="app-sider"
    >
      <div class="brand">
        <span class="brand-mark"><AppIcon name="lucide:calendar-heart" :size="17" /></span>
        <span v-if="!collapsed" class="brand-name">每日记录</span>
      </div>
      <a-menu
        :selected-keys="selectedKeys"
        mode="inline"
        :items="menuItems"
        :inline-collapsed="collapsed"
        @click="onMenuClick"
      />
    </a-layout-sider>

    <a-layout>
      <a-layout-header class="app-header">
        <div class="header-left">
          <button
            v-if="!mobile"
            type="button"
            class="icon-button"
            aria-label="折叠菜单"
            title="折叠或展开侧边栏"
            @click="toggleCollapse"
          >
            ☰
          </button>
          <strong class="header-title">{{ pageTitle }}</strong>
        </div>
        <div class="header-right">
          <a-tooltip title="功能清单与使用说明">
            <button
              type="button"
              class="icon-button help-entry"
              aria-label="功能清单"
              @click="helpOpen = true"
            >
              <AppIcon name="lucide:circle-help" :size="18" />
            </button>
          </a-tooltip>
          <ThemeSelect />
          <a-dropdown :menu="userMenu" :trigger="['click']">
            <button
              type="button"
              class="user-button"
              :aria-label="`${username} 的菜单`"
              title="账号菜单：账户设置、退出登录"
            >
              <span class="avatar" role="img" :aria-label="`${username}头像`">
                <img v-if="avatarUrl" :src="avatarUrl" alt="" />
                <template v-else>{{ initial }}</template>
              </span>
              <span v-if="!mobile" class="user-name">{{ username }}</span>
            </button>
          </a-dropdown>
        </div>
      </a-layout-header>

      <a-layout-content class="app-content">
        <router-view v-slot="{ Component }">
          <keep-alive :max="5">
            <component :is="Component" />
          </keep-alive>
        </router-view>
      </a-layout-content>
    </a-layout>

    <a-modal
      v-model:open="helpOpen"
      title="功能清单"
      :footer="null"
      :width="mobile ? '92%' : 640"
    >
      <div class="help-list">
        <section v-for="group in helpSections" :key="group.title" class="help-group">
          <h4>{{ group.title }}</h4>
          <ul>
            <li v-for="line in group.items" :key="line">{{ line }}</li>
          </ul>
        </section>
      </div>
    </a-modal>

    <nav v-if="mobile" class="mobile-tabs">
      <button
        v-for="item in mobileTabs"
        :key="item.key"
        type="button"
        :class="{ active: selectedKeys.includes(item.key) }"
        :title="`打开${item.label}`"
        @click="router.push(item.path)"
      >
        <AppIcon :name="item.icon" :size="18" />
        {{ item.label }}
      </button>
    </nav>
  </a-layout>
</template>

<script setup>
import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStore } from 'vuex'

import AppIcon from '@/components/AppIcon.vue'
import ThemeSelect from '@/components/ThemeSelect.vue'
import { resolveNavIcon } from '@/store/icon'

const store = useStore()
const router = useRouter()
const route = useRoute()
const helpOpen = ref(false)

const helpSections = [
  {
    title: '今天',
    items: [
      '写正文、选心情、加标签，保存后成为这一天的一条记录。',
      '「上传」支持照片和视频，可多选，也能直接粘贴截图；「拍照」仅手机端显示。',
      '「AI 注释」开启后，新上传的照片/视频会自动生成描述和关键词，在照片下方折叠查看，不写入正文；关闭后可用时间线的「AI 补注释」补做。',
      '「从照片库导入」用于把照片库里已有（如手机自动备份）的当天照片直接加入记录，无需重复上传。',
      '「回收站」保存已删除的照片，可在保留期内恢复或彻底删除。',
    ],
  },
  {
    title: '时间线',
    items: [
      '按月回看每天的记录，点击整行进入当天编辑。',
      '支持情绪、标签和日期范围筛选，预设按钮可快速切到本月/今年/近 30 天；按关键词查找请用「搜索」。',
      '「AI 补注释」按日期范围给缺注释的素材补生成描述。',
      '「修改历史」查看这条记录保存后的字段级修改留痕。',
    ],
  },
  {
    title: '人物',
    items: [
      '复用照片库已识别的人脸，按人回看一起出现过的日子。',
      '点「同步人脸」把新照片与人物关联起来；人名可直接改，改完只影响本应用。',
      '点人物卡片下方某一天可直达当天记录；没有已记录照片的人物会标注提示。',
    ],
  },
  {
    title: '地图',
    items: [
      '只显示带拍摄位置的本人照片，圆点大小代表当天照片数量，点击圆点可直达当天。',
      '「按范围找照片」后在图上点选中心，调节半径即可看到这一带的照片；默认半径由所有者在系统设置里配置。',
      '照片详情里的「位置」按钮可查看单张照片的详细位置，坐标仅本人可见。',
    ],
  },
  {
    title: '事件',
    items: [
      '把相邻几天、同一地点或相近地点的较集中活动聚成一段事件，单个事件最多 21 天；长期日常记录不会强行合并，点击日期可直达当天。',
      'AI 总开关开启时由 AI 归纳事件名与一句话说明；关闭时按地点与天数生成规则标题。',
      '「重新归纳」会清掉当前范围已生成的事件名并重新整理；只整理本人的记录。',
    ],
  },
  {
    title: '搜索',
    items: [
      '按关键词搜索正文、照片 AI 描述与关键词，结果按天卡片展示，点开直达当天。',
      '可叠加日期范围、心情与标签筛选；只选日期或心情也能浏览。',
      '今天页照片注释里的关键词可直接点选，跳到搜索页查看同词记录。',
    ],
  },
  {
    title: '回顾',
    items: [
      '按周、月、年汇总这段时间的记录，打开页面即生成，记录变化后会自动重新生成。',
      'AI 总开关开启时由 AI 写成三段式回顾；关闭或 AI 暂时不可用时按记录事实生成摘要。',
      '「重新生成」会覆盖当前周期已保存的回顾；常用标签可点选跳到搜索页。',
    ],
  },
  {
    title: '统计',
    items: [
      '查看记录天数、照片数量、连续记录天数与年度热力图。',
      '月度签到率、情绪分布、常用标签辅助回顾，点击方块或柱子可跳到对应日期。',
    ],
  },
  {
    title: '共享',
    items: [
      '组织内需要「我允许对方看」和「我想看对方」同时勾选，才会看到彼此的记录。',
      '组织共享开关可能被暂停，暂停期间配置会保留。',
    ],
  },
  {
    title: '账户',
    items: [
      '账户设置：修改密码、查看/撤销登录设备、调整标签图标、导出备份与迁移文件。',
    ],
  },
]

const collapsed = computed({
  get: () => store.state.app.collapsed,
  set: (value) => store.commit('app/setCollapsed', value),
})
const mobile = computed(() => store.state.app.mobile)
const username = computed(() => store.state.auth.userInfo?.username || '我')
const initial = computed(() => (username.value || '我').slice(0, 1))
const avatarUrl = computed(() => store.state.auth.userInfo?.avatar || '')
const pageTitle = computed(() => route.meta?.title || '今天')

const selectedKeys = computed(() => {
  if (route.path.startsWith('/System')) {
    return [`/System/${route.name === 'Account' ? 'Account' : route.path.split('/').pop()}`]
  }
  return [route.path]
})

const FALLBACK_MENUS = [
  { id: 'f1', name: '今天', path: '/Main/Today', icon: 'lucide:calendar-heart', children: [] },
  { id: 'f2', name: '时间线', path: '/Main/Timeline', icon: 'lucide:history', children: [] },
  { id: 'f7', name: '人物', path: '/Main/Person', icon: 'lucide:users-round', children: [] },
  { id: 'f6', name: '搜索', path: '/Main/Search', icon: 'lucide:search', children: [] },
  { id: 'f8', name: '地图', path: '/Main/Map', icon: 'lucide:map', children: [] },
  { id: 'f9', name: '事件', path: '/Main/Events', icon: 'lucide:sparkles', children: [] },
  { id: 'f10', name: '回顾', path: '/Main/Review', icon: 'lucide:notebook-pen', children: [] },
  { id: 'f3', name: '统计', path: '/Main/Stats', icon: 'lucide:chart-column', children: [] },
  { id: 'f5', name: '共享', path: '/Main/Share', icon: 'lucide:share-2', children: [] },
  {
    id: 'f4',
    name: '账户设置',
    path: '/System/Account',
    icon: 'lucide:user-round',
    children: [],
  },
]

function menuIcon(node) {
  return h(AppIcon, { name: node.icon || resolveNavIcon(node.path), size: 18 })
}

function toMenuItems(nodes) {
  return (nodes || [])
    .filter((node) => node.path || node.children?.length)
    .map((node) => {
      const item = {
        key: node.path || `menu:${node.id}`,
        label: node.name,
        icon: menuIcon(node),
      }
      if (node.children?.length) item.children = toMenuItems(node.children)
      return item
    })
}

const menuItems = computed(() => {
  const menus = store.state.auth.menus
  return toMenuItems(menus.length ? menus : FALLBACK_MENUS)
})

function flattenMenus(nodes) {
  return (nodes || []).flatMap((node) => [
    ...(node.path ? [node] : []),
    ...flattenMenus(node.children),
  ])
}

// 移动端底部导航优先放业务页；账户设置收进右上角头像菜单
const MOBILE_ORDER = [
  '/Main/Today',
  '/Main/Timeline',
  '/Main/Search',
  '/Main/Stats',
  '/Main/Share',
]
const MOBILE_HIDDEN = new Set(['/System/Account'])

const mobileTabs = computed(() => {
  const menus = store.state.auth.menus
  const leaves = flattenMenus(menus.length ? menus : FALLBACK_MENUS)
  const byPath = new Map(leaves.map((node) => [node.path, node]))
  const ordered = MOBILE_ORDER.filter((path) => byPath.has(path)).map((path) =>
    byPath.get(path),
  )
  const rest = leaves.filter(
    (node) => !MOBILE_ORDER.includes(node.path) && !MOBILE_HIDDEN.has(node.path),
  )
  return [...ordered, ...rest].slice(0, 5).map((node) => ({
    key: node.path,
    label: node.name,
    path: node.path,
    icon: node.icon || resolveNavIcon(node.path),
  }))
})

const userMenu = computed(() => {
  const items = []
  // 手机端侧栏隐藏、底部 Tab 最多 5 个，其余菜单收进头像下拉，保证系统页可达
  if (mobile.value) {
    const tabPaths = new Set(mobileTabs.value.map((item) => item.path))
    const menus = store.state.auth.menus.length ? store.state.auth.menus : FALLBACK_MENUS
    const extra = flattenMenus(menus).filter(
      (node) =>
        node.path && !tabPaths.has(node.path) && !MOBILE_HIDDEN.has(node.path),
    )
    if (extra.length) {
      items.push(
        ...extra.map((node) => ({
          key: node.path,
          label: node.name,
          icon: () => h(AppIcon, { name: node.icon || resolveNavIcon(node.path), size: 16 }),
        })),
        { type: 'divider' },
      )
    }
  }
  items.push(
    { key: 'account', label: '账户设置' },
    { type: 'divider' },
    { key: 'logout', label: '退出登录' },
  )
  return { items, onClick: onUserMenu }
})

function toggleCollapse() {
  store.commit('app/setCollapsed', !store.state.app.collapsed)
}

function onMenuClick({ key }) {
  if (String(key).startsWith('/')) router.push(key)
}

async function onUserMenu({ key }) {
  if (String(key).startsWith('/')) {
    router.push(key)
    return
  }
  if (key === 'account') {
    router.push('/System/Account')
    return
  }
  if (key === 'logout') {
    await store.dispatch('auth/logout')
    router.push('/Login')
  }
}

function syncViewport() {
  store.commit('app/setMobile', window.innerWidth < 768)
}

onMounted(() => {
  syncViewport()
  window.addEventListener('resize', syncViewport)
  store.dispatch('dict/load')
  store.dispatch('auth/loadMenus')
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', syncViewport)
})
</script>

<style scoped lang="less">
.app-layout {
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--app-bg-body);
}

.app-layout :deep(.ant-layout) {
  min-height: 0;
}

.app-sider {
  height: 100vh;
  height: 100dvh;
  overflow-y: auto;
  border-right: 1px solid var(--app-border);
  background: var(--app-bg-container);
}

.brand {
  height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  border-bottom: 1px solid var(--app-border);
}

.brand-mark {
  width: 28px;
  height: 28px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: linear-gradient(135deg, #2090ff, #7e57ff);
}

.brand-name {
  font-weight: 600;
  font-size: 14px;
  color: var(--app-text-1);
  white-space: nowrap;
}

.app-header {
  height: 56px;
  line-height: 1;
  flex: none;
  padding: 0 16px;
  padding-left: max(16px, env(safe-area-inset-left));
  padding-right: max(16px, env(safe-area-inset-right));
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: var(--app-bg-container);
  border-bottom: 1px solid var(--app-border);
  z-index: 15;
}

.header-left,
.header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.header-title {
  font-size: 15px;
  color: var(--app-text-1);
}

.icon-button {
  border: none;
  background: transparent;
  color: var(--app-text-2);
  font-size: 16px;
  cursor: pointer;
}

.help-entry {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border-radius: 8px;
  transition: background 0.2s;

  &:hover {
    background: var(--app-bg-elevated);
  }
}

.user-button {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: 4px 8px;
  border: none;
  border-radius: var(--radius-pill);
  background: transparent;
  cursor: pointer;
  color: var(--app-text-1);
  line-height: 1;
  transition: background 0.2s;

  &:hover {
    background: var(--app-bg-elevated);
  }
}

.avatar {
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  line-height: 1;
  background: linear-gradient(135deg, var(--app-primary), #7e57ff);
  color: #fff;
  font-size: 13px;
  font-weight: 600;

  img {
    width: 100%;
    height: 100%;
    display: block;
    object-fit: cover;
  }
}

.user-name {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}

.app-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  background: var(--app-bg-body);
}

@media (max-width: 768px) {
  .app-content {
    overflow-y: auto;
  }
}

.help-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  max-height: 62vh;
  overflow: auto;
}

.help-group {
  h4 {
    margin: 0 0 6px;
    font-size: 13px;
    color: var(--app-text-1);
  }

  ul {
    margin: 0;
    padding-left: 18px;
    color: var(--app-text-2);
    font-size: 13px;
    line-height: 1.8;
  }
}

.mobile-tabs {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  height: auto;
  min-height: 58px;
  padding-bottom: env(safe-area-inset-bottom);
  display: flex;
  background: var(--app-bg-container);
  border-top: 1px solid var(--app-border);
  z-index: 20;

  button {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    min-height: 56px;
    border: none;
    background: transparent;
    color: var(--app-text-3);
    font-size: 11px;

    &.active {
      color: var(--app-primary);
    }
  }
}
</style>
