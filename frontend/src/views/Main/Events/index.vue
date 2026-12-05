<template>
  <div class="page events-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">事件</h2>
        <p class="page-subtitle">
          把相邻几天里较集中的活动串成一段事件，事件名由 AI 归纳；长期日常记录不会强行合并。
        </p>
      </div>
      <div class="head-actions">
        <a-tooltip :title="refreshHint">
          <a-button :loading="refreshing" @click="load(true)">重新归纳</a-button>
        </a-tooltip>
        <a-tooltip title="跳到今天页，继续记录今天">
          <a-button type="primary" @click="router.push('/Main/Today')">记今天</a-button>
        </a-tooltip>
      </div>
    </div>

    <section class="surface filter-card">
      <div class="filter-row">
        <a-button
          v-for="preset in presets"
          :key="preset.label"
          size="small"
          :title="`查看${preset.label}的事件`"
          @click="applyPreset(preset)"
        >
          {{ preset.label }}
        </a-button>
        <a-range-picker v-model:value="range" format="YYYY-MM-DD" />
        <a-button type="primary" title="按当前范围重新聚合事件" @click="load(false)">
          应用
        </a-button>
      </div>
      <p class="muted events-tip">
        整理规则：相邻记录间隔不超过 3 天，且城市一致或相距不超过 150 公里；单个事件最多 21 天，长期日常记录不会被强行合并；单日里照片较多、文字较长或带「事件」标签的记录也会单独成段。
      </p>
    </section>

    <a-alert
      v-if="notice"
      type="info"
      show-icon
      :message="notice"
      class="events-alert"
    />

    <a-spin :spinning="loading">
      <div v-if="events.length" class="event-list">
        <article v-for="event in events" :key="event.signature" class="event-card">
          <div class="event-head">
            <div class="event-title-row">
              <h3 class="event-title">{{ event.title }}</h3>
              <a-tag :color="event.source === 'ai' ? 'blue' : 'default'">
                {{ event.source === 'ai' ? 'AI 归纳' : '规则标题' }}
              </a-tag>
            </div>
            <div class="event-meta">
              <span class="event-range">{{ rangeLabel(event) }}</span>
              <a-tag v-for="city in event.cities" :key="city" color="green">
                <span class="meta-icon"><AppIcon name="lucide:map-pin" :size="12" /></span>
                {{ city }}
              </a-tag>
              <span class="muted">{{ event.dayCount }} 天 · {{ event.photoCount }} 个素材</span>
            </div>
          </div>

          <div class="event-body">
            <div
              v-if="event.coverPhotoId && !coverErrors[event.coverPhotoId]"
              class="event-cover"
              role="button"
              tabindex="0"
              title="查看这段事件的封面大图"
              @click="openCover(event)"
              @keydown.enter="openCover(event)"
            >
              <img
                :src="photoApi.thumbnail(event.coverPhotoId)"
                alt="事件封面"
                loading="lazy"
                @error="coverErrors[event.coverPhotoId] = true"
              />
            </div>
            <div v-else class="event-cover placeholder" title="暂无可用封面">
              <AppIcon name="lucide:image-off" :size="22" />
            </div>
            <div class="event-copy">
              <p v-if="event.summary" class="event-summary">{{ event.summary }}</p>
              <p v-else class="event-summary muted">这段事件还没有一句话说明</p>
              <div class="day-chips">
                <a-tooltip
                  v-for="day in event.days"
                  :key="day.date"
                  :title="day.note ? `打开 ${day.date}：${day.note.slice(0, 40)}` : `打开 ${day.date}`"
                >
                  <button type="button" class="day-chip" @click="openDay(day.date)">
                    {{ shortDate(day.date) }}
                    <span v-if="day.photoCount" class="chip-count">{{ day.photoCount }}</span>
                  </button>
                </a-tooltip>
              </div>
              <a-button
                type="link"
                size="small"
                class="expand-btn"
                :title="expanded[event.signature] ? '收起这天的明细' : '展开每天的文字与照片'"
                @click="toggleExpand(event.signature)"
              >
                {{ expanded[event.signature] ? '收起明细' : `展开 ${event.days.length} 天明细` }}
              </a-button>
            </div>
          </div>

          <div v-if="expanded[event.signature]" class="event-days">
            <div v-for="day in event.days" :key="day.date" class="event-day">
              <button
                type="button"
                class="event-day-date"
                :title="`打开 ${day.date} 的记录`"
                @click="openDay(day.date)"
              >
                {{ day.date }}
              </button>
              <p class="event-day-note" :class="{ empty: !day.note }">
                {{ day.note || '这一天没有留下文字' }}
              </p>
              <div v-if="day.photoIds.length" class="event-day-photos">
                <img
                  v-for="(photoId, index) in day.photoIds"
                  :key="photoId"
                  :src="photoApi.thumbnail(photoId)"
                  alt="照片"
                  loading="lazy"
                  title="点击查看大图"
                  @click="openPhotos(day.photoIds, index)"
                />
              </div>
            </div>
          </div>
        </article>
      </div>
      <a-empty
        v-else
        description="这段时间没有明显的连续事件；长期日常记录不会被强行合并，换一段旅行或活动密集的日子试试"
      />
    </a-spin>

    <PhotoViewer v-model:open="viewerOpen" :photos="viewerPhotos" :start-index="viewerIndex" />
  </div>
</template>

<script setup>
import dayjs from 'dayjs'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { message } from 'antdv-next'

import { eventApi, photoApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import PhotoViewer from '@/components/PhotoViewer.vue'

defineOptions({ name: 'Events' })

const router = useRouter()

const loading = ref(false)
const refreshing = ref(false)
const events = ref([])
const notice = ref('')
const aiEnabled = ref(false)
const range = ref([dayjs().subtract(89, 'day'), dayjs()])
const expanded = reactive({})
const coverErrors = reactive({})

const viewerOpen = ref(false)
const viewerPhotos = ref([])
const viewerIndex = ref(0)

const presets = [
  { label: '近 30 天', days: 30 },
  { label: '近 90 天', days: 90 },
  { label: '今年', startOfYear: true },
]

const refreshHint = computed(() =>
  aiEnabled.value
    ? '清掉当前范围已生成的事件名，重新让 AI 归纳（可能需要一些时间）'
    : 'AI 总开关未开启，会按地点与天数生成规则标题；开启 AI 后可重新归纳',
)

function rangePayload() {
  if (!range.value || range.value.length !== 2) {
    return { start: dayjs().subtract(89, 'day').format('YYYY-MM-DD'), end: dayjs().format('YYYY-MM-DD') }
  }
  return {
    start: range.value[0].format('YYYY-MM-DD'),
    end: range.value[1].format('YYYY-MM-DD'),
  }
}

async function load(refresh = false) {
  if (refresh) refreshing.value = true
  else loading.value = true
  try {
    const data = await eventApi.list({ ...rangePayload(), refresh })
    events.value = data.events || []
    aiEnabled.value = Boolean(data.aiEnabled)
    const parts = []
    if (data.message) parts.push(data.message)
    if (refresh && data.generated) parts.push(`已重新归纳 ${data.generated} 段事件`)
    notice.value = parts.join('；')
    if (refresh) message.success(data.generated ? `已归纳 ${data.generated} 段事件` : '事件已刷新')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

function applyPreset(preset) {
  const end = dayjs()
  const start = preset.startOfYear ? end.startOf('year') : end.subtract(preset.days - 1, 'day')
  range.value = [start, end]
  load(false)
}

function rangeLabel(event) {
  if (event.startDate === event.endDate) return event.startDate
  return `${event.startDate} — ${event.endDate}`
}

function shortDate(value) {
  return dayjs(value).format('M/D')
}

function toggleExpand(signature) {
  expanded[signature] = !expanded[signature]
}

function openDay(date) {
  router.push({ path: '/Main/Today', query: { date } })
}

function toViewerPhotos(photoIds) {
  return photoIds.map((id) => ({
    id,
    mediaType: 'IMAGE',
    caption: '',
    geoState: 'none',
  }))
}

function openPhotos(photoIds, index) {
  viewerPhotos.value = toViewerPhotos(photoIds)
  viewerIndex.value = index
  viewerOpen.value = true
}

function openCover(event) {
  if (!event.coverPhotoId) return
  viewerPhotos.value = toViewerPhotos([event.coverPhotoId])
  viewerIndex.value = 0
  viewerOpen.value = true
}

onMounted(() => load(false))
</script>

<style scoped lang="less">
.events-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.filter-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}

.events-tip {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.7;
}

.events-alert {
  margin: 0;
}

.event-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.event-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--app-border);
  border-radius: 16px;
  background: var(--app-bg-container);
}

.event-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.event-title-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.event-title {
  margin: 0;
  font-size: 18px;
  color: var(--app-text-1);
}

.event-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
}

.event-range {
  font-size: 12px;
  color: var(--app-text-2);
}

.event-body {
  display: flex;
  gap: 14px;
  align-items: flex-start;
}

.event-cover {
  width: 120px;
  height: 90px;
  flex: none;
  border-radius: 10px;
  overflow: hidden;
  background: var(--app-bg-elevated);
  cursor: zoom-in;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  &.placeholder {
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--app-text-3);
    cursor: default;
  }
}

.event-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.event-summary {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--app-text-1);
}

.day-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.day-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 9px;
  border: 1px solid var(--app-border);
  border-radius: 999px;
  background: var(--app-bg-body);
  color: var(--app-text-2);
  font-size: 12px;
  cursor: pointer;

  &:hover {
    border-color: var(--app-primary);
    color: var(--app-primary);
  }
}

.chip-count {
  font-size: 10px;
  color: var(--app-text-3);
}

.expand-btn {
  align-self: flex-start;
  padding: 0;
  height: auto;
}

.event-days {
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-top: 1px dashed var(--app-border);
  padding-top: 10px;
}

.event-day {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.event-day-date {
  flex: none;
  padding: 2px 8px;
  border: none;
  border-radius: 6px;
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 12px;
  cursor: pointer;
}

.event-day-note {
  flex: 1;
  min-width: 160px;
  margin: 0;
  font-size: 13px;
  color: var(--app-text-1);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;

  &.empty {
    color: var(--app-text-3);
  }
}

.event-day-photos {
  display: flex;
  gap: 4px;

  img {
    width: 44px;
    height: 44px;
    border-radius: 8px;
    object-fit: cover;
    background: var(--app-bg-elevated);
    cursor: zoom-in;
  }
}

.meta-icon {
  display: inline-flex;
  align-items: center;
  margin-right: 2px;
  vertical-align: -2px;
}

@media (max-width: 768px) {
  .head-actions {
    width: 100%;

    :deep(.ant-btn) {
      flex: 1;
    }
  }

  .filter-row {
    flex-direction: column;
    align-items: stretch;

    :deep(.ant-picker),
    :deep(.ant-btn) {
      width: 100% !important;
    }
  }

  .event-card {
    padding: 12px;
  }

  .event-body {
    flex-direction: column;
  }

  .event-cover {
    width: 100%;
    height: 150px;
  }

  .event-day-note {
    flex: 1 1 100%;
    order: 3;
    white-space: normal;
  }

  .event-day-photos {
    margin-left: auto;
  }
}
</style>
