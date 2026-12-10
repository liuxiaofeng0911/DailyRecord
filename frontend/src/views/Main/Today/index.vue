<template>
  <div class="page today-page">
    <header class="today-header">
      <div class="date-block">
        <a-date-picker
          :value="dateValue"
          :allow-clear="false"
          format="YYYY-MM-DD"
          @change="onDateChange"
        />
        <span class="relative">{{ relativeDay(date) }}</span>
        <span v-if="streak > 0" class="chip">连续记录 {{ streak }} 天</span>
      </div>
      <div class="header-actions">
        <a-tooltip title="查看这一天保存后产生的字段修改记录">
          <a-button @click="historyOpen = true">修改记录</a-button>
        </a-tooltip>
        <RefreshButton :last-updated="lastUpdated" :loading="loading" @refresh="manualRefresh" />
        <a-tooltip title="删除这一天的文字、心情、标签、生活记录与封面，照片会保留">
          <a-button :disabled="!entry" @click="removeEntry">删除当天</a-button>
        </a-tooltip>
        <a-tooltip title="保存记录（快捷键 Ctrl/Cmd + S）">
          <a-button type="primary" :loading="saving" @click="save">保存</a-button>
        </a-tooltip>
      </div>
    </header>

    <a-spin :spinning="loading">
      <div class="page-sections">
        <section class="surface note-card">
          <a-textarea
            v-model:value="note"
            class="note-input"
            placeholder="今天想记住什么？"
            :auto-size="{ minRows: 6, maxRows: 16 }"
            :maxlength="5000"
            show-count
          />
          <div class="note-actions">
            <a-tooltip :title="draftHint">
              <a-button size="small" :loading="draftLoading" :disabled="!aiEnabled" @click="generateDraft">
                AI 生成今日草稿
              </a-button>
            </a-tooltip>
            <span class="muted draft-tip">
              草稿只是开头：填入文本框后可随意删改，改完再点「保存」，不会自动写库。
            </span>
          </div>
        </section>

        <section class="surface life-card">
          <div class="row-between section-head">
            <div>
              <strong>生活记录</strong>
              <span class="muted life-hint">加班、调休与影视，可选填，和正文一起保存</span>
            </div>
            <span class="muted life-hint">按制度折算后填天数</span>
          </div>

          <div class="life-block">
            <button
              type="button"
              class="life-head"
              :title="lifeOpen.overtime ? '收起加班填写区' : '展开加班填写区'"
              @click="toggleLife('overtime')"
            >
              <span class="life-name">加班</span>
              <span class="life-summary" :class="{ empty: !overtimeOn }">{{ overtimeSummary }}</span>
              <span class="life-toggle">{{ lifeOpen.overtime ? '收起' : '展开' }}</span>
            </button>
            <div v-show="lifeOpen.overtime" class="life-body">
              <div class="life-row">
                <a-tooltip title="打开后填写当天加班天数；关闭并保存会删除当天加班记录">
                  <label class="life-switch">
                    <a-switch v-model:checked="overtimeOn" size="small" />
                    <span>是否加班</span>
                  </label>
                </a-tooltip>
                <a-input-number
                  v-model:value="overtimeDays"
                  :min="0.5"
                  :max="2"
                  :step="0.5"
                  :precision="1"
                  :disabled="!overtimeOn"
                  addon-after="天"
                  style="width: 140px"
                  title="按公司制度折算后的加班天数，0.5 天步长"
                />
                <span class="life-rule">工作日满 4h = 0.5 天，周末满 7h = 1 天</span>
              </div>
              <a-input
                v-model:value="overtimeNote"
                :disabled="!overtimeOn"
                :maxlength="2000"
                placeholder="加班备注，可选（例如项目上线）"
                title="补充说明加班做了什么，可留空"
              />
            </div>
          </div>

          <div class="life-block">
            <button
              type="button"
              class="life-head"
              :title="lifeOpen.comp ? '收起调休填写区' : '展开调休填写区'"
              @click="toggleLife('comp')"
            >
              <span class="life-name">调休</span>
              <span class="life-summary" :class="{ empty: !compOn }">{{ compSummary }}</span>
              <span class="life-toggle">{{ lifeOpen.comp ? '收起' : '展开' }}</span>
            </button>
            <div v-show="lifeOpen.comp" class="life-body">
              <div class="life-row">
                <a-tooltip title="打开后填写当天调休天数；调休会消耗加班额度，关闭并保存会删除当天调休记录">
                  <label class="life-switch">
                    <a-switch v-model:checked="compOn" size="small" />
                    <span>是否调休</span>
                  </label>
                </a-tooltip>
                <a-input-number
                  v-model:value="compDays"
                  :min="0.5"
                  :max="2"
                  :step="0.5"
                  :precision="1"
                  :disabled="!compOn"
                  addon-after="天"
                  style="width: 140px"
                  title="当天调休天数，0.5 天步长"
                />
              </div>
              <a-input
                v-model:value="compTitle"
                :disabled="!compOn"
                :maxlength="200"
                placeholder="调休事由，可选（例如项目上线调休）"
                title="填写调休原因，可留空"
              />
            </div>
          </div>

          <div class="life-block">
            <button
              type="button"
              class="life-head"
              :title="lifeOpen.media ? '收起影视填写区' : '展开影视填写区'"
              @click="toggleLife('media')"
            >
              <span class="life-name">影视</span>
              <span class="life-summary" :class="{ empty: !mediaItems.length }">{{ mediaSummary }}</span>
              <span class="life-toggle">{{ lifeOpen.media ? '收起' : '展开' }}</span>
            </button>
            <div v-show="lifeOpen.media" class="life-body">
              <div v-if="mediaItems.length" class="media-list">
                <div v-for="(item, index) in mediaItems" :key="index" class="media-item">
                  <div class="media-row">
                    <a-input
                      v-model:value="item.title"
                      :maxlength="200"
                      placeholder="影视名称"
                      title="填写电影、剧集、动画或纪录片名称"
                    />
                    <a-select
                      v-model:value="item.subType"
                      :options="mediaTypeOptions"
                      style="width: 110px"
                      title="选择影视类型"
                    />
                    <a-rate
                      v-model:value="item.rating"
                      :count="5"
                      title="评分 1-5 星，可留空"
                    />
                    <a-button
                      danger
                      type="text"
                      size="small"
                      title="移除这条影视记录"
                      @click="removeMedia(index)"
                    >
                      移除
                    </a-button>
                  </div>
                  <a-textarea
                    v-model:value="item.note"
                    :maxlength="2000"
                    :auto-size="{ minRows: 1, maxRows: 4 }"
                    placeholder="感受 / 影评，可选"
                    title="写下观看感受或影评，可留空"
                  />
                </div>
              </div>
              <a-empty v-else description="还没有添加影视作品" />
              <a-tooltip title="添加一条影视记录；同一天可以添加多部">
                <a-button size="small" class="media-add" @click="addMedia">添加影视</a-button>
              </a-tooltip>
            </div>
          </div>
        </section>

        <section class="surface meta-card">
          <div class="meta-item">
            <span class="meta-label">心情</span>
            <a-select
              v-model:value="mood"
              :options="moodOptions"
              :filter-option="filterMoodOption"
              show-search
              placeholder="选择或输入心情"
              allow-clear
              style="min-width: 180px"
              @search="onMoodSearch"
              @change="onMoodChange"
            >
              <template #optionRender="{ option }">
                <span class="mood-option">
                  <AppIcon :name="resolveMoodIcon(option.value)" :size="16" />
                  {{ option.label }}
                </span>
              </template>
            </a-select>
          </div>
          <div class="meta-item grow tag-item">
            <span class="meta-label">标签</span>
            <div class="tag-field">
              <a-select
                v-model:value="tags"
                mode="tags"
                :options="tagOptions"
                :token-separators="[',', '，', ' ']"
                placeholder="输入后回车，或选择下方常用标签"
                style="width: 100%"
                :max-tag-count="8"
              />
              <div v-if="recentTags.length" class="tag-quick">
                <span class="quick-label">常用</span>
                <button
                  v-for="tag in recentTags"
                  :key="tag.id"
                  type="button"
                  class="tag-chip"
                  :class="{ active: tags.includes(tag.name) }"
                  :title="`快速切换标签「${tag.name}」`"
                  @click="toggleTag(tag.name)"
                >
                  <AppIcon :name="resolveTagIcon(tag.name)" :size="13" />
                  {{ tag.name }}
                  <em v-if="tag.uses > 1">{{ tag.uses }}</em>
                </button>
              </div>
            </div>
          </div>
        </section>

        <section class="surface photo-card">
          <div class="row-between">
            <div>
              <strong>照片与视频</strong>
              <span class="muted photo-hint">共 {{ photos.length }} 个素材</span>
            </div>
            <div class="photo-actions">
              <a-tooltip :title="aiCaptionHint">
                <label class="ai-toggle">
                  <a-switch
                    size="small"
                    :checked="aiCaption"
                    :loading="aiSaving"
                    @change="toggleAiCaption"
                  />
                  <span>AI 注释</span>
                </label>
              </a-tooltip>
              <a-tooltip title="上传照片或视频，可多选，也支持直接粘贴截图">
                <a-button :loading="uploading" :disabled="uploading" @click="triggerUpload">
                  上传
                </a-button>
              </a-tooltip>
              <a-tooltip v-if="mobile" title="调用摄像头直接拍摄">
                <a-button :disabled="uploading" @click="triggerCamera">拍照</a-button>
              </a-tooltip>
              <a-tooltip :title="immichHint">
                <a-button @click="openImmich">从照片库导入</a-button>
              </a-tooltip>
              <a-tooltip
                title="批量选择旧照片，按拍摄时间自动归到当天；读不到时间的可批量指定日期，并自动补 AI 注释"
              >
                <a-button @click="backfillOpen = true">回填旧照片</a-button>
              </a-tooltip>
              <a-tooltip :title="`回收站保留 ${trashKeepDays} 天，期间可恢复或彻底删除`">
                <a-button @click="trashOpen = true">
                  回收站<span v-if="trashCount" class="trash-count">{{ trashCount }}</span>
                </a-button>
              </a-tooltip>
            </div>
          </div>
          <p class="muted paste-hint">
            支持 JPG/PNG/WebP/GIF/HEIC/AVIF 与常见视频；照片/视频单个文件不超过
            {{ uploadMaxMb }}MB；可直接 Ctrl/Cmd+V 粘贴截图
          </p>
          <div v-if="uploading" class="upload-progress">
            <a-progress :percent="uploadPercent" size="small" />
          </div>

          <PhotoGrid
            v-if="photos.length"
            :photos="photos"
            editable
            class="photo-grid-block"
            @cover="setCover"
            @remove="removePhoto"
          />
          <a-empty v-else description="还没有照片，先记录一下今天吧" />

          <div v-if="captionPhotos.length" class="ai-notes">
            <button
              type="button"
              class="ai-notes-head"
              :title="aiNotesOpen ? '收起 AI 照片注释' : '展开 AI 照片注释'"
              @click="aiNotesOpen = !aiNotesOpen"
            >
              <strong>AI 照片注释</strong>
              <span class="muted">{{ captionPhotos.length }} 条</span>
              <span class="ai-notes-toggle">{{ aiNotesOpen ? '收起' : '展开' }}</span>
            </button>
            <div v-if="aiNotesOpen" class="ai-notes-list">
              <div v-for="photo in captionPhotos" :key="photo.id" class="ai-note-row">
                <span class="ai-note-label">
                  {{ photo.mediaType === 'VIDEO' ? '视频' : '照片' }}
                </span>
                <div class="ai-note-body">
                  <p v-if="photo.place || photo.city" class="ai-note-place">
                    <AppIcon name="lucide:map-pin" :size="12" />
                    {{ photo.place || photo.city }}
                  </p>
                  <p v-if="photo.timeUnknown" class="ai-note-place">
                    <AppIcon name="lucide:clock" :size="12" />
                    时间未知（只知日期）
                  </p>
                  <p class="ai-note-text">{{ photo.caption || '（无描述）' }}</p>
                  <div v-if="photo.aiKeywords?.length" class="ai-note-tags">
                    <button
                      v-for="keyword in photo.aiKeywords"
                      :key="keyword"
                      type="button"
                      class="ai-keyword"
                      :title="`搜索包含「${keyword}」的记录`"
                      @click.stop="openKeyword(keyword)"
                    >
                      #{{ keyword }}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <input
            ref="fileInput"
            type="file"
            accept="image/*,video/*,.heic,.heif,.avif,.mp4,.mov,.m4v,.webm,.mkv,.avi,.3gp"
            multiple
            hidden
            @change="onFilesSelected"
          />
          <input
            ref="cameraInput"
            type="file"
            accept="image/*,video/*"
            capture="environment"
            hidden
            @change="onFilesSelected"
          />
        </section>
      </div>
    </a-spin>

    <a-modal
      v-model:open="immichOpen"
      title="从照片库选择照片"
      :width="mobile ? '92%' : '760px'"
      :footer="null"
    >
      <a-spin :spinning="immichLoading">
        <p class="muted immich-tip">
          照片库里通常已经有手机自动备份的照片。这里可以直接挑当天已有的照片加入记录，
          不用再上传一次；如果照片还没进照片库，请用「上传」。
        </p>
        <a-alert
          v-if="immichMessage"
          :message="immichMessage"
          type="info"
          show-icon
          style="margin-bottom: 12px"
        />
        <div v-if="immichAssets.length" class="immich-grid">
          <label
            v-for="asset in immichAssets"
            :key="asset.id"
            class="immich-item"
            :class="{ selected: selectedAssets.includes(asset.id), imported: asset.imported }"
          >
            <input
              v-model="selectedAssets"
              type="checkbox"
              :value="asset.id"
              :disabled="asset.imported"
            />
            <div class="immich-thumb">
              <img :src="immichThumb(asset.id)" :alt="asset.originalFileName" loading="lazy" />
            </div>
            <span class="immich-name">{{ asset.originalFileName || asset.id.slice(0, 8) }}</span>
            <span v-if="asset.imported" class="immich-flag">已导入</span>
          </label>
        </div>
        <a-empty v-else description="这一天在照片库里没有找到照片" />
        <div class="row-between" style="margin-top: 16px">
          <span class="muted">已选 {{ selectedAssets.length }} 张</span>
          <a-button
            type="primary"
            :disabled="!selectedAssets.length"
            :loading="immichImporting"
            :title="`把已选的 ${selectedAssets.length} 张照片加入当天记录`"
            @click="importSelected"
          >
            导入所选
          </a-button>
        </div>
      </a-spin>
    </a-modal>

    <HistoryDrawer v-model:open="historyOpen" :date="date" />
    <TrashDrawer v-model:open="trashOpen" @changed="onTrashChanged" />
    <BackfillDrawer v-model:open="backfillOpen" @changed="onBackfillChanged" />
  </div>
</template>

<script setup>
import { Modal, message } from 'antdv-next'
import dayjs from 'dayjs'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { authApi, entryApi, immichApi, photoApi, tagApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import BackfillDrawer from '@/components/BackfillDrawer.vue'
import PhotoGrid from '@/components/PhotoGrid.vue'
import HistoryDrawer from '@/components/HistoryDrawer.vue'
import RefreshButton from '@/components/RefreshButton.vue'
import TrashDrawer from '@/components/TrashDrawer.vue'
import { resolveMoodIcon, resolveTagIcon } from '@/store/icon'
import { buildMoodGroups, draftKey, moodNames, relativeDay, today } from '@/utils'

defineOptions({ name: 'Today' })

const route = useRoute()
const router = useRouter()
const store = useStore()

const date = ref(route.query.date || today())
const entry = ref(null)
const photos = ref([])
const note = ref('')
const mood = ref(null)
const tags = ref([])
const streak = ref(0)
const overtimeOn = ref(false)
const overtimeDays = ref(0.5)
const overtimeNote = ref('')
const overtimeId = ref(null)
const compOn = ref(false)
const compDays = ref(0.5)
const compTitle = ref('')
const compId = ref(null)
const mediaItems = ref([])
const lifeOpen = ref({ overtime: false, comp: false, media: false })
const loading = ref(false)
const saving = ref(false)
const uploading = ref(false)
const uploadPercent = ref(0)
const fileInput = ref(null)
const cameraInput = ref(null)
const dirty = ref(false)
const lastUpdated = ref(null)
const historyOpen = ref(false)
const trashOpen = ref(false)
const trashCount = ref(0)
const backfillOpen = ref(false)
const draftLoading = ref(false)
const tagOptions = ref([])
const recentTags = ref([])
const moodSearch = ref('')

const immichOpen = ref(false)
const immichLoading = ref(false)
const immichImporting = ref(false)
const immichMessage = ref('')
const immichAssets = ref([])
const selectedAssets = ref([])

const dateValue = computed(() => dayjs(date.value))
const mobile = computed(() => store.state.app.mobile)
const uploadMaxMb = computed(() => store.state.auth.settings?.uploadMaxMb || 200)
const trashKeepDays = computed(() => store.state.auth.settings?.trashKeepDays || 30)
const aiCaption = computed(() => store.state.auth.userInfo?.aiCaptionEnabled !== false)
const aiEnabled = computed(() => Boolean(store.state.auth.settings?.aiEnabled))
const overtimeSummary = computed(() =>
  overtimeOn.value ? `加班 ${overtimeDays.value} 天` : '未记录',
)
const compSummary = computed(() => (compOn.value ? `调休 ${compDays.value} 天` : '未记录'))
const mediaSummary = computed(() =>
  mediaItems.value.length ? `已添加 ${mediaItems.value.length} 部` : '未记录',
)
const mediaTypeOptions = computed(() => {
  const options = store.getters['dict/options']('RECORD_SUB_TYPE') || []
  return options.length
    ? options
    : [
        { label: '电影', value: 'MOVIE' },
        { label: '剧集', value: 'TV' },
        { label: '动画', value: 'ANIME' },
        { label: '纪录片', value: 'DOCUMENTARY' },
      ]
})
const draftHint = computed(() =>
  aiEnabled.value
    ? '把当天照片的 AI 注释汇总成 2-4 句话填进文本框；你改完再点保存，原正文不会被自动覆盖'
    : 'AI 总开关未开启，开启后才能用照片注释生成草稿',
)
const aiCaptionHint = computed(() =>
  aiCaption.value
    ? '开启后，上传的照片和视频会自动生成一句描述与关键词，在照片下方折叠展示，不写入正文；由本机 AI 处理，可能较慢'
    : '已关闭：上传后不会自动生成描述，可稍后在时间线里补注释',
)
const aiNotesOpen = ref(!store.state.app.mobile)
const captionPhotos = computed(() =>
  photos.value.filter((photo) => photo.caption || photo.aiKeywords?.length),
)
const immichHint = '把照片库里当天已有的照片直接加入记录，适合手机已自动备份的照片；普通上传请用左侧「上传」'
const aiSaving = ref(false)

async function toggleAiCaption(value) {
  aiSaving.value = true
  try {
    const data = await authApi.aiCaption(value)
    store.commit('auth/setUserInfo', {
      ...store.state.auth.userInfo,
      aiCaptionEnabled: data.aiCaptionEnabled,
    })
    message.success(data.aiCaptionEnabled ? '已开启 AI 自动注释' : '已关闭 AI 自动注释')
  } finally {
    aiSaving.value = false
  }
}
const dictMoods = computed(() => (store.state.dict.groups.MOOD || []).map((item) => item.name))
const moodOptions = computed(() => {
  const groups = buildMoodGroups(dictMoods.value)
  const text = moodSearch.value.trim()
  if (text && !moodNames(dictMoods.value).includes(text)) {
    return [{ label: '自定义', options: [{ value: text, label: `使用「${text}」` }] }, ...groups]
  }
  return groups
})

function filterMoodOption(input, option) {
  if (!input) return true
  return String(option?.label ?? option?.value ?? '')
    .toLowerCase()
    .includes(input.toLowerCase())
}

function onMoodSearch(value) {
  moodSearch.value = value || ''
}

/* 自定义心情直接写库，长度与 daily_entry.mood 字段保持一致 */
function onMoodChange(value) {
  moodSearch.value = ''
  if (typeof value !== 'string') return
  const text = value.trim().slice(0, 32)
  if (text !== value) mood.value = text || null
}

function toggleTag(name) {
  tags.value = tags.value.includes(name)
    ? tags.value.filter((item) => item !== name)
    : [...tags.value, name]
}

function toggleLife(key) {
  lifeOpen.value = { ...lifeOpen.value, [key]: !lifeOpen.value[key] }
}

function addMedia() {
  mediaItems.value = [
    ...mediaItems.value,
    { id: null, title: '', subType: 'MOVIE', rating: 0, note: '' },
  ]
}

function removeMedia(index) {
  mediaItems.value = mediaItems.value.filter((_, itemIndex) => itemIndex !== index)
}

let applyingRecords = false

function applyRecords(records = []) {
  applyingRecords = true
  nextTick(() => {
    applyingRecords = false
  })
  const overtime = records.find((item) => item.category === 'OVERTIME')
  overtimeId.value = overtime?.id || null
  overtimeOn.value = Boolean(overtime)
  overtimeDays.value = overtime ? Number(overtime.amount) || 0.5 : 0.5
  overtimeNote.value = overtime?.note || ''

  const comp = records.find((item) => item.category === 'COMP_LEAVE')
  compId.value = comp?.id || null
  compOn.value = Boolean(comp)
  compDays.value = comp ? Number(comp.amount) || 0.5 : 0.5
  compTitle.value = comp?.title || ''

  mediaItems.value = records
    .filter((item) => item.category === 'MEDIA')
    .map((item) => ({
      id: item.id || null,
      title: item.title || '',
      subType: item.subType || 'MOVIE',
      rating: Number(item.extra?.rating) || 0,
      note: item.note || '',
    }))
}

function buildRecords() {
  const records = []
  if (overtimeOn.value && Number(overtimeDays.value) > 0) {
    records.push({
      id: overtimeId.value || undefined,
      category: 'OVERTIME',
      amount: Number(overtimeDays.value),
      note: overtimeNote.value.trim() || null,
    })
  }
  if (compOn.value && Number(compDays.value) > 0) {
    records.push({
      id: compId.value || undefined,
      category: 'COMP_LEAVE',
      amount: Number(compDays.value),
      title: compTitle.value.trim() || null,
    })
  }
  mediaItems.value.forEach((item, index) => {
    const title = item.title.trim()
    if (!title) return
    records.push({
      id: item.id || undefined,
      category: 'MEDIA',
      subType: item.subType,
      title,
      note: item.note.trim() || null,
      extra: item.rating ? { rating: Number(item.rating) } : {},
      sortNo: index,
    })
  })
  return records
}

function openKeyword(keyword) {
  router.push({ path: '/Main/Search', query: { keyword } })
}

async function loadTagData() {
  try {
    const [list, suggest] = await Promise.all([tagApi.list(), tagApi.suggest()])
    tagOptions.value = list.map((tag) => ({ label: tag.name, value: tag.name }))
    recentTags.value = suggest || []
  } catch {
    // 标签建议失败不影响记录本身，失败提示由 axios 拦截器统一展示
  }
}

watch(
  [note, mood, tags, overtimeOn, overtimeDays, overtimeNote, compOn, compDays, compTitle],
  () => {
    if (applyingRecords) return
    saveDraft()
    dirty.value = true
  },
)
watch(
  mediaItems,
  () => {
    if (applyingRecords) return
    saveDraft()
    dirty.value = true
  },
  { deep: true },
)

watch(
  () => route.query.date,
  (value) => {
    if (value && value !== date.value) {
      date.value = value
      load()
    }
  },
)

function saveDraft() {
  const user = store.state.auth.userInfo
  if (!user) return
  localStorage.setItem(
    draftKey(user.id, date.value),
    JSON.stringify({
      note: note.value,
      mood: mood.value,
      tags: tags.value,
      records: buildRecords(),
    }),
  )
}

function clearDraft() {
  const user = store.state.auth.userInfo
  if (user) localStorage.removeItem(draftKey(user.id, date.value))
}

function readDraft() {
  const user = store.state.auth.userInfo
  if (!user) return null
  try {
    return JSON.parse(localStorage.getItem(draftKey(user.id, date.value)) || 'null')
  } catch {
    return null
  }
}

async function load() {
  loading.value = true
  dirty.value = false
  try {
    const [entryData, unattached, trash] = await Promise.all([
      entryApi.get(date.value),
      photoApi.list({ start: date.value, end: date.value, unattached: true }),
      photoApi.trashList({ page: { pageNumber: 1, pageSize: 1 } }),
    ])
    trashCount.value = trash?.totalRow || 0
    entry.value = entryData || null
    note.value = entryData?.note || ''
    mood.value = entryData?.mood || null
    tags.value = (entryData?.tags || []).map((tag) => tag.name)
    applyRecords(entryData?.records || [])

    const attached = entryData?.photos || []
    const map = new Map()
    ;[...attached, ...(unattached || [])].forEach((photo) => map.set(photo.id, photo))
    photos.value = [...map.values()]

    const draft = readDraft()
    if (draft && !entryData?.note && (draft.note || draft.records?.length)) {
      note.value = draft.note || ''
      mood.value = draft.mood || mood.value
      tags.value = draft.tags?.length ? draft.tags : tags.value
      if (draft.records?.length) applyRecords(draft.records)
      message.info('已恢复上次未保存的草稿')
    }

    const year = Number(date.value.slice(0, 4))
    try {
      const calendar = await entryApi.calendar({ year })
      streak.value = calendar.totals.currentStreak || 0
    } catch {
      streak.value = 0
    }
    dirty.value = false
    lastUpdated.value = new Date()
  } finally {
    loading.value = false
  }
}

function bumpVersions() {
  store.commit('app/bumpDataVersion', ['entries', 'stats'])
}

function onTrashChanged() {
  bumpVersions()
  load()
}

/* 回填可能改动多天照片，只刷新当前页；有未保存内容时保留输入 */
function onBackfillChanged() {
  bumpVersions()
  if (!dirty.value) load()
}

async function generateDraft() {
  if (!aiEnabled.value) {
    message.warning('AI 总开关未开启，开启后才能生成草稿')
    return
  }
  draftLoading.value = true
  try {
    const data = await entryApi.draft(date.value)
    const draft = (data.draft || '').trim()
    if (!draft) {
      message.info('AI 没有返回可用草稿，稍后再试')
      return
    }
    if (note.value.trim()) {
      Modal.confirm({
        title: '正文已有内容',
        content: '草稿会追加到正文末尾，你可以再删改；不会自动保存。',
        okText: '追加草稿',
        cancelText: '取消',
        okButtonProps: { title: '把草稿追加到正文末尾' },
        cancelButtonProps: { title: '取消并保留原正文' },
        onOk: () => {
          note.value = `${note.value.trimEnd()}\n\n${draft}`
        },
      })
      return
    }
    note.value = draft
    message.success(`已根据 ${data.photoCount || 0} 条照片注释生成草稿，改完记得保存`)
  } catch {
    // 失败提示由 axios 拦截器统一展示
  } finally {
    draftLoading.value = false
  }
}

function manualRefresh() {
  if (dirty.value) {
    message.warning('有未保存的修改，已保留当前内容')
    return
  }
  load()
}

async function save() {
  saving.value = true
  try {
    const payload = {
      entryDate: date.value,
      note: note.value,
      mood: mood.value || null,
      tags: tags.value,
      photoIds: photos.value.map((photo) => photo.id),
      coverPhotoId: photos.value.find((photo) => photo.isCover)?.id || null,
      version: entry.value?.version,
      records: buildRecords(),
    }
    const saved = await entryApi.save(payload)
    entry.value = saved
    applyRecords(saved.records || [])
    photos.value = (saved.photos || []).concat(
      photos.value.filter((photo) => !saved.photos?.some((item) => item.id === photo.id)),
    )
    clearDraft()
    dirty.value = false
    bumpVersions()
    loadTagData()
    message.success('已保存今天的记录')
  } catch (error) {
    if (error?.code === 1009) {
      message.warning('记录已在别处修改，已为你刷新')
      await load()
    }
  } finally {
    saving.value = false
  }
}

function onDateChange(value) {
  if (!value) return
  const next = value.format('YYYY-MM-DD')
  date.value = next
  router.replace({ path: route.path, query: { date: next } })
  load()
}

function triggerUpload() {
  fileInput.value?.click()
}

function triggerCamera() {
  cameraInput.value?.click()
}

async function onFilesSelected(event) {
  const files = [...(event.target.files || [])]
  event.target.value = ''
  await uploadFiles(files)
}

function clipboardFileName(file, fallbackExt = 'png') {
  if (file.name && file.name !== 'image.png') return file.name
  const ext = (file.type.split('/')[1] || fallbackExt).replace('jpeg', 'jpg')
  return `截图-${dayjs().format('YYYYMMDD-HHmmss')}.${ext}`
}

async function uploadFiles(files) {
  if (!files.length || uploading.value) return
  uploading.value = true
  uploadPercent.value = 0
  try {
    const form = new FormData()
    files.forEach((file) => form.append('files[]', file))
    form.append('entryDate', date.value)
    const result = await photoApi.upload(form, {
      onUploadProgress: (event) => {
        if (event.total) uploadPercent.value = Math.round((event.loaded / event.total) * 100)
      },
    })
    if (result.errors?.length) {
      message.warning(result.errors.map((item) => `${item.filename}: ${item.reason}`).join('；'))
    }
    message.success(`已上传 ${result.photos.length} 个文件`)
    mergePhotos(result.photos)
    bumpVersions()
    if (result.photos.some((photo) => photo.aiState === 'pending')) startAiPolling()
  } catch {
    // 失败提示由 axios 拦截器统一展示，这里只保证不再整页刷新、不丢失未保存内容
  } finally {
    uploading.value = false
    uploadPercent.value = 0
  }
}

/* 上传后只合并新照片，避免 load() 覆盖尚未保存的文字、心情与标签 */
function mergePhotos(list) {
  if (!list?.length) return
  const map = new Map(photos.value.map((photo) => [photo.id, photo]))
  list.forEach((photo) => map.set(photo.id, { ...map.get(photo.id), ...photo }))
  photos.value = [...map.values()]
}

/* AI 配文由后端异步生成，轮询把结果合并回网格与折叠注释区，避免整页刷新 */
let aiTimer = null

function mergeAiResult(list) {
  const map = new Map((list || []).map((photo) => [photo.id, photo]))
  let changed = false
  photos.value = photos.value.map((photo) => {
    const row = map.get(photo.id)
    if (!row || row.aiState === photo.aiState) return photo
    changed = true
    return {
      ...photo,
      caption: row.caption,
      aiKeywords: row.aiKeywords || [],
      captionSource: row.captionSource,
      aiState: row.aiState,
    }
  })
  return changed
}

function startAiPolling() {
  if (aiTimer) return
  let rounds = 0
  aiTimer = setInterval(async () => {
    rounds += 1
    try {
      mergeAiResult(await photoApi.list({ start: date.value, end: date.value, pageSize: 200 }))
    } catch {
      // 轮询失败静默处理，等待下一轮
    }
    if (rounds >= 12 || !photos.value.some((photo) => photo.aiState === 'pending')) {
      clearInterval(aiTimer)
      aiTimer = null
    }
  }, 8000)
}

function onPaste(event) {
  const items = event.clipboardData?.items || []
  const files = []
  for (const item of items) {
    if (item.kind !== 'file' || !item.type.startsWith('image/')) continue
    const file = item.getAsFile()
    if (!file) continue
    files.push(
      new File([file], clipboardFileName(file), {
        type: file.type || 'image/png',
        lastModified: Date.now(),
      }),
    )
  }
  if (!files.length) return
  event.preventDefault()
  uploadFiles(files)
}

function setCover(photo) {
  photoApi.update({ id: photo.id, isCover: true }).then(() => {
    photos.value = photos.value.map((item) => ({ ...item, isCover: item.id === photo.id }))
    if (entry.value) {
      entry.value.photos = (entry.value.photos || []).map((item) => ({
        ...item,
        isCover: item.id === photo.id,
      }))
    }
    message.success('已设为封面')
    bumpVersions()
  })
}

function removePhoto(photo) {
  Modal.confirm({
    title: '删除这张照片？',
    content: '只移除日记中的引用，不会删除照片库里的原文件。',
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    okButtonProps: { title: '确认删除这张照片' },
    cancelButtonProps: { title: '取消并关闭弹窗' },
    onOk: async () => {
      await photoApi.remove(photo.id)
      photos.value = photos.value.filter((item) => item.id !== photo.id)
      if (entry.value) {
        entry.value.photos = (entry.value.photos || []).filter((item) => item.id !== photo.id)
      }
      message.success('已移除')
      bumpVersions()
    },
  })
}

function removeEntry() {
  Modal.confirm({
    title: '删除这一天的记录？',
    content: '文字、标签、生活记录与封面会删除，照片引用会保留。',
    okText: '删除',
    okType: 'danger',
    okButtonProps: { title: '确认删除当天记录' },
    cancelButtonProps: { title: '取消并关闭弹窗' },
    onOk: async () => {
      await entryApi.remove(date.value)
      message.success('记录已删除')
      bumpVersions()
      await load()
    },
  })
}

async function openImmich() {
  immichOpen.value = true
  immichLoading.value = true
  selectedAssets.value = []
  immichMessage.value = ''
  try {
    const status = await immichApi.status()
    if (!status.enabled) {
      immichMessage.value = '照片库未接入，照片仍可正常上传并保存。'
      immichAssets.value = []
      return
    }
    if (!status.available) {
      immichMessage.value = status.message || '照片库暂时不可用，请稍后重试。'
    }
    immichAssets.value = await immichApi.assets(date.value)
  } catch (error) {
    immichMessage.value = error?.message || '读取照片库失败'
  } finally {
    immichLoading.value = false
  }
}

function immichThumb(assetId) {
  return `/api/immich/thumbnail/${assetId}`
}

async function importSelected() {
  immichImporting.value = true
  try {
    const result = await immichApi.import({ date: date.value, assetIds: selectedAssets.value })
    message.success(`已导入 ${result.imported} 张照片`)
    immichOpen.value = false
    bumpVersions()
    await load()
  } finally {
    immichImporting.value = false
  }
}

function onKeydown(event) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    save()
  }
}

function onBeforeUnload(event) {
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

onBeforeRouteLeave(() => {
  if (!dirty.value) return true
  return window.confirm('有未保存的修改，确定离开吗？')
})

onMounted(() => {
  load()
  loadTagData()
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('beforeunload', onBeforeUnload)
  window.addEventListener('paste', onPaste)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('beforeunload', onBeforeUnload)
  window.removeEventListener('paste', onPaste)
  if (aiTimer) {
    clearInterval(aiTimer)
    aiTimer = null
  }
})
</script>

<style scoped lang="less">
.today-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-7);
}

.today-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.date-block {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.relative {
  color: var(--app-text-2);
  font-size: 13px;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.note-input {
  font-size: 16px;
  line-height: 1.8;
  resize: none;
}

.note-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.draft-tip {
  font-size: 12px;
  line-height: 1.6;
}

.meta-card {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 10px;

  &.grow {
    flex: 1;
    min-width: 240px;
  }
}

.meta-label {
  color: var(--app-text-3);
  font-size: 13px;
  white-space: nowrap;
}

.mood-option {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
}

.tag-item {
  align-items: flex-start;

  .meta-label {
    padding-top: 6px;
  }
}

.tag-field {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.tag-quick {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.quick-label {
  font-size: 12px;
  color: var(--app-text-3);
}

.tag-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border: 1px solid var(--app-border);
  border-radius: var(--radius-pill);
  background: var(--app-bg-elevated);
  color: var(--app-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s;

  em {
    font-style: normal;
    font-size: 10px;
    color: var(--app-text-3);
  }

  &:hover {
    border-color: var(--app-primary);
    color: var(--app-primary);
  }

  &.active {
    border-color: var(--app-primary);
    background: var(--app-primary-weak);
    color: var(--app-primary);
  }
}

.life-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.life-hint {
  margin-left: 8px;
  font-size: 12px;
}

.life-block {
  border: 1px solid var(--app-border);
  border-radius: var(--radius-control);
  background: var(--app-bg-elevated);
  overflow: hidden;
}

.life-head {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: none;
  background: transparent;
  color: var(--app-text-1);
  cursor: pointer;
  text-align: left;
}

.life-name {
  font-weight: 600;
  font-size: 13px;
}

.life-summary {
  color: var(--app-primary);
  font-size: 12px;

  &.empty {
    color: var(--app-text-3);
  }
}

.life-toggle {
  margin-left: auto;
  color: var(--app-primary);
  font-size: 12px;
}

.life-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0 12px 12px;
}

.life-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.life-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--app-text-2);
  cursor: pointer;
  user-select: none;
}

.life-rule {
  font-size: 11px;
  color: var(--app-text-3);
  line-height: 1.6;
}

.media-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.media-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px;
  border-radius: 10px;
  background: var(--app-bg-body);
}

.media-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  :deep(.ant-input) {
    flex: 1;
    min-width: 140px;
  }
}

.media-add {
  align-self: flex-start;
}

.photo-hint {
  margin-left: 8px;
  font-size: 12px;
}

.paste-hint {
  margin: 10px 0 0;
  font-size: 12px;
  line-height: 1.7;
}

.immich-tip {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.7;
}

.photo-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.ai-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 4px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
  user-select: none;
}

@media (max-width: 768px) {
  .life-hint {
    display: block;
    margin: 4px 0 0;
  }

  .life-row,
  .media-row {
    align-items: stretch;
    flex-direction: column;
  }

  .life-row :deep(.ant-input-number),
  .media-row :deep(.ant-select) {
    width: 100% !important;
  }

  .ai-toggle {
    padding: 0 2px;
    font-size: 12px;
  }

  .note-actions {
    :deep(.ant-btn) {
      width: 100%;
    }
  }
}

.upload-progress {
  margin-top: 12px;
}

.photo-grid-block {
  margin-top: 16px;
}

.ai-notes {
  margin-top: 14px;
  border-top: 1px dashed var(--app-border);
  padding-top: 10px;
}

.ai-notes-head {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 4px 0;
  border: none;
  background: transparent;
  color: var(--app-text-1);
  font-size: 13px;
  cursor: pointer;
  text-align: left;

  .ai-notes-toggle {
    margin-left: auto;
    color: var(--app-primary);
    font-size: 12px;
  }
}

.ai-notes-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
  max-height: 46vh;
  overflow: auto;
}

.ai-note-row {
  display: flex;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--app-bg-elevated);
}

.ai-note-label {
  flex: none;
  align-self: flex-start;
  padding: 1px 8px;
  border-radius: var(--radius-pill);
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 11px;
  line-height: 18px;
}

.ai-note-body {
  min-width: 0;
}

.ai-note-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--app-text-1);
  word-break: break-word;
}

.ai-note-place {
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 0 0 4px;
  font-size: 11px;
  color: var(--app-text-3);
}

.ai-note-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.ai-keyword {
  font-size: 11px;
  color: var(--app-text-3);
  border: none;
  padding: 0;
  background: transparent;
  cursor: pointer;

  &:hover {
    color: var(--app-primary);
  }
}

.trash-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  margin-left: 4px;
  padding: 0 4px;
  border-radius: var(--radius-pill);
  background: var(--app-primary-weak);
  color: var(--app-primary);
  font-size: 10px;
}

.immich-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 10px;
  max-height: 56vh;
  overflow: auto;
}

.immich-item {
  position: relative;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  padding: 6px;
  cursor: pointer;
  background: var(--app-bg-elevated);

  &.selected {
    border-color: var(--app-primary);
    box-shadow: 0 0 0 2px var(--app-primary-weak);
  }

  &.imported {
    opacity: 0.55;
    cursor: not-allowed;
  }

  input {
    position: absolute;
    top: 10px;
    left: 10px;
    z-index: 1;
  }
}

.immich-thumb {
  aspect-ratio: 4 / 3;
  border-radius: 8px;
  overflow: hidden;
  background: var(--app-bg-body);

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.immich-name {
  display: block;
  font-size: 11px;
  color: var(--app-text-3);
  margin-top: 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.immich-flag {
  position: absolute;
  top: 10px;
  right: 10px;
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--app-primary);
  color: #fff;
}

@media (max-width: 768px) {
  .meta-card {
    flex-direction: column;
    gap: 12px;
  }

  .header-actions {
    width: 100%;
    justify-content: flex-end;
    flex-wrap: wrap;
  }

  .row-between {
    flex-wrap: wrap;
    gap: 8px;
  }

  .photo-actions {
    flex-wrap: wrap;
    justify-content: flex-end;
  }

  .paste-hint {
    font-size: 11px;
  }
}
</style>
