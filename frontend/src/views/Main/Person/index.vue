<template>
  <div class="page person-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">人物</h2>
        <p class="page-subtitle">
          复用照片库（Immich）已识别的人脸，按人回看一起出现过的日子。
        </p>
      </div>
      <div class="head-actions">
        <a-tooltip title="从照片库同步人物名单，并给还没有人物信息的照片补上关联">
          <a-button :loading="syncing" @click="syncPersons">同步人脸</a-button>
        </a-tooltip>
        <a-tooltip title="跳到今天页，继续记录今天">
          <a-button type="primary" @click="router.push('/Main/Today')">记今天</a-button>
        </a-tooltip>
      </div>
    </div>

    <a-alert
      v-if="notice"
      type="info"
      show-icon
      :message="notice"
      class="person-alert"
    />

    <a-spin :spinning="loading">
      <div v-if="persons.length" class="person-grid">
        <article
          v-for="person in persons"
          :key="person.id"
          class="person-card"
          :class="{ active: selectedId === person.id }"
          role="button"
          tabindex="0"
          :title="`查看 ${person.displayName} 一起出现的日子`"
          @click="selectPerson(person)"
          @keydown.enter="selectPerson(person)"
        >
          <div class="face">
            <img
              v-if="!faceErrors[person.id]"
              :src="faceThumb(person)"
              :alt="`${person.displayName} 的人脸`"
              loading="lazy"
              @error="faceErrors[person.id] = true"
            />
            <span v-else>{{ initial(person.displayName) }}</span>
          </div>
          <div class="person-meta">
            <strong class="person-name">{{ person.displayName }}</strong>
            <span class="muted">
              {{ person.photoCount }} 张照片 · {{ person.dayCount }} 天记录
            </span>
            <span v-if="person.lastDate" class="muted">最近 {{ person.lastDate }}</span>
            <span v-else class="muted">暂无已记录照片</span>
          </div>
          <a-tooltip title="修改人名，只在本应用生效">
            <button
              type="button"
              class="rename-btn"
              aria-label="修改人名"
              @click.stop="openRename(person)"
            >
              <AppIcon name="lucide:pencil" :size="14" />
            </button>
          </a-tooltip>
        </article>
      </div>
      <a-empty v-else :description="emptyText" />
    </a-spin>

    <section v-if="selected" class="surface person-days">
      <div class="row-between days-head">
        <div>
          <strong>{{ selected.displayName }}</strong>
          <span class="muted days-sub">
            共 {{ selected.photoCount }} 张照片 · {{ selected.dayCount }} 天记录
          </span>
        </div>
        <a-tooltip title="收起这个人的回看列表">
          <a-button size="small" @click="closeSelected">收起</a-button>
        </a-tooltip>
      </div>

      <a-spin :spinning="daysLoading">
        <div v-if="days.length" class="day-list">
          <div
            v-for="day in days"
            :key="day.date"
            class="day-row"
            role="button"
            tabindex="0"
            :title="`打开 ${day.date} 的记录`"
            @click="openDay(day.date)"
            @keydown.enter="openDay(day.date)"
          >
            <div class="day-date">
              <strong>{{ dayNumber(day.date) }}</strong>
              <span>{{ dayLabel(day.date) }}</span>
            </div>
            <p class="day-note" :class="{ empty: !day.note }">
              {{ day.note || '这一天没有留下文字' }}
            </p>
            <div class="day-photos">
              <img
                v-for="(photo, index) in day.photos.slice(0, 5)"
                :key="photo.id"
                :src="photoApi.thumbnail(photo.id)"
                :alt="photo.caption || '照片'"
                loading="lazy"
                :title="photo.caption || '点击查看大图'"
                @click.stop="openPhotos(day.photos, index)"
              />
              <span v-if="day.photos.length > 5" class="more-photos">
                +{{ day.photos.length - 5 }}
              </span>
            </div>
          </div>
          <p v-if="truncated" class="muted truncated-tip">
            仅展示最近 {{ dayPhotos.length }} 张照片，更早的照片可在照片库查看。
          </p>
        </div>
        <a-empty
          v-else-if="!daysLoading"
          description="这个人还没有已记录的照片，去今天页上传或从照片库导入"
        />
      </a-spin>
    </section>

    <a-modal
      v-model:open="renameOpen"
      title="修改人名"
      :width="mobile ? '92%' : 420"
      :confirm-loading="renaming"
      ok-text="保存"
      cancel-text="取消"
      @ok="saveRename"
    >
      <p class="muted rename-tip">
        人名保存在本应用；照片库凭据有权限时会一并写回 Immich。
      </p>
      <a-input
        v-model:value="renameValue"
        :maxlength="64"
        show-count
        placeholder="例如：妈妈、小宝"
        @press-enter="saveRename"
      />
    </a-modal>

    <PhotoViewer v-model:open="viewerOpen" :photos="viewerPhotos" :start-index="viewerIndex" />
  </div>
</template>

<script setup>
import { message } from 'antdv-next'
import dayjs from 'dayjs'
import { computed, onActivated, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { personApi, photoApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import PhotoViewer from '@/components/PhotoViewer.vue'

defineOptions({ name: 'Person' })

const router = useRouter()
const store = useStore()

const loading = ref(false)
const syncing = ref(false)
const persons = ref([])
const available = ref(true)
const notice = ref('')
const pending = ref(0)
const selectedId = ref('')
const days = ref([])
const daysLoading = ref(false)
const truncated = ref(false)
const dayPhotos = ref([])
const faceErrors = reactive({})

const renameOpen = ref(false)
const renameValue = ref('')
const renameTarget = ref(null)
const renaming = ref(false)

const viewerOpen = ref(false)
const viewerPhotos = ref([])
const viewerIndex = ref(0)

const mobile = computed(() => store.state.app.mobile)
const selected = computed(() => persons.value.find((item) => item.id === selectedId.value) || null)
const emptyText = computed(() =>
  available.value
    ? '还没有人脸数据：在照片库开启人脸识别并完成扫描后，点「同步人脸」'
    : '照片库未接入，暂时无法读取人脸；日记与照片功能不受影响',
)

function faceThumb(person) {
  return personApi.thumbnail(person.id)
}

function initial(name) {
  return (name || '人').slice(0, 1)
}

function dayNumber(value) {
  return String(Number(value.slice(8, 10)))
}

function dayLabel(value) {
  const target = dayjs(value)
  return `${target.year()} 年 ${target.month() + 1} 月 · ${['周日', '周一', '周二', '周三', '周四', '周五', '周六'][target.day()]}`
}

async function load() {
  loading.value = true
  try {
    const data = await personApi.list()
    persons.value = data.persons || []
    available.value = Boolean(data.available)
    notice.value = data.message || ''
    pending.value = data.pending || 0
    if (pending.value > 0 && !notice.value) {
      notice.value = `还有 ${pending.value} 张照片待关联人物，点「同步人脸」补上。`
    }
    if (selectedId.value && !persons.value.some((item) => item.id === selectedId.value)) {
      selectedId.value = ''
      days.value = []
    }
  } finally {
    loading.value = false
  }
}

async function syncPersons() {
  syncing.value = true
  try {
    const data = await personApi.sync()
    persons.value = data.persons || []
    available.value = Boolean(data.available)
    pending.value = data.pending || 0
    const result = data.sync || {}
    const rest = result.pending ? `，还有 ${result.pending} 张待同步，可再次点击` : ''
    notice.value = `已检查 ${result.photos || 0} 张照片，关联 ${result.linked || 0} 处人物${rest}`
    message.success(notice.value)
    if (selectedId.value) loadDays(selectedId.value)
  } catch (error) {
    notice.value = error?.message || '同步失败，请稍后重试'
  } finally {
    syncing.value = false
  }
}

async function selectPerson(person) {
  selectedId.value = person.id
  await loadDays(person.id)
}

async function loadDays(personId) {
  daysLoading.value = true
  try {
    const data = await personApi.entries(personId)
    days.value = data.days || []
    truncated.value = Boolean(data.truncated)
    dayPhotos.value = days.value.flatMap((day) => day.photos)
  } catch {
    days.value = []
  } finally {
    daysLoading.value = false
  }
}

function closeSelected() {
  selectedId.value = ''
  days.value = []
}

function openDay(date) {
  router.push({ path: '/Main/Today', query: { date } })
}

function openPhotos(photos, index) {
  viewerPhotos.value = photos
  viewerIndex.value = index
  viewerOpen.value = true
}

function openRename(person) {
  renameTarget.value = person
  renameValue.value = person.name || ''
  renameOpen.value = true
}

async function saveRename() {
  const name = renameValue.value.trim()
  if (!name) {
    message.warning('请输入人名')
    return
  }
  if (!renameTarget.value) return
  renaming.value = true
  try {
    const data = await personApi.rename(renameTarget.value.id, name)
    const target = persons.value.find((item) => item.id === renameTarget.value.id)
    if (target) {
      target.name = data.name
      target.displayName = data.name || '未命名'
      target.nameSource = 'manual'
    }
    message.success(data.writtenToImmich ? '人名已保存并同步到照片库' : data.message || '人名已保存')
    renameOpen.value = false
  } finally {
    renaming.value = false
  }
}

onMounted(load)
onActivated(() => {
  if (!persons.value.length) load()
})
</script>

<style scoped lang="less">
.person-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.person-alert {
  margin: 0;
}

.person-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
}

.person-card {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-bg-container);
  cursor: pointer;
  transition: border-color 0.2s, transform 0.2s;

  &:hover {
    border-color: var(--app-primary);
    transform: translateY(-1px);
  }

  &.active {
    border-color: var(--app-primary);
    box-shadow: 0 0 0 2px var(--app-primary-weak);
  }
}

.face {
  width: 56px;
  height: 56px;
  flex: none;
  border-radius: 50%;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, var(--app-primary), #7e57ff);
  color: #fff;
  font-size: 18px;
  font-weight: 600;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }
}

.person-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.person-name {
  font-size: 14px;
  color: var(--app-text-1);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.person-meta .muted {
  font-size: 12px;
  line-height: 1.5;
}

.rename-btn {
  position: absolute;
  top: 8px;
  right: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--app-text-3);
  cursor: pointer;

  &:hover {
    background: var(--app-bg-elevated);
    color: var(--app-primary);
  }
}

.days-head {
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.days-sub {
  margin-left: 8px;
  font-size: 12px;
}

.day-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.day-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-bg-body);
  cursor: pointer;
  transition: border-color 0.2s;

  &:hover {
    border-color: var(--app-primary);
  }
}

.day-date {
  flex: none;
  width: 88px;
  display: flex;
  flex-direction: column;
  gap: 2px;

  strong {
    font-size: 20px;
    line-height: 1.1;
    color: var(--app-text-1);
  }

  span {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.day-note {
  flex: 1;
  min-width: 0;
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--app-text-1);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;

  &.empty {
    color: var(--app-text-3);
  }
}

.day-photos {
  flex: none;
  display: flex;
  gap: 4px;

  img {
    width: 48px;
    height: 48px;
    border-radius: 8px;
    object-fit: cover;
    background: var(--app-bg-elevated);
    cursor: zoom-in;
  }
}

.more-photos {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 8px;
  background: var(--app-bg-elevated);
  color: var(--app-text-3);
  font-size: 12px;
}

.truncated-tip {
  margin: 6px 0 0;
  font-size: 12px;
}

.rename-tip {
  margin: 0 0 10px;
  font-size: 12px;
  line-height: 1.6;
}

@media (max-width: 768px) {
  .person-grid {
    grid-template-columns: 1fr;
  }

  .day-row {
    flex-wrap: wrap;
  }

  .day-date {
    width: auto;
    flex-direction: row;
    align-items: baseline;
    gap: 6px;

    strong {
      font-size: 16px;
    }
  }

  .day-note {
    flex: 1 1 100%;
    order: 3;
  }

  .day-photos {
    margin-left: auto;
  }

  .day-photos img,
  .more-photos {
    width: 42px;
    height: 42px;
  }

  .head-actions {
    width: 100%;

    :deep(.ant-btn) {
      flex: 1;
    }
  }
}
</style>
