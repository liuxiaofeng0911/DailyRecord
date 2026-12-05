<template>
  <div ref="container" class="photo-map" :style="{ height }" />
</template>

<script setup>
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { fromDisplayCoord, toDisplayCoord } from '@/utils/coord'

const props = defineProps({
  tileUrl: { type: String, default: '' },
  attribution: { type: String, default: '' },
  markers: { type: Array, default: () => [] },
  center: { type: Array, default: () => [35, 105] },
  zoom: { type: Number, default: 4 },
  height: { type: String, default: '60vh' },
  fitMarkers: { type: Boolean, default: true },
  radiusKm: { type: Number, default: 0 },
  circleCenter: { type: Array, default: null },
  interactive: { type: Boolean, default: true },
  // gcj02：高德/腾讯瓦片；wgs84：OSM/自建 WGS-84 瓦片
  coordType: { type: String, default: 'wgs84' },
})
const emit = defineEmits(['select', 'map-click'])

const container = ref(null)
let map = null
let tileLayer = null
let markerLayer = null
let circle = null
let centerMarker = null
let observer = null

function displayCoord(latitude, longitude) {
  return toDisplayCoord(latitude, longitude, props.coordType)
}

function renderTiles() {
  if (!map) return
  if (tileLayer) {
    tileLayer.remove()
    tileLayer = null
  }
  if (!props.tileUrl) return
  tileLayer = L.tileLayer(props.tileUrl, {
    attribution: props.attribution,
    minZoom: 2,
    maxZoom: 19,
    crossOrigin: true,
  }).addTo(map)
}

function renderMarkers() {
  if (!map || !markerLayer) return
  markerLayer.clearLayers()
  props.markers.forEach((marker) => {
    const count = Number(marker.photoCount || 1)
    const [latitude, longitude] = displayCoord(marker.latitude, marker.longitude)
    const point = L.circleMarker([latitude, longitude], {
      radius: Math.min(16, 6 + count),
      color: '#2090ff',
      weight: 1,
      fillColor: '#2090ff',
      fillOpacity: 0.72,
    })
    point.bindTooltip(
      marker.label || `${marker.date || ''}${marker.city ? ` · ${marker.city}` : ''}`,
      { direction: 'top' },
    )
    if (props.interactive) {
      point.on('click', () => emit('select', marker))
    }
    point.addTo(markerLayer)
  })
  if (props.fitMarkers && props.markers.length) {
    const bounds = L.latLngBounds(
      props.markers.map((marker) => displayCoord(marker.latitude, marker.longitude)),
    )
    map.fitBounds(bounds, { padding: [36, 36], maxZoom: 12 })
  }
}

function renderCircle() {
  if (!map) return
  if (circle) {
    circle.remove()
    circle = null
  }
  if (centerMarker) {
    centerMarker.remove()
    centerMarker = null
  }
  if (!props.circleCenter || !props.radiusKm) return
  const center = displayCoord(props.circleCenter[0], props.circleCenter[1])
  circle = L.circle(center, {
    radius: props.radiusKm * 1000,
    color: '#fa8c16',
    weight: 1.5,
    fillColor: '#fa8c16',
    fillOpacity: 0.12,
  }).addTo(map)
  centerMarker = L.circleMarker(center, {
    radius: 6,
    color: '#fa8c16',
    weight: 2,
    fillColor: '#fff',
    fillOpacity: 1,
  }).addTo(map)
}

onMounted(() => {
  const center = displayCoord(props.center[0], props.center[1])
  map = L.map(container.value, {
    zoomControl: props.interactive,
    dragging: props.interactive,
    scrollWheelZoom: props.interactive,
    doubleClickZoom: props.interactive,
    touchZoom: props.interactive,
    boxZoom: props.interactive,
    keyboard: props.interactive,
    attributionControl: true,
  }).setView(center, props.zoom)
  renderTiles()
  markerLayer = L.layerGroup().addTo(map)
  map.on('click', (event) => {
    if (props.interactive) {
      // Leaflet 给出的是瓦片显示坐标；回传业务层前转回 WGS-84
      const [latitude, longitude] = fromDisplayCoord(
        event.latlng.lat,
        event.latlng.lng,
        props.coordType,
      )
      emit('map-click', { latitude, longitude })
    }
  })
  renderMarkers()
  renderCircle()
  observer = new ResizeObserver(() => map && map.invalidateSize())
  observer.observe(container.value)
  nextTick(() => map && map.invalidateSize())
})

watch(
  () => props.markers,
  () => renderMarkers(),
  { deep: true },
)

watch(
  () => [props.circleCenter, props.radiusKm],
  () => renderCircle(),
  { deep: true },
)

watch(
  () => props.tileUrl,
  () => renderTiles(),
)

watch(
  () => props.coordType,
  () => {
    renderMarkers()
    renderCircle()
  },
)

onBeforeUnmount(() => {
  if (observer) observer.disconnect()
  if (map) {
    map.remove()
    map = null
  }
})
</script>

<style scoped lang="less">
.photo-map {
  width: 100%;
  min-height: 220px;
  border-radius: 12px;
  overflow: hidden;
  background: var(--app-bg-elevated);
  border: 1px solid var(--app-border);
}

.photo-map :deep(.leaflet-container) {
  background: var(--app-bg-elevated);
  font-family: inherit;
}

.photo-map :deep(.leaflet-control-attribution) {
  background: rgba(255, 255, 255, 0.75);
  font-size: 10px;
}
</style>
