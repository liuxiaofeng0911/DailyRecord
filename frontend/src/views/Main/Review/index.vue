<template>
  <div class="page review-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">回顾</h2>
        <p class="page-subtitle">按周、月、年把这段时间的记录汇总成一段回顾，打开即生成。</p>
      </div>
      <div class="head-actions">
        <a-radio-group
          v-model:value="periodType"
          option-type="button"
          button-style="solid"
          :options="periodOptions"
          @change="onPeriodChange"
        />
      </div>
    </div>

    <section class="surface period-bar">
      <div class="period-nav">
        <a-tooltip :title="`查看上一个${periodName}`">
          <button type="button" class="nav-btn" aria-label="上一个周期" @click="shift(-1)">
            <AppIcon name="lucide:chevron-left" :size="18" />
          </button>
        </a-tooltip>
        <div class="period-copy">
          <strong>{{ data.label || '读取中…' }}</strong>
          <span class="muted">
            {{ data.generatedAt ? `生成于 ${data.generatedAt}` : '记录有变化时会自动重新生成' }}
          </span>
        </div>
        <a-tooltip :title="nextHint">
          <span class="nav-slot">
            <button
              type="button"
              class="nav-btn"
              aria-label="下一个周期"
              :disabled="!data.hasNext"
              @click="shift(1)"
            >
              <AppIcon name="lucide:chevron-right" :size="18" />
            </button>
          </span>
        </a-tooltip>
      </div>
      <div class="period-actions">
        <a-tooltip v-if="!isCurrent && data.periodStart" title="跳回当前所在周期">
          <a-button size="small" @click="backToCurrent">回到当前{{ periodName }}</a-button>
        </a-tooltip>
        <a-tooltip :title="generateHint">
          <a-button type="primary" :loading="generating" @click="load(true)">
            {{ data.content ? '重新生成' : '生成回顾' }}
          </a-button>
        </a-tooltip>
      </div>
    </section>

    <a-alert v-if="data.message" type="info" show-icon :message="data.message" />

    <a-spin :spinning="loading || generating" tip="正在整理这段时间的记录…">
      <div class="page-sections">
        <section class="surface metric-card">
          <div class="metric-grid">
            <div class="metric">
              <span>记录天数</span>
              <strong>{{ data.stats.days }}</strong>
            </div>
            <div class="metric">
              <span>素材数量</span>
              <strong>{{ data.stats.photos }}</strong>
            </div>
            <div class="metric">
              <span>最常见心情</span>
              <strong>{{ topMood || '—' }}</strong>
            </div>
          </div>
          <div v-if="data.stats.topTags.length" class="tag-row">
            <span class="muted">常写到</span>
            <a-tooltip
              v-for="tag in data.stats.topTags"
              :key="tag.name"
              :title="`在搜索页查看含「${tag.name}」的记录（${tag.count} 天）`"
            >
              <a-tag
                class="tag-chip"
                role="button"
                tabindex="0"
                @click="openSearch(tag.name)"
                @keydown.enter="openSearch(tag.name)"
              >
                #{{ tag.name }}
              </a-tag>
            </a-tooltip>
          </div>
        </section>

        <section class="surface review-body">
          <template v-if="sections.length">
            <article
              v-for="(section, index) in sections"
              :key="`${section.title}-${index}`"
              class="review-section"
            >
              <h3 v-if="section.title">{{ section.title }}</h3>
              <template v-for="(block, blockIndex) in section.blocks" :key="blockIndex">
                <ul v-if="block.type === 'ul'">
                  <li v-for="(item, itemIndex) in block.items" :key="itemIndex">{{ item }}</li>
                </ul>
                <p v-else>{{ block.text }}</p>
              </template>
            </article>
          </template>
          <a-empty v-else :description="emptyText" />
        </section>
      </div>
    </a-spin>
  </div>
</template>

<script setup>
import dayjs from 'dayjs'
import { computed, onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { message } from 'antdv-next'

import { summaryApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import { DATE_FMT } from '@/utils'

defineOptions({ name: 'Review' })

const router = useRouter()
const store = useStore()

const EMPTY = {
  label: '',
  periodStart: '',
  periodEnd: '',
  stats: { days: 0, photos: 0, topTags: [], moods: [] },
  content: '',
  source: 'none',
  aiEnabled: false,
  generatedAt: null,
  message: '',
  hasPrev: true,
  hasNext: false,
}

const periodType = ref('week')
const anchor = ref(dayjs().format(DATE_FMT))
const data = ref({ ...EMPTY })
const loading = ref(false)
const generating = ref(false)
const renderedVersion = ref(-1)
let inFlight = false

const periodOptions = computed(() => {
  const options = store.getters['dict/options']('PERIOD_TYPE')
  return options.length
    ? options
    : [
        { label: '周', value: 'week' },
        { label: '月', value: 'month' },
        { label: '年', value: 'year' },
      ]
})
const periodName = computed(
  () => periodOptions.value.find((item) => item.value === periodType.value)?.label || '周',
)
const topMood = computed(() => data.value.stats.moods?.[0]?.name || '')
const nextHint = computed(() =>
  data.value.hasNext ? `查看下一个${periodName.value}` : `已经是最近的${periodName.value}了`,
)
const generateHint = computed(() =>
  data.value.aiEnabled
    ? `让 AI 重新归纳这段时间（会覆盖已缓存的${periodName.value}回顾）`
    : 'AI 总开关未开启，会按记录事实生成摘要',
)
const isCurrent = computed(() => {
  const today = dayjs().format(DATE_FMT)
  return Boolean(
    data.value.periodStart && today >= data.value.periodStart && today <= data.value.periodEnd,
  )
})
const emptyText = computed(() =>
  data.value.stats.days ? '摘要正在生成，稍刷新一下' : '这段时间还没有记录，先去今天页写点什么',
)

function plain(text) {
  return String(text || '')
    .replace(/\*\*/g, '')
    .replace(/`/g, '')
}

/** 把模型输出的 Markdown 拆成标题 + 段落 + 列表，避免直接用 v-html 引入注入风险。 */
function parseSummary(text) {
  const sections = []
  let current = { title: '', blocks: [] }
  let list = null
  const flush = () => {
    if (current.title || current.blocks.length) sections.push(current)
  }
  String(text || '')
    .split(/\r?\n/)
    .forEach((raw) => {
      const line = raw.trim()
      if (!line) {
        list = null
        return
      }
      const heading = line.match(/^#{1,3}\s+(.+)$/)
      if (heading) {
        flush()
        current = { title: plain(heading[1]).trim(), blocks: [] }
        list = null
        return
      }
      const bullet = line.match(/^(?:[-*·]|\d+[.、])\s*(.+)$/)
      if (bullet) {
        if (!list) {
          list = { type: 'ul', items: [] }
          current.blocks.push(list)
        }
        list.items.push(plain(bullet[1]).trim())
        return
      }
      list = null
      current.blocks.push({ type: 'p', text: plain(line) })
    })
  flush()
  return sections.filter((section) => section.title || section.blocks.length)
}

const sections = computed(() => parseSummary(data.value.content))

async function load(refresh = false) {
  if (inFlight) return
  inFlight = true
  if (refresh) generating.value = true
  else loading.value = true
  try {
    data.value = await summaryApi.get({
      periodType: periodType.value,
      anchor: anchor.value,
      refresh,
    })
    renderedVersion.value = store.state.app.dataVersion.entries
    if (refresh) message.success(data.value.content ? '回顾已更新' : '已刷新')
  } catch {
    // 错误提示由 axios 层统一弹出，这里保留已展示的内容
  } finally {
    inFlight = false
    loading.value = false
    generating.value = false
  }
}

function shift(offset) {
  if (offset > 0 && !data.value.hasNext) return
  const current = dayjs(anchor.value)
  if (periodType.value === 'week') {
    anchor.value = current.add(7 * offset, 'day').format(DATE_FMT)
  } else if (periodType.value === 'month') {
    anchor.value = current.add(offset, 'month').startOf('month').format(DATE_FMT)
  } else {
    anchor.value = current.add(offset, 'year').startOf('year').format(DATE_FMT)
  }
  load(false)
}

function onPeriodChange() {
  anchor.value = dayjs().format(DATE_FMT)
  load(false)
}

function backToCurrent() {
  anchor.value = dayjs().format(DATE_FMT)
  load(false)
}

function openSearch(keyword) {
  router.push({ path: '/Main/Search', query: { keyword } })
}

onMounted(() => load(false))

onActivated(() => {
  if (renderedVersion.value !== store.state.app.dataVersion.entries) load(false)
})
</script>

<style scoped lang="less">
.review-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

.head-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.period-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.period-nav {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.nav-btn {
  width: 32px;
  height: 32px;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-bg-body);
  color: var(--app-text-2);
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--app-primary);
    color: var(--app-primary);
  }

  &:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
}

.nav-slot {
  display: inline-flex;
}

.period-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  strong {
    font-size: 15px;
    color: var(--app-text-1);
  }

  .muted {
    font-size: 12px;
  }
}

.period-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.metric-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 6px;

  span {
    font-size: 12px;
    color: var(--app-text-3);
  }

  strong {
    font-size: 22px;
    color: var(--app-text-1);
  }
}

.tag-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
}

.tag-chip {
  cursor: pointer;
  margin-inline-end: 0;

  &:hover {
    color: var(--app-primary);
    border-color: var(--app-primary);
  }
}

.review-body {
  min-height: 180px;
}

.review-section {
  & + & {
    margin-top: 18px;
    padding-top: 16px;
    border-top: 1px dashed var(--app-border);
  }

  h3 {
    margin: 0 0 10px;
    font-size: 15px;
    color: var(--app-text-1);
  }

  p {
    margin: 0 0 8px;
    font-size: 14px;
    line-height: 1.85;
    color: var(--app-text-1);
  }

  ul {
    margin: 0 0 8px;
    padding-left: 20px;
    color: var(--app-text-1);
    font-size: 14px;
    line-height: 1.85;
  }

  p:last-child,
  ul:last-child {
    margin-bottom: 0;
  }
}

@media (max-width: 768px) {
  .head-actions {
    width: 100%;

    :deep(.ant-radio-group) {
      display: flex;
      width: 100%;
    }

    :deep(.ant-radio-button-wrapper) {
      flex: 1;
      text-align: center;
    }
  }

  .period-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .period-nav {
    width: 100%;
  }

  .period-copy {
    flex: 1;
  }

  .period-actions {
    :deep(.ant-btn) {
      flex: 1;
    }
  }

  .metric-grid {
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
  }

  .metric strong {
    font-size: 18px;
  }

  .review-section p,
  .review-section ul {
    font-size: 13px;
  }
}
</style>
