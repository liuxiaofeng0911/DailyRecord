<template>
  <a-drawer
    :open="visible"
    title="回填旧照片"
    placement="right"
    :width="'min(760px, 100vw)'"
    @update:open="visible = $event"
  >
    <p class="muted tip">
      一次选择多张旧照片即可。系统会读取照片里的拍摄时间，自动归到拍摄当天；读不到时间的会进入下方「待归日」，
      选好日期再勾选照片批量归位（视频暂不读取拍摄时间，同样进入待归日）。只指定日期的照片会标记为「时间未知」，
      不会伪装成当天 12:00 拍摄；归日后会自动排队做 AI 注释与关键词。
    </p>

    <div class="pick-row">
      <a-tooltip title="选择多张旧照片；会自动分批上传，单次最多 60 个文件">
        <a-button type="primary" :loading="uploading" :disabled="uploading" @click="triggerPick">
          选择照片
        </a-button>
      </a-tooltip>
      <span v-if="pendingFiles.length" class="muted">已选 {{ pendingFiles.length }} 个文件</span>
      <a-tooltip title="上传并按拍摄日期自动归日，同时排队生成 AI 注释">
        <a-button
          v-if="pendingFiles.length"
          type="primary"
          :loading="uploading"
          :disabled="uploading"
          @click="startImport"
        >
          开始回填
        </a-button>
      </a-tooltip>
      <a-button
        v-if="pendingFiles.length && !uploading"
        title="清空已选但还没上传的文件"
        @click="pendingFiles = []"
      >
        清空
      </a-button>
    </div>
    <div v-if="uploading" class="progress-row">
      <a-progress :percent="percent" size="small" />
      <span class="muted">正在上传第 {{ uploadedCount }} / {{ totalCount }} 个文件</span>
    </div>

    <div v-if="dated.length" class="result-block">
      <strong>本次已归日 {{ datedCount }} 张</strong>
      <div class="dated-list">
        <a-tag v-for="item in dated" :key="item.date" color="green">
          {{ item.date }} · {{ item.count }} 张
        </a-tag>
      </div>
    </div>

    <div class="undated-block">
      <div class="row-between undated-head">
        <strong>待归日 {{ undated.length }} 张</strong>
        <div class="undated-actions">
          <a-checkbox :checked="allChecked" :indeterminate="someChecked" @change="toggleAll">
            全选
          </a-checkbox>
          <a-date-picker
            v-model:value="assignDate"
            :allow-clear="false"
            format="YYYY-MM-DD"
            placeholder="选择日期"
          />
          <a-tooltip title="把勾选的照片归到所选日期，并自动补 AI 注释">
            <a-button
              type="primary"
              size="small"
              :disabled="!selectedIds.length || !assignDate"
              :loading="assigning"
              @click="assign"
            >
              归到所选日期
            </a-button>
          </a-tooltip>
        </div>
      </div>
      <a-spin :spinning="loading">
        <div v-if="undated.length" class="undated-grid">
          <label
            v-for="photo in undated"
            :key="photo.id"
            class="undated-item"
            :class="{ selected: selectedIds.includes(photo.id) }"
          >
            <input v-model="selectedIds" type="checkbox" :value="photo.id" />
            <img
              :src="photoApi.thumbnail(photo.id)"
              :alt="`待归日${photo.mediaType === 'VIDEO' ? '视频' : '照片'}`"
              loading="lazy"
            />
            <span v-if="photo.mediaType === 'VIDEO'" class="media-badge">视频</span>
          </label>
        </div>
        <a-empty v-else description="没有待归日的照片" />
      </a-spin>
      <p v-if="undated.length" class="muted tip-small">
        勾选后选一个日期，再点「归到所选日期」；归位后只记录日期并标记「时间未知」，也可以在时间线里单张修改拍摄时间。
      </p>
    </div>

    <div v-if="aiEnabled && aiStatus.total" class="ai-block">
      <a-progress :percent="aiPercent" size="small" :status="aiStatus.pending ? 'active' : 'success'" />
      <p class="muted tip-small">
        本次范围共 {{ aiStatus.total }} 个素材 · 已注释 {{ aiStatus.done }} · 待处理
        {{ aiStatus.pending }}
      </p>
    </div>

    <input
      ref="fileInput"
      type="file"
      accept="image/*,video/*,.heic,.heif,.avif,.mp4,.mov,.m4v,.webm,.mkv,.avi,.3gp"
      multiple
      hidden
      @change="onPick"
    />
  </a-drawer>
</template>

<script setup>
import { message } from 'antdv-next'
import dayjs from 'dayjs'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useStore } from 'vuex'

import { photoApi } from '@/api/api'

defineOptions({ name: 'BackfillDrawer' })

const props = defineProps({
  open: { type: Boolean, default: false },
})
const emit = defineEmits(['update:open', 'changed'])

const store = useStore()
const visible = computed({
  get: () => props.open,
  set: (value) => emit('update:open', value),
})

const CHUNK_SIZE = 5
const aiEnabled = computed(() => Boolean(store.state.auth.settings?.aiEnabled))

const fileInput = ref(null)
const pendingFiles = ref([])
const uploading = ref(false)
const uploadedCount = ref(0)
const totalCount = ref(0)
const dated = ref([])
const undated = ref([])
const loading = ref(false)
const assigning = ref(false)
const selectedIds = ref([])
const assignDate = ref(dayjs())
const aiStatus = ref({ total: 0, done: 0, pending: 0 })
let aiTimer = null

const percent = computed(() => {
  if (!totalCount.value) return 0
  return Math.min(100, Math.round((uploadedCount.value / totalCount.value) * 100))
})
const datedCount = computed(() => dated.value.reduce((sum, item) => sum + item.count, 0))
const allChecked = computed(
  () => undated.value.length > 0 && selectedIds.value.length === undated.value.length,
)
const someChecked = computed(
  () => selectedIds.value.length > 0 && selectedIds.value.length < undated.value.length,
)
const aiPercent = computed(() => {
  const { total, pending } = aiStatus.value
  if (!total) return 0
  return Math.min(100, Math.round(((total - pending) / total) * 100))
})

function triggerPick() {
  fileInput.value?.click()
}

function onPick(event) {
  const files = [...(event.target.files || [])]
  event.target.value = ''
  if (!files.length) return
  pendingFiles.value = [...pendingFiles.value, ...files]
  message.info(`已选择 ${pendingFiles.value.length} 个文件，点「开始回填」上传`)
}

async function startImport() {
  if (!pendingFiles.value.length || uploading.value) return
  uploading.value = true
  totalCount.value = pendingFiles.value.length
  uploadedCount.value = 0
  const queue = [...pendingFiles.value]
  pendingFiles.value = []
  try {
    while (queue.length) {
      const batch = queue.splice(0, CHUNK_SIZE)
      const form = new FormData()
      batch.forEach((file) => form.append('files[]', file))
      try {
        const result = await photoApi.batchImport(form)
        mergeDated(result.dated || [])
        undated.value = [...(result.undated || []), ...undated.value]
        if (result.errors?.length) {
          message.warning(
            result.errors.map((item) => `${item.filename}: ${item.reason}`).join('；'),
          )
        }
      } catch {
        // 单批失败继续下一批，错误提示由 axios 拦截器统一展示
      }
      uploadedCount.value = Math.min(totalCount.value, uploadedCount.value + batch.length)
    }
    message.success(`已回填 ${datedCount.value} 张，待归日 ${undated.value.length} 张`)
    emit('changed')
    startAiPolling()
  } finally {
    uploading.value = false
  }
}

function mergeDated(list) {
  const map = new Map(dated.value.map((item) => [item.date, item]))
  list.forEach((item) => {
    const row = map.get(item.date)
    map.set(item.date, { date: item.date, count: (row?.count || 0) + item.count })
  })
  dated.value = [...map.values()].sort((a, b) => (a.date < b.date ? -1 : 1))
}

function toggleAll(event) {
  selectedIds.value = event.target.checked ? undated.value.map((photo) => photo.id) : []
}

async function loadUndated() {
  loading.value = true
  try {
    undated.value = await photoApi.undated()
    selectedIds.value = selectedIds.value.filter((id) =>
      undated.value.some((photo) => photo.id === id),
    )
  } finally {
    loading.value = false
  }
}

async function assign() {
  if (!selectedIds.value.length || !assignDate.value) return
  assigning.value = true
  try {
    const date = assignDate.value.format('YYYY-MM-DD')
    const result = await photoApi.assignDates({ date, ids: selectedIds.value })
    message.success(
      `已归到 ${date}：${result.assigned} 张${result.aiQueued ? '，AI 注释排队中' : ''}`,
    )
    selectedIds.value = []
    await loadUndated()
    mergeDated([{ date, count: result.assigned }])
    emit('changed')
    startAiPolling()
  } finally {
    assigning.value = false
  }
}

function aiRange() {
  if (!dated.value.length) return null
  return { start: dated.value[0].date, end: dated.value[dated.value.length - 1].date }
}

async function refreshAiStatus() {
  const range = aiRange()
  if (!range) return
  try {
    aiStatus.value = await photoApi.aiStatus(range)
  } catch {
    // 轮询失败等待下一轮
  }
}

function stopAiPolling() {
  if (aiTimer) {
    clearInterval(aiTimer)
    aiTimer = null
  }
}

function startAiPolling() {
  if (!aiEnabled.value || aiTimer) return
  aiStatus.value = { total: 0, done: 0, pending: 0 }
  refreshAiStatus()
  aiTimer = setInterval(async () => {
    await refreshAiStatus()
    if (!aiStatus.value.pending) {
      stopAiPolling()
      emit('changed')
    }
  }, 6000)
}

watch(
  () => props.open,
  (open) => {
    if (!open) {
      stopAiPolling()
      return
    }
    selectedIds.value = []
    loadUndated()
  },
)

onBeforeUnmount(stopAiPolling)
</script>

<style scoped lang="less">
.tip {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.7;
}

.tip-small {
  margin: 8px 0 0;
  font-size: 11px;
  line-height: 1.6;
}

.pick-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.progress-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;

  :deep(.ant-progress) {
    flex: 1;
    min-width: 120px;
  }
}

.result-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.dated-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}

.undated-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.undated-head {
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.undated-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.undated-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(104px, 1fr));
  gap: 10px;
  max-height: 46vh;
  overflow: auto;
}

.undated-item {
  position: relative;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  padding: 5px;
  background: var(--app-bg-elevated);
  cursor: pointer;

  &.selected {
    border-color: var(--app-primary);
    box-shadow: 0 0 0 2px var(--app-primary-weak);
  }

  input {
    position: absolute;
    top: 8px;
    left: 8px;
    z-index: 1;
  }

  img {
    width: 100%;
    aspect-ratio: 1 / 1;
    object-fit: cover;
    border-radius: 7px;
    background: var(--app-bg-body);
  }
}

.media-badge {
  position: absolute;
  right: 8px;
  bottom: 8px;
  padding: 1px 6px;
  border-radius: var(--radius-pill);
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 10px;
}

.ai-block {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--app-border);
}

@media (max-width: 768px) {
  .undated-actions {
    width: 100%;

    :deep(.ant-picker),
    :deep(.ant-btn) {
      width: 100%;
    }
  }

  .undated-grid {
    grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
    max-height: 40vh;
  }
}
</style>
