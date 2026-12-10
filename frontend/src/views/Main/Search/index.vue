<template>
  <div class="page search-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">搜索</h2>
        <p class="page-subtitle">用一个词、一个日期或一种心情，找回那一天。</p>
      </div>
      <a-button type="primary" title="记录今天的内容" @click="$router.push('/Main/Today')">
        记今天
      </a-button>
    </div>

    <section class="surface search-card">
      <div class="search-bar">
        <a-input
          v-model:value="filters.keyword"
          class="search-input"
          size="large"
          placeholder="搜索正文、照片描述与关键词，如 海边、散步"
          allow-clear
          @press-enter="applyFilters"
        />
        <a-button type="primary" size="large" title="按关键词搜索记录" @click="applyFilters">
          搜索
        </a-button>
      </div>
      <div class="filter-row">
        <a-range-picker v-model:value="filters.range" format="YYYY-MM-DD" />
        <a-select
          v-model:value="filters.mood"
          :options="moodOptions"
          placeholder="心情"
          allow-clear
          style="width: 140px"
        />
        <a-input
          v-model:value="filters.tag"
          placeholder="标签，如 散步"
          allow-clear
          style="width: 160px"
          @press-enter="applyFilters"
        />
        <a-input
          v-model:value="filters.city"
          placeholder="城市，如 杭州"
          allow-clear
          style="width: 150px"
          @press-enter="applyFilters"
        />
        <a-tooltip :title="semanticHint">
          <label class="semantic-toggle" :title="semanticHint">
            <a-switch
              v-model:checked="filters.semantic"
              size="small"
              :disabled="!semanticEnabled"
              @change="applyFilters"
            />
            <span>智能搜索</span>
          </label>
        </a-tooltip>
        <a-button type="primary" title="按当前关键词与筛选条件搜索" @click="applyFilters">
          筛选
        </a-button>
        <a-button title="清空全部搜索与筛选条件" @click="resetFilters">重置</a-button>
      </div>
      <p class="muted search-tip">
        关键词会同时匹配正文、照片 AI 描述与关键词；只选日期/心情/标签也可以浏览。
      </p>
      <div v-if="semanticEnabled" class="semantic-row">
        <span class="muted">
          智能索引：已整理 {{ embeddingInfo?.embedded || 0 }} 天（共
          {{ embeddingInfo?.total || 0 }} 天记录）
        </span>
        <a-tooltip title="把全部记录的正文与照片说明重新整理一遍，后台进行，完成后智能搜索更准">
          <a-button size="small" :loading="rebuilding" @click="rebuildEmbedding">重新整理</a-button>
        </a-tooltip>
      </div>
      <a-alert
        v-if="semanticMessage"
        type="info"
        show-icon
        :message="semanticMessage"
        style="margin-top: 8px"
      />
    </section>

    <a-spin :spinning="loading">
      <p v-if="total > 0" class="muted result-count">找到 {{ total }} 天</p>
      <div v-if="cards.length" class="result-list">
        <article
          v-for="item in cards"
          :key="item.id"
          class="result-card"
          role="button"
          tabindex="0"
          @click="openDay(item.entryDate)"
          @keydown.enter="openDay(item.entryDate)"
        >
          <div class="card-head">
            <div class="card-date">
              <strong>{{ dayOfMonth(item.entryDate) }}</strong>
              <span>{{ dateLabel(item.entryDate) }}</span>
            </div>
            <div class="card-meta">
              <a-tag v-if="item.mood" color="blue">
                <span class="meta-icon">
                  <AppIcon :name="resolveMoodIcon(item.mood)" :size="13" />
                </span>
                {{ item.mood }}
              </a-tag>
              <a-tag v-for="tag in item.tags" :key="tag.id">
                <span class="meta-icon">
                  <AppIcon :name="resolveTagIcon(tag.name, tag.icon)" :size="13" />
                </span>
                {{ tag.name }}
              </a-tag>
              <a-tag v-for="city in citiesOf(item)" :key="city" color="green">
                <span class="meta-icon"><AppIcon name="lucide:map-pin" :size="12" /></span>
                {{ city }}
              </a-tag>
              <span class="muted">{{ item.photos.length }} 个素材</span>
            </div>
          </div>

          <p v-if="item.note" class="card-note">
            <template v-for="(part, index) in highlightParts(item.note)" :key="index">
              <mark v-if="part.hit">{{ part.text }}</mark>
              <span v-else>{{ part.text }}</span>
            </template>
          </p>
          <p v-else class="card-note muted">这一天没有留下文字</p>

          <div v-if="item.records?.length" class="card-records">
            <span v-for="record in item.records" :key="record.id" class="card-record">
              {{ recordLabel(record) }}
            </span>
          </div>

          <div v-if="item.matchedPhotos.length" class="card-captions">
            <p v-for="photo in item.matchedPhotos" :key="photo.id" class="caption-line">
              <span class="caption-label">{{ photo.mediaType === 'VIDEO' ? '视频' : '照片' }}</span>
              <template v-for="(part, index) in highlightParts(photo.caption, 220)" :key="index">
                <mark v-if="part.hit">{{ part.text }}</mark>
                <span v-else>{{ part.text }}</span>
              </template>
            </p>
          </div>

          <div v-if="item.photos.length" class="card-photos">
            <img
              v-for="photo in item.photos.slice(0, 6)"
              :key="photo.id"
              :src="photoApi.thumbnail(photo.id)"
              :alt="photo.caption || '照片'"
              loading="lazy"
            />
            <span v-if="item.photos.length > 6" class="more-photos">
              +{{ item.photos.length - 6 }}
            </span>
          </div>
        </article>
      </div>
      <a-empty
        v-else
        :description="hasFilters ? '没有找到匹配的这一天，换个词试试' : '还没有记录，先去写下今天吧'"
      />
    </a-spin>

    <div v-if="total > pageSize" class="pagination-row">
      <a-pagination
        :current="pageNumber"
        :page-size="pageSize"
        :total="total"
        show-less-items
        @change="onPageChange"
      />
    </div>
  </div>
</template>

<script setup>
import { message } from 'antdv-next'
import dayjs from 'dayjs'
import { computed, onActivated, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { photoApi, searchApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import { resolveMoodIcon, resolveTagIcon } from '@/store/icon'
import { moodNames } from '@/utils'

defineOptions({ name: 'Search' })

const route = useRoute()
const router = useRouter()
const store = useStore()

const loading = ref(false)
const entries = ref([])
const total = ref(0)
const pageNumber = ref(Number(route.query.page) || 1)
const pageSize = ref(20)
const renderedVersion = ref(-1)

const filters = reactive({
  keyword: route.query.keyword || '',
  mood: route.query.mood || undefined,
  tag: route.query.tag || '',
  city: route.query.city || '',
  semantic: route.query.semantic === '1',
  range:
    route.query.start && route.query.end
      ? [dayjs(route.query.start), dayjs(route.query.end)]
      : null,
})

const semanticEnabled = computed(() => Boolean(store.state.auth.settings?.semanticEnabled))
const semanticHint = computed(() =>
  semanticEnabled.value
    ? '开启后除了字面匹配，还会按「意思相近」找出记录，例如搜「海边」也能找到「沙滩」'
    : '当前暂未开启智能搜索（需要先启用 AI 总开关），暂时只能按关键词匹配',
)
const semanticMessage = ref('')
const embeddingInfo = ref(null)
const rebuilding = ref(false)

const moodOptions = computed(() =>
  moodNames((store.state.dict.groups.MOOD || []).map((item) => item.name)).map((name) => ({
    label: name,
    value: name,
  })),
)

const hasFilters = computed(() =>
  Boolean(
    filters.keyword.trim() ||
      filters.mood ||
      filters.tag.trim() ||
      filters.city.trim() ||
      filters.range?.length,
  ),
)

const cards = computed(() =>
  entries.value.map((item) => ({ ...item, matchedPhotos: matchedPhotos(item) })),
)

function recordLabel(record) {
  if (record.category === 'OVERTIME') return `加班 ${Number(record.amount || 0)} 天`
  if (record.category === 'COMP_LEAVE') return `调休 ${Number(record.amount || 0)} 天`
  const type = { MOVIE: '电影', TV: '剧集', ANIME: '动画', DOCUMENTARY: '纪录片' }[
    record.subType
  ] || '影视'
  return `${type}《${record.title || ''}》`
}

function matchedPhotos(item) {
  const keyword = filters.keyword.trim().toLowerCase()
  const photos = item.photos.filter((photo) => photo.caption || photo.aiKeywords?.length)
  if (!keyword) return photos.slice(0, 2)
  return photos
    .filter(
      (photo) =>
        (photo.caption || '').toLowerCase().includes(keyword) ||
        (photo.aiKeywords || []).some((word) => word.toLowerCase().includes(keyword)),
    )
    .slice(0, 3)
}

function highlightParts(text, limit = 600) {
  const raw = (text || '').slice(0, limit)
  const keyword = filters.keyword.trim()
  if (!keyword) return [{ text: raw, hit: false }]
  const lower = raw.toLowerCase()
  const needle = keyword.toLowerCase()
  const parts = []
  let cursor = 0
  let index = lower.indexOf(needle)
  while (index !== -1) {
    if (index > cursor) parts.push({ text: raw.slice(cursor, index), hit: false })
    parts.push({ text: raw.slice(index, index + keyword.length), hit: true })
    cursor = index + keyword.length
    index = lower.indexOf(needle, cursor)
  }
  if (cursor < raw.length) parts.push({ text: raw.slice(cursor), hit: false })
  return parts.length ? parts : [{ text: raw, hit: false }]
}

function dayOfMonth(value) {
  return String(Number(value.slice(8, 10)))
}

function citiesOf(item) {
  const cities = new Set()
  item.photos.forEach((photo) => {
    if (photo.city) cities.add(photo.city)
  })
  return [...cities].slice(0, 3)
}

function weekday(value) {
  return ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][dayjs(value).day()]
}

function dateLabel(value) {
  return `${dayjs(value).format('YYYY年M月')} · ${weekday(value)}`
}

async function load() {
  loading.value = true
  try {
    const range = filters.range?.length === 2 ? filters.range : null
    const data = await searchApi.run({
      keyword: filters.keyword,
      mood: filters.mood || null,
      tag: filters.tag.trim() || null,
      city: filters.city.trim() || null,
      semantic: Boolean(filters.semantic && semanticEnabled.value),
      start: range ? range[0].format('YYYY-MM-DD') : null,
      end: range ? range[1].format('YYYY-MM-DD') : null,
      page: { pageNumber: pageNumber.value, pageSize: pageSize.value },
    })
    entries.value = data.list || []
    total.value = data.totalRow || 0
    const meta = data.meta || {}
    semanticMessage.value =
      meta.mode === 'hybrid'
        ? `智能 + 关键词混合排序：按意思命中 ${meta.vectorHit ?? 0} 天，关键词命中 ${meta.keywordHit ?? 0} 天`
        : meta.message || ''
    renderedVersion.value = store.state.app.dataVersion.entries
  } finally {
    loading.value = false
  }
}

async function loadEmbeddingStatus() {
  if (!semanticEnabled.value) return
  try {
    embeddingInfo.value = await searchApi.embeddingStatus()
  } catch {
    embeddingInfo.value = null
  }
}

async function rebuildEmbedding() {
  rebuilding.value = true
  try {
    const result = await searchApi.embeddingRebuild()
    message.success(`${result.queued} 条记录已加入整理，稍后自动生效`)
    setTimeout(loadEmbeddingStatus, 4000)
  } catch {
    // 失败提示由 axios 拦截器统一展示
  } finally {
    rebuilding.value = false
  }
}

function syncQuery() {
  const range = filters.range?.length === 2 ? filters.range : null
  router.replace({
    path: route.path,
    query: {
      keyword: filters.keyword.trim() || undefined,
      mood: filters.mood || undefined,
      tag: filters.tag.trim() || undefined,
      city: filters.city.trim() || undefined,
      semantic: filters.semantic ? '1' : undefined,
      start: range ? range[0].format('YYYY-MM-DD') : undefined,
      end: range ? range[1].format('YYYY-MM-DD') : undefined,
      page: pageNumber.value > 1 ? pageNumber.value : undefined,
    },
  })
}

function applyFilters() {
  pageNumber.value = 1
  syncQuery()
  load()
}

function resetFilters() {
  filters.keyword = ''
  filters.mood = undefined
  filters.tag = ''
  filters.city = ''
  filters.range = null
  applyFilters()
}

function onPageChange(page) {
  pageNumber.value = page
  syncQuery()
  load()
}

function syncFromQuery() {
  const keyword = route.query.keyword || ''
  const mood = route.query.mood || undefined
  const tag = route.query.tag || ''
  const city = route.query.city || ''
  const semantic = route.query.semantic === '1'
  const start = route.query.start || ''
  const end = route.query.end || ''
  const currentStart = filters.range?.[0]?.format('YYYY-MM-DD') || ''
  const currentEnd = filters.range?.[1]?.format('YYYY-MM-DD') || ''
  if (
    keyword === filters.keyword &&
    mood === filters.mood &&
    tag === filters.tag &&
    city === filters.city &&
    semantic === filters.semantic &&
    start === currentStart &&
    end === currentEnd
  ) {
    return false
  }
  filters.keyword = keyword
  filters.mood = mood
  filters.tag = tag
  filters.city = city
  filters.semantic = semantic
  filters.range = start && end ? [dayjs(start), dayjs(end)] : null
  pageNumber.value = Number(route.query.page) || 1
  return true
}

function openDay(date) {
  router.push({ path: '/Main/Today', query: { date } })
}

onMounted(() => {
  if (syncFromQuery()) pageNumber.value = Number(route.query.page) || 1
  load()
  loadEmbeddingStatus()
})

onActivated(() => {
  if (syncFromQuery()) {
    load()
    return
  }
  if (renderedVersion.value !== store.state.app.dataVersion.entries) load()
})
</script>

<style scoped lang="less">
.search-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

.search-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.search-input {
  flex: 1;
  min-width: 0;
}

.search-bar {
  display: flex;
  gap: 8px;
  max-width: 720px;
}

.filter-row {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}

.search-tip {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
}

.semantic-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 4px;
  font-size: 13px;
  color: var(--app-text-2);
  cursor: pointer;
  user-select: none;
}

.semantic-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
}

.result-count {
  margin: 0 0 10px;
  font-size: 13px;
}

.result-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.result-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-bg-container);
  cursor: pointer;
  transition: border-color 0.2s, transform 0.2s;

  &:hover {
    border-color: var(--app-primary);
    transform: translateY(-1px);
  }
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.card-date {
  display: flex;
  align-items: baseline;
  gap: 8px;

  strong {
    font-size: 24px;
    color: var(--app-text-1);
  }

  span {
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.card-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 12px;
}

.meta-icon {
  display: inline-flex;
  align-items: center;
  margin-right: 2px;
  vertical-align: -2px;
}

.card-note {
  margin: 0;
  font-size: 14px;
  line-height: 1.7;
  color: var(--app-text-1);
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.card-records {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.card-record {
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 12px;
  line-height: 18px;
}

.card-captions {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.caption-line {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-2);
}

.caption-label {
  margin-right: 6px;
  padding: 0 6px;
  border-radius: var(--radius-pill);
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 10px;
}

mark {
  padding: 0 2px;
  border-radius: 3px;
  background: var(--app-primary-weak);
  color: var(--app-primary);
}

.card-photos {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;

  img {
    width: 68px;
    height: 68px;
    border-radius: 8px;
    object-fit: cover;
    background: var(--app-bg-elevated);
  }
}

.more-photos {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 68px;
  height: 68px;
  border-radius: 8px;
  background: var(--app-bg-elevated);
  color: var(--app-text-3);
  font-size: 12px;
}

.pagination-row {
  display: flex;
  justify-content: center;
}

@media (max-width: 768px) {
  .search-bar {
    max-width: none;
    width: 100%;
  }

  .filter-row {
    flex-direction: column;
    align-items: stretch;

    :deep(.ant-picker),
    :deep(.ant-select),
    :deep(.ant-input-affix-wrapper),
    :deep(.ant-btn) {
      width: 100% !important;
    }
  }

  .result-card {
    padding: 12px;
  }

  .card-date strong {
    font-size: 20px;
  }

  .card-photos img,
  .more-photos {
    width: 56px;
    height: 56px;
  }
}
</style>
