<template>
  <div class="page map-page">
    <div class="row-between page-head">
      <div>
        <h2 class="page-title">地图</h2>
        <p class="page-subtitle">按拍摄坐标回看某一天；也可以圈定范围找附近的照片。</p>
      </div>
      <div class="head-actions">
        <a-tooltip title="重新加载地图上的照片点">
          <a-button :loading="loading" @click="loadPoints">刷新</a-button>
        </a-tooltip>
        <a-tooltip title="打开后在图上点一个位置，按半径查找这一带的照片">
          <a-button :type="picking ? 'primary' : 'default'" @click="togglePicking">
            {{ picking ? '退出范围选择' : '按范围找照片' }}
          </a-button>
        </a-tooltip>
        <a-tooltip title="跳到今天页，继续记录今天">
          <a-button type="primary" @click="router.push('/Main/Today')">记今天</a-button>
        </a-tooltip>
      </div>
    </div>

    <section class="surface filter-card">
      <div class="filter-row">
        <a-range-picker v-model:value="range" format="YYYY-MM-DD" />
        <a-button type="primary" title="按日期范围筛选地图上的照片" @click="loadPoints">
          筛选
        </a-button>
        <a-button title="清空日期范围，显示全部照片" @click="resetRange">重置</a-button>
        <span class="muted filter-hint">
          共 {{ totalPhotoCount }} 张有坐标的照片；{{ points.length }} 个地点簇
        </span>
      </div>
      <div v-if="unlocated" class="map-tip-row">
        <span class="muted map-tip">
          另有 {{ unlocated }} 张照片没有位置信息（拍照时未开启定位，或手机上传时系统没有保留位置），无法上图。
        </span>
        <a-tooltip title="重新读取照片原图或照片库中的位置信息，补齐拍摄地点">
          <a-button size="small" :loading="geoRefreshing" @click="refreshGeo">
            重新识别位置
          </a-button>
        </a-tooltip>
      </div>
    </section>

    <section v-if="unlocated" class="surface unlocated-card">
      <button
        type="button"
        class="unlocated-head"
        :aria-expanded="unlocatedOpen"
        :title="unlocatedOpen ? '收起未定位照片' : '展开查看未定位照片'"
        @click="toggleUnlocated"
      >
        <span class="unlocated-title">
          <strong>未定位照片</strong>
          <span class="muted">{{ unlocated }} 张</span>
        </span>
        <span class="muted unlocated-hint">
          按日期查看，方便找到后重新上传带定位的原图
        </span>
        <AppIcon :name="unlocatedOpen ? 'lucide:chevron-up' : 'lucide:chevron-down'" :size="18" />
      </button>
      <div v-if="unlocatedOpen" class="unlocated-body">
        <p class="muted unlocated-tip">
          可以先用上面的「重新识别位置」重读原图；如果仍然没有位置，请用手机相册里带定位的原图重新上传。
        </p>
        <a-spin :spinning="unlocatedLoading">
          <div v-for="group in unlocatedGroups" :key="group.date" class="unlocated-group">
            <div class="unlocated-date">
              <strong>{{ group.date }}</strong>
              <span class="muted">{{ group.count }} 张</span>
            </div>
            <div class="unlocated-photos">
              <button
                v-for="(photo, index) in group.photos"
                :key="photo.id"
                type="button"
                class="unlocated-thumb"
                :title="`查看 ${group.date} 的这张${photo.mediaType === 'VIDEO' ? '视频' : '照片'}`"
                :aria-label="`查看 ${group.date} 的${photo.mediaType === 'VIDEO' ? '视频' : '照片'}`"
                @click="openUnlocatedPhotos(group.photos, index)"
              >
                <img
                  :src="photoApi.thumbnail(photo.id)"
                  :alt="photo.caption || '未定位照片'"
                  loading="lazy"
                />
                <span v-if="photo.mediaType === 'VIDEO'" class="unlocated-badge">视频</span>
              </button>
            </div>
          </div>
          <a-empty
            v-if="!unlocatedLoading && !unlocatedGroups.length"
            description="没有未定位的照片"
          />
          <p v-if="unlocatedTruncated" class="muted unlocated-more">
            仅显示最近 {{ unlocatedReturned }} 张，共 {{ unlocatedTotal }} 张。
          </p>
        </a-spin>
      </div>
    </section>

    <section class="surface map-card">
      <div v-if="picking" class="picking-bar">
        <span class="picking-hint">
          在地图上点选中心位置，按半径查找附近的照片
        </span>
        <div class="radius-control">
          <span class="muted">半径</span>
          <a-slider v-model:value="radius" :min="1" :max="config.maxRadiusKm" :step="1" />
          <span class="radius-value">{{ radius }} km</span>
        </div>
        <a-button
          v-if="radiusCenter"
          type="primary"
          size="small"
          :loading="nearbyLoading"
          title="按当前中心和半径查找照片"
          @click="findNearby"
        >
          查找
        </a-button>
        <a-button v-if="radiusCenter" size="small" title="清除范围与结果" @click="clearRadius">
          清除
        </a-button>
      </div>

      <PhotoMap
        :tile-url="config.tileUrl"
        :attribution="config.attribution"
        :coord-type="config.coordType"
        :markers="markers"
        :fit-markers="!picking"
        :circle-center="radiusCenter"
        :radius-km="radiusCenter ? radius : 0"
        :height="mobile ? '52vh' : '62vh'"
        :zoom="4"
        @select="onSelectPoint"
        @map-click="onMapClick"
      />

      <div v-if="selectedPoint" class="point-panel">
        <div class="point-info">
          <strong>{{ selectedPoint.date }}</strong>
          <span class="muted">
            {{ selectedPoint.city || selectedPoint.place || '位置未知' }} ·
            {{ selectedPoint.photoCount }} 张
          </span>
        </div>
        <div class="point-thumbs">
          <img
            v-for="photoId in selectedPoint.photoIds.slice(0, 6)"
            :key="photoId"
            :src="photoApi.thumbnail(photoId)"
            alt="照片"
            loading="lazy"
          />
        </div>
        <div class="point-actions">
          <a-tooltip title="以这里为中心，查找这一带的照片">
            <a-button size="small" @click="startNearbyFromPoint(selectedPoint)">看附近</a-button>
          </a-tooltip>
          <a-tooltip title="打开这天的记录">
            <a-button type="primary" size="small" @click="openDay(selectedPoint.date)">
              打开当天
            </a-button>
          </a-tooltip>
          <a-tooltip title="关闭这个地点的详情">
            <a-button size="small" @click="selectedPoint = null">关闭</a-button>
          </a-tooltip>
        </div>
      </div>

      <div v-if="nearby" class="nearby-panel">
        <div class="row-between nearby-head">
          <strong>附近 {{ nearby.radiusKm }} km 的照片</strong>
          <span class="muted">{{ nearby.photoCount }} 张 · {{ nearby.days.length }} 天</span>
        </div>
        <div v-if="nearby.days.length" class="nearby-list">
          <div
            v-for="day in nearby.days"
            :key="day.date"
            class="nearby-row"
            role="button"
            tabindex="0"
            :title="`打开 ${day.date} 的记录`"
            @click="openDay(day.date)"
            @keydown.enter="openDay(day.date)"
          >
            <div class="nearby-date">
              <strong>{{ day.date }}</strong>
              <span class="muted">{{ day.nearestKm }} km</span>
            </div>
            <p class="nearby-note" :class="{ empty: !day.note }">
              {{ day.note || '这一天没有留下文字' }}
            </p>
            <div class="nearby-photos">
              <img
                v-for="(photo, index) in day.photos.slice(0, 4)"
                :key="photo.id"
                :src="photoApi.thumbnail(photo.id)"
                :alt="photo.caption || '照片'"
                loading="lazy"
                :title="photo.caption || '点击查看大图'"
                @click.stop="openPhotos(day.photos, index)"
              />
              <span v-if="day.photos.length > 4" class="more-photos">
                +{{ day.photos.length - 4 }}
              </span>
            </div>
          </div>
        </div>
        <a-empty v-else description="这个范围内还没有照片，试试放大半径或换个位置" />
      </div>
    </section>

    <PhotoViewer v-model:open="viewerOpen" :photos="viewerPhotos" :start-index="viewerIndex" />
  </div>
</template>

<script setup>
import { computed, onActivated, onMounted, reactive, ref } from 'vue'
import { message } from 'antdv-next'
import { useRoute, useRouter } from 'vue-router'
import { useStore } from 'vuex'

import { mapApi, photoApi } from '@/api/api'
import AppIcon from '@/components/AppIcon.vue'
import PhotoMap from '@/components/PhotoMap.vue'
import PhotoViewer from '@/components/PhotoViewer.vue'

defineOptions({ name: 'Map' })

const route = useRoute()
const router = useRouter()
const store = useStore()

const loading = ref(false)
const config = reactive({
  tileUrl: '',
  attribution: '',
  defaultRadiusKm: 5,
  maxRadiusKm: 100,
  tileEnabled: true,
  coordType: 'gcj02',
})
const range = ref(null)
const points = ref([])
const totalPhotoCount = ref(0)
const unlocated = ref(0)
const geoRefreshing = ref(false)
const unlocatedOpen = ref(false)
const unlocatedLoaded = ref(false)
const unlocatedLoading = ref(false)
const unlocatedGroups = ref([])
const unlocatedTotal = ref(0)
const unlocatedReturned = ref(0)
const unlocatedTruncated = ref(false)
const selectedPoint = ref(null)

const picking = ref(false)
const radiusCenter = ref(null)
const radius = ref(5)
const nearby = ref(null)
const nearbyLoading = ref(false)

const viewerOpen = ref(false)
const viewerPhotos = ref([])
const viewerIndex = ref(0)

const mobile = computed(() => store.state.app.mobile)
const markers = computed(() =>
  points.value.map((point) => ({
    ...point,
    label: `${point.date}${point.city ? ` · ${point.city}` : ''}`,
  })),
)

function rangePayload() {
  if (!range.value || range.value.length !== 2) return {}
  return {
    start: range.value[0].format('YYYY-MM-DD'),
    end: range.value[1].format('YYYY-MM-DD'),
  }
}

async function loadConfig() {
  try {
    Object.assign(config, await mapApi.config())
    radius.value = config.defaultRadiusKm || 5
  } catch {
    // 使用默认配置：仍可显示已有点位
  }
}

async function loadPoints() {
  loading.value = true
  try {
    const data = await mapApi.points(rangePayload())
    points.value = data.points || []
    totalPhotoCount.value = data.totalPhotoCount || 0
    unlocated.value = data.unlocated || 0
    selectedPoint.value = null
    if (!picking.value) clearRadius()
  } finally {
    loading.value = false
  }
}

function resetRange() {
  range.value = null
  loadPoints()
}

async function refreshGeo() {
  if (geoRefreshing.value) return
  geoRefreshing.value = true
  let updatedTotal = 0
  let remaining = unlocated.value
  try {
    // 后端单批默认 50 张，最多连续跑 5 批，避免照片库逐张回查耗时过长
    for (let batch = 0; batch < 5; batch += 1) {
      const result = await photoApi.refreshGeo({ limit: 50 })
      updatedTotal += result.updated || 0
      remaining = result.remaining || 0
      if (!result.checked || !remaining || !result.updated) break
    }
    if (updatedTotal) {
      message.success(
        `已重新识别 ${updatedTotal} 张照片的位置${remaining ? `，还有 ${remaining} 张未定位` : ''}`,
      )
    } else {
      message.info('这些照片的原图或照片库中没有位置信息，无法自动补位置')
    }
    await loadPoints()
    if (unlocatedLoaded.value) await loadUnlocated()
  } catch {
    // 错误提示由 axios 拦截器统一展示
  } finally {
    geoRefreshing.value = false
  }
}

async function toggleUnlocated() {
  unlocatedOpen.value = !unlocatedOpen.value
  if (unlocatedOpen.value && !unlocatedLoaded.value) await loadUnlocated()
}

async function loadUnlocated() {
  unlocatedLoading.value = true
  try {
    const data = await mapApi.unlocated({ limit: 300 })
    unlocatedGroups.value = data.groups || []
    unlocatedTotal.value = data.total || 0
    unlocatedReturned.value = data.returned || 0
    unlocatedTruncated.value = Boolean(data.truncated)
    unlocatedLoaded.value = true
  } catch {
    // 错误提示由 axios 拦截器统一展示
  } finally {
    unlocatedLoading.value = false
  }
}

function openUnlocatedPhotos(photos, index) {
  viewerPhotos.value = photos.map((photo) => ({
    id: photo.id,
    mediaType: photo.mediaType,
    caption: photo.caption || '',
    takenAt: photo.takenAt,
    geoState: 'none',
  }))
  viewerIndex.value = index
  viewerOpen.value = true
}

function onSelectPoint(point) {
  selectedPoint.value = point
}

function togglePicking() {
  picking.value = !picking.value
  if (!picking.value) clearRadius()
}

function onMapClick({ latitude, longitude }) {
  if (!picking.value) return
  radiusCenter.value = [latitude, longitude]
  nearby.value = null
  findNearby()
}

function startNearbyFromPoint(point) {
  picking.value = true
  radiusCenter.value = [point.latitude, point.longitude]
  selectedPoint.value = null
  findNearby()
}

async function findNearby() {
  if (!radiusCenter.value) return
  nearbyLoading.value = true
  try {
    nearby.value = await mapApi.nearby({
      latitude: radiusCenter.value[0],
      longitude: radiusCenter.value[1],
      radiusKm: radius.value,
      ...rangePayload(),
    })
  } finally {
    nearbyLoading.value = false
  }
}

function clearRadius() {
  radiusCenter.value = null
  nearby.value = null
}

function openDay(date) {
  router.push({ path: '/Main/Today', query: { date } })
}

function openPhotos(photos, index) {
  viewerPhotos.value = photos
  viewerIndex.value = index
  viewerOpen.value = true
}

onMounted(async () => {
  await loadConfig()
  await loadPoints()
  const lat = Number(route.query.lat)
  const lng = Number(route.query.lng)
  if (Number.isFinite(lat) && Number.isFinite(lng) && route.query.lat && route.query.lng) {
    picking.value = true
    radiusCenter.value = [lat, lng]
    await findNearby()
  }
})

onActivated(() => {
  if (!points.value.length && !loading.value) loadPoints()
})
</script>

<style scoped lang="less">
.map-page {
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
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}

.filter-hint {
  font-size: 12px;
}

.map-tip-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.map-tip {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
}

.unlocated-card {
  padding: 0;
  overflow: hidden;
}

.unlocated-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border: 0;
  background: transparent;
  color: var(--app-text-1);
  text-align: left;
  cursor: pointer;
}

.unlocated-title {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  flex: none;
}

.unlocated-hint {
  flex: 1;
  min-width: 0;
  font-size: 12px;
}

.unlocated-body {
  padding: 0 14px 14px;
}

.unlocated-tip {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.7;
}

.unlocated-group {
  padding: 10px 0;
  border-top: 1px dashed var(--app-border);

  &:first-of-type {
    padding-top: 0;
    border-top: 0;
  }
}

.unlocated-date {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
  font-size: 13px;
}

.unlocated-photos {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.unlocated-thumb {
  position: relative;
  width: 64px;
  height: 64px;
  padding: 0;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--app-bg-elevated);
  cursor: zoom-in;

  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
}

.unlocated-badge {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 0 4px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  font-size: 10px;
  line-height: 16px;
}

.unlocated-more {
  margin: 10px 0 0;
  font-size: 12px;
}

.map-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.picking-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--app-primary-weak);
}

.picking-hint {
  font-size: 12px;
  color: var(--app-text-1);
}

.radius-control {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 240px;
  flex: 1;

  :deep(.ant-slider) {
    flex: 1;
    margin: 0;
  }
}

.radius-value {
  font-size: 12px;
  color: var(--app-text-2);
  min-width: 46px;
}

.point-panel,
.nearby-panel {
  padding: 12px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-bg-body);
}

.point-panel {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.point-info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 120px;

  strong {
    font-size: 14px;
  }
}

.point-thumbs {
  display: flex;
  gap: 4px;
  flex: 1;
  flex-wrap: wrap;

  img {
    width: 52px;
    height: 52px;
    border-radius: 8px;
    object-fit: cover;
    background: var(--app-bg-elevated);
  }
}

.point-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.nearby-head {
  margin-bottom: 10px;
}

.nearby-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.nearby-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 10px;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-bg-container);
  cursor: pointer;

  &:hover {
    border-color: var(--app-primary);
  }
}

.nearby-date {
  flex: none;
  width: 104px;
  display: flex;
  flex-direction: column;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  span {
    font-size: 11px;
  }
}

.nearby-note {
  flex: 1;
  min-width: 0;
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

.nearby-photos {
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

.more-photos {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 8px;
  background: var(--app-bg-elevated);
  color: var(--app-text-3);
  font-size: 12px;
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

  .picking-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .map-tip-row {
    align-items: stretch;
    flex-direction: column;
  }

  .map-tip-row :deep(.ant-btn) {
    width: 100%;
  }

  .unlocated-head {
    flex-wrap: wrap;
  }

  .unlocated-hint {
    flex-basis: 100%;
    order: 3;
  }

  .unlocated-thumb {
    width: 56px;
    height: 56px;
  }

  .radius-control {
    min-width: 0;
    width: 100%;
  }

  .point-panel {
    align-items: flex-start;
  }

  .nearby-row {
    flex-wrap: wrap;
  }

  .nearby-note {
    flex: 1 1 100%;
    order: 3;
    white-space: normal;
  }

  .nearby-date {
    width: auto;
    flex-direction: row;
    align-items: baseline;
    gap: 8px;
  }

  .nearby-photos {
    margin-left: auto;
  }

  .nearby-photos img,
  .more-photos {
    width: 40px;
    height: 40px;
  }
}
</style>
