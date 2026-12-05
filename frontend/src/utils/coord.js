/**
 * WGS-84 与 GCJ-02 坐标转换。
 *
 * 照片 EXIF / 照片库保存的是 WGS-84；高德、腾讯等国内瓦片使用 GCJ-02，
 * 直接把 WGS-84 点画在 GCJ-02 瓦片上会出现几百米偏移，因此展示前需要转换。
 * 数据层（数据库、接口、距离计算）统一使用 WGS-84，只有地图展示与地图点击做转换。
 */

const PI = Math.PI
const EARTH_A = 6378245.0
const EARTH_EE = 0.00669342162296594323

function outOfChina(latitude, longitude) {
  return (
    longitude < 72.004 ||
    longitude > 137.8347 ||
    latitude < 0.8293 ||
    latitude > 55.8271
  )
}

function transformLat(x, y) {
  let value =
    -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x))
  value += ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0) / 3.0
  value += ((20.0 * Math.sin(y * PI) + 40.0 * Math.sin((y / 3.0) * PI)) * 2.0) / 3.0
  value += ((160.0 * Math.sin((y / 12.0) * PI) + 320 * Math.sin((y * PI) / 30.0)) * 2.0) / 3.0
  return value
}

function transformLng(x, y) {
  let value = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x))
  value += ((20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0) / 3.0
  value += ((20.0 * Math.sin(x * PI) + 40.0 * Math.sin((x / 3.0) * PI)) * 2.0) / 3.0
  value += ((150.0 * Math.sin((x / 12.0) * PI) + 300.0 * Math.sin((x / 30.0) * PI)) * 2.0) / 3.0
  return value
}

export function wgs84ToGcj02(latitude, longitude) {
  const lat = Number(latitude)
  const lng = Number(longitude)
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || outOfChina(lat, lng)) {
    return [lat, lng]
  }
  let dLat = transformLat(lng - 105.0, lat - 35.0)
  let dLng = transformLng(lng - 105.0, lat - 35.0)
  const radLat = (lat / 180.0) * PI
  let magic = Math.sin(radLat)
  magic = 1 - EARTH_EE * magic * magic
  const sqrtMagic = Math.sqrt(magic)
  dLat = (dLat * 180.0) / (((EARTH_A * (1 - EARTH_EE)) / (magic * sqrtMagic)) * PI)
  dLng = (dLng * 180.0) / ((EARTH_A / sqrtMagic) * Math.cos(radLat) * PI)
  return [lat + dLat, lng + dLng]
}

export function gcj02ToWgs84(latitude, longitude) {
  const lat = Number(latitude)
  const lng = Number(longitude)
  if (!Number.isFinite(lat) || !Number.isFinite(lng) || outOfChina(lat, lng)) {
    return [lat, lng]
  }
  // 迭代逼近，误差在米级，足够地图打点与半径查询使用
  let wgsLat = lat
  let wgsLng = lng
  for (let round = 0; round < 2; round += 1) {
    const [gcjLat, gcjLng] = wgs84ToGcj02(wgsLat, wgsLng)
    wgsLat += lat - gcjLat
    wgsLng += lng - gcjLng
  }
  return [wgsLat, wgsLng]
}

export function toDisplayCoord(latitude, longitude, coordType = 'wgs84') {
  return coordType === 'gcj02'
    ? wgs84ToGcj02(latitude, longitude)
    : [Number(latitude), Number(longitude)]
}

export function fromDisplayCoord(latitude, longitude, coordType = 'wgs84') {
  return coordType === 'gcj02'
    ? gcj02ToWgs84(latitude, longitude)
    : [Number(latitude), Number(longitude)]
}
