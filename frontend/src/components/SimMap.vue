<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import type { LayerGroup, Map as LeafletMap, Marker } from 'leaflet'
import { colorOf, num, stockColor, vehicleStatus, ZONE_COLORS, zoneColor } from '../sim/format'
import { HeatLayer, PALETTES } from '../sim/heatLayer'
import type { HeatMode, HeatValues } from '../sim/heat'
import type { ActiveRoute, Point, Road, SimEvent, Station, Vehicle } from '../sim/types'

const props = defineProps<{
  width: number; height: number; imageUrl: string; profile: string
  roads: Road[]; stations: Station[]; vehicles: Vehicle[]; routes: ActiveRoute[]; events: SimEvent[]
  selected: string | null
  /** 站点设置模式：按属性着色、显示车位数，未启用站点半透明；placing 时点地图新建站点 */
  editing?: boolean; placing?: boolean
  /** 热力图：每站两个通道的数值与参考最大值 */
  heat?: HeatValues | null; heatMode?: HeatMode
  /** 被浮动面板遮住的边距（像素，上右下左）：允许把底图边缘拖进未遮挡区域，全图时居中到未遮挡区域 */
  inset?: [number, number, number, number]
}>()
const emit = defineEmits<{ select: [id: string | null]; place: [point: Point] }>()

const el = ref<HTMLDivElement>()
const showRoads = ref(false)
const showRoutes = ref(true)
const vehicleColor = (id: string) => colorOf(id, props.vehicles.map(v => v.id))

let map: LeafletMap
let roadLayer: LayerGroup, routeLayer: LayerGroup, stationLayer: LayerGroup, vehicleLayer: LayerGroup, eventLayer: LayerGroup
const stationMarkers = new Map<string, Marker>()
const vehicleMarkers = new Map<string, Marker>()
let observer: ResizeObserver
let heatLayer: HeatLayer
const HEAT_LABEL: Record<string, [string, string]> = {
  demand: ['借还次数', ''], unmet: ['借不到', '还不进'], risk: ['预计缺车', '预计溢出'],
}

/** 调度车图标（白色线框货车） */
const TRUCK = '<svg width="17" height="12" viewBox="0 0 15 11" fill="none" stroke="#fff" stroke-width="1.4" stroke-linejoin="round">'
  + '<path d="M1 1.5h7.5v6H1z M8.5 3.5h3l2 2.2v1.8h-5"/><circle cx="4" cy="8.8" r="1.3" fill="#fff"/><circle cx="11.2" cy="8.8" r="1.3" fill="#fff"/></svg>'
const ll = ([x, y]: Point) => L.latLng(props.height - y, x)
const bounds = () => L.latLngBounds([0, 0], [props.height, props.width])
const stationById = computed(() => new Map(props.stations.map(s => [s.id, s])))
const closed = computed(() => new Set(props.events.filter(e => e.status === 'active').flatMap(e => e.closed_edge_ids)))

/** 整张底图恰好放进未被面板遮住区域的缩放级别（四周留一点边）；这也是最小缩放。 */
function fullZoom() {
  const [t, r, b, l] = props.inset ?? [0, 0, 0, 0]
  const m = t || r || b || l ? 12 : 0
  // getBoundsZoom 会被当前 minZoom 截住：先放开下限再算，否则窗口变小后无法缩到整图
  map.options.minZoom = -10
  return map.getBoundsZoom(bounds(), false, L.point(l + r + m * 2, t + b + m * 2))
}
/** 底图范围向外扩出被面板遮住的边距（按当前缩放换算成底图单位），底图边缘可拖出面板。 */
function limitBounds() {
  const [t, r, b, l] = props.inset ?? [0, 0, 0, 0]
  const k = 1 / map.getZoomScale(map.getZoom(), 0)
  return L.latLngBounds([-b * k, -l * k], [props.height + t * k, props.width + r * k])
}
/** 最小缩放 = 能看到整张底图；视野限制在底图（含遮挡边距）范围内。 */
function applyLimits() {
  const z = fullZoom()
  map.setMinZoom(z)
  if (map.getZoom() < z) map.setZoom(z, { animate: false })
  map.setMaxBounds(limitBounds())
  map.panInsideBounds(limitBounds(), { animate: false })
}
/** 全图：整张底图显示在未遮挡区域中央。 */
function fit() {
  map.invalidateSize({ animate: false })     // Leaflet 缓存容器尺寸：先刷新，否则按旧尺寸计算会裁掉边缘
  const z = fullZoom()
  map.setMinZoom(z)
  map.setView(bounds().getCenter(), z, { animate: false })
  map.setMaxBounds(limitBounds())
  const [t, r, b, l] = props.inset ?? [0, 0, 0, 0]
  if (t || r || b || l) map.panBy([(r - l) / 2, (b - t) / 2], { animate: false })
}

function drawRoads() {
  roadLayer.clearLayers()
  for (const road of props.roads) {
    const blocked = closed.value.has(road.id)
    if (!showRoads.value && !blocked) continue
    L.polyline(road.polyline.map(ll), {
      color: blocked ? '#dc2626' : road.cross_campus ? '#2563eb' : '#64748b',
      weight: blocked ? 6 : road.cross_campus ? 4 : 2.5, opacity: blocked ? 0.95 : 0.7,
      dashArray: blocked ? '6 6' : undefined, interactive: false,
    }).addTo(roadLayer)
  }
}

function stationIcon(s: Station) {
  const stock = s.stock ?? s.initial_stock ?? 0
  const node = document.createElement('div')
  node.className = 'st' + (s.id === props.selected ? ' sel' : '') + (s.active === false ? ' off' : '')
  node.style.setProperty('--c', props.editing ? zoneColor(s.zone) : stockColor(stock, s.capacity))
  node.innerHTML = `<b>${props.editing ? s.capacity : stock}</b>`
  return L.divIcon({ html: node, className: 'st-wrap', iconSize: [30, 30], iconAnchor: [15, 15] })
}

function drawStations() {
  const ids = new Set(props.stations.map(s => s.id))
  for (const [id, m] of stationMarkers) if (!ids.has(id)) { stationLayer.removeLayer(m); stationMarkers.delete(id) }
  for (const s of props.stations) {
    const stock = s.stock ?? s.initial_stock ?? 0
    const h = props.heat?.values[s.id]
    const [la, lb] = HEAT_LABEL[props.heatMode ?? ''] ?? ['', '']
    const heatTip = h && la ? `<br>${la} ${num(h[0], 1)}${lb ? `　${lb} ${num(h[1], 1)}` : ''}` : ''
    const tip = props.editing
      ? `${s.name}　${s.zone ?? ''} · ${s.capacity} 车位 · 早 7 点 ${s.initial_stock} 辆${s.active === false ? ' · 未启用' : ''}`
      : `${s.name}　${stock} / ${s.capacity} 辆${heatTip}`
    let m = stationMarkers.get(s.id)
    if (!m) {
      m = L.marker(ll([s.x, s.y]), { icon: stationIcon(s), keyboard: false }).bindTooltip(tip, { direction: 'top', offset: [0, -14] })
      m.on('click', () => emit('select', s.id))
      m.addTo(stationLayer)
      stationMarkers.set(s.id, m)
    } else {
      m.setIcon(stationIcon(s)).setTooltipContent(tip)
    }
    m.setZIndexOffset(s.id === props.selected ? 500 : 0)
  }
}

function drawRoutes() {
  routeLayer.clearLayers()
  if (!showRoutes.value) return
  const byId = stationById.value
  for (const route of props.routes) {
    const vehicle = props.vehicles.find(v => v.route_id === route.id) ?? null
    const color = route.vehicle_id ? vehicleColor(route.vehicle_id) : '#475569'
    const queued = route.status === 'queued'
    const from = queued ? 0 : (vehicle?.stop_index ?? 0)
    const remaining = route.stops.slice(from)
    if (!queued && vehicle?.leg) {
      L.polyline(vehicle.leg.polyline.map(ll), { color, weight: 5, opacity: 0.9, interactive: false }).addTo(routeLayer)
    }
    const points = remaining.map(s => byId.get(s.station_id)).filter(Boolean) as Station[]
    if (points.length > 1) {
      L.polyline(points.map(s => ll([s.x, s.y])), {
        color, weight: 3, opacity: queued ? 0.45 : 0.75, dashArray: '7 7', interactive: false,
      }).addTo(routeLayer)
    }
    remaining.forEach((stop, i) => {
      const st = byId.get(stop.station_id)
      if (!st) return
      const sign = stop.action === 'pickup' ? '+' : '−'
      const badge = document.createElement('div')
      badge.className = 'stop-badge' + (queued ? ' queued' : '')
      badge.style.setProperty('--c', color)
      badge.textContent = `${i + 1} ${sign}${stop.quantity}`
      L.marker(ll([st.x, st.y]), {
        icon: L.divIcon({ html: badge, className: 'stop-wrap', iconSize: [44, 18], iconAnchor: [-12, 26 + i * 2] }),
        interactive: false, zIndexOffset: 700,
      }).addTo(routeLayer)
    })
  }
}

/** 图标文字：装卸中显示进度，候车显示“候车”，其余显示车上数量。 */
function vehicleLabel(v: Vehicle) {
  if (v.service && v.status === 'loading') return `装 ${v.service.done}/${v.service.total}`
  if (v.service && v.status === 'unloading') return `卸 ${v.service.done}/${v.service.total}`
  if (v.status === 'staged') return '候车'
  return `${v.cargo}/${v.capacity}`
}

function drawVehicles() {
  const ids = new Set(props.vehicles.map(v => v.id))
  for (const [id, m] of vehicleMarkers) if (!ids.has(id)) { vehicleLayer.removeLayer(m); vehicleMarkers.delete(id) }
  const stacked = new Map<string, number>()
  for (const v of props.vehicles) {
    const key = v.position.map(n => Math.round(n)).join(',')
    const offset = stacked.get(key) ?? 0
    stacked.set(key, offset + 1)
    const node = document.createElement('div')
    node.className = 'veh' + (v.status === 'blocked' ? ' blocked' : v.status === 'staged' ? ' staged' : '')
    node.style.setProperty('--c', vehicleColor(v.id))
    node.innerHTML = `${TRUCK}<small>${vehicleLabel(v)}</small>`
    const icon = L.divIcon({ html: node, className: 'veh-wrap', iconSize: [46, 40], iconAnchor: [23 - offset * 70, 40] })
    const tip = `${v.id}　${vehicleStatus[v.status]}　车上 ${v.cargo}/${v.capacity} 辆` +
      (v.service ? `　${v.status === 'loading' ? '已装' : '已卸'} ${v.service.done}/${v.service.total}` : '')
    let m = vehicleMarkers.get(v.id)
    if (!m) {
      m = L.marker(ll(v.position), { icon, zIndexOffset: 2000, keyboard: false }).bindTooltip(tip).addTo(vehicleLayer)
      vehicleMarkers.set(v.id, m)
    } else {
      m.setLatLng(ll(v.position)).setIcon(icon).setTooltipContent(tip)
    }
  }
}

function drawHeat() {
  const heat = props.heat
  if (!heat) { heatLayer.setData([]); return }
  const scale = (v: number) => Math.min(1, Math.pow(Math.max(0, v) / heat.ref, 0.6))
  const at = props.stations.filter(s => s.active !== false && heat.values[s.id])
  const channel = (k: 0 | 1) => at.map(s => ({ ...ll([s.x, s.y]), w: scale(heat.values[s.id][k]) }))
  heatLayer.setData(heat.twoTone
    ? [{ points: channel(1), palette: 'cool' }, { points: channel(0), palette: 'warm' }]
    : [{ points: channel(0), palette: 'warm' }])
}

function drawEvents() {
  eventLayer.clearLayers()
  const byId = stationById.value
  for (const e of props.events) {
    if (e.kind !== 'activity' || e.status === 'ended') continue
    const counts = new Map<string, number>()
    for (const od of e.demand_adjustments) {
      for (const sid of [od.origin_id, od.destination_id]) counts.set(sid, (counts.get(sid) ?? 0) + 1)
    }
    const focus = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0]
    const st = focus ? byId.get(focus) : undefined
    if (!st) continue
    L.circle(ll([st.x, st.y]), {
      radius: 170, color: '#d97706', weight: 2, fillColor: '#fbbf24',
      fillOpacity: e.status === 'active' ? 0.25 : 0.1, dashArray: e.status === 'active' ? undefined : '6 6', interactive: false,
    }).addTo(eventLayer)
  }
}

onMounted(() => {
  map = L.map(el.value!, {
    crs: L.CRS.Simple, minZoom: -4, maxZoom: 2, zoomSnap: 0, zoomDelta: 0.5, attributionControl: false, zoomControl: true,
    // 地图铺满版面：拖动和缩放都不能越过底图边缘
    maxBounds: bounds(), maxBoundsViscosity: 1, bounceAtZoomLimits: false, inertia: false,
  })
  const asset = (file: string) => new URL(file, new URL(props.imageUrl, location.href)).href
  const base = props.profile === 'campus' ? asset('campus-map.svg') : props.imageUrl
  const padX = props.width
  const padY = 1800 * props.height / 1265
  const artworkBounds = props.profile === 'campus'
    ? L.latLngBounds([-padY, -padX], [props.height + 2 * padY, props.width + padX])
    : bounds()
  L.imageOverlay(base, artworkBounds, { className: 'map-base' }).addTo(map)
  if (props.profile === 'campus') {
    el.value!.classList.add('campus-canvas')
    const detail = L.imageOverlay(asset('campus-map-labels.svg'), artworkBounds, { className: 'map-base', opacity: 0 }).addTo(map)
    const syncLabels = () => detail.setOpacity(map.getZoom() >= map.getMinZoom() + 0.9 ? 1 : 0)
    map.on('zoomend zoomlevelschange', syncLabels)
  }
  heatLayer = new HeatLayer(props.width * 0.1).addTo(map)
  roadLayer = L.layerGroup().addTo(map)
  eventLayer = L.layerGroup().addTo(map)
  routeLayer = L.layerGroup().addTo(map)
  stationLayer = L.layerGroup().addTo(map)
  vehicleLayer = L.layerGroup().addTo(map)
  map.on('click', e => {
    if (props.placing) emit('place', [e.latlng.lng, props.height - e.latlng.lat])
    else emit('select', null)
  })
  // 用户拖动或缩放之前，容器尺寸变化时始终重新适配全图（初次挂载时容器可能尚未定型）
  let touched = false
  el.value!.addEventListener('mousedown', () => { touched = true })
  el.value!.addEventListener('wheel', () => { touched = true }, { passive: true })
  map.on('zoomend', () => map.setMaxBounds(limitBounds()))
  fit()
  drawRoads(); drawEvents(); drawRoutes(); drawStations(); drawVehicles(); drawHeat()
  observer = new ResizeObserver(() => {
    if (!el.value?.clientWidth || !el.value.clientHeight) return
    map.invalidateSize({ animate: false })
    applyLimits()
    if (!touched) fit()
  })
  observer.observe(el.value!)
})
watch([showRoads, closed], () => map && drawRoads())
watch(() => props.events, () => map && drawEvents())
watch(() => [props.routes, props.vehicles, showRoutes.value], () => { if (map) { drawRoutes(); drawVehicles() } })
watch(() => [props.stations, props.selected, props.editing, props.heat], () => map && drawStations())
watch(() => [props.heat, props.stations], () => map && drawHeat())
watch(() => props.inset?.join(), () => { if (map) applyLimits() })
watch(() => props.placing, on => el.value?.classList.toggle('placing', !!on))
onBeforeUnmount(() => { observer?.disconnect(); map?.remove() })
</script>

<template>
  <!-- 外层占满可用空间；地图框按底图长宽比取最大尺寸居中，正常状态下整张底图完整显示 -->
  <div class="map-area" :style="{ '--ar': `${width} / ${height}` }">
  <div class="map-box">
    <div ref="el" class="map" />
    <slot />
    <div class="map-tools">
      <label v-if="!editing"><input v-model="showRoutes" type="checkbox" />调度路线</label>
      <label><input v-model="showRoads" type="checkbox" />道路</label>
      <button class="ghost" title="显示整张地图" @click="fit">全图</button>
    </div>
    <div v-if="editing" class="map-legend">
      <span v-for="(c, z) in ZONE_COLORS" :key="z"><i :style="{ background: c }" />{{ z }}</span>
      <span title="圆圈数字 = 车位数"><i style="background:#94a3b8;opacity:.5" />未启用</span>
    </div>
    <div v-else-if="heat" class="map-legend heat-legend">
      <template v-if="heat.twoTone">
        <span><i class="ramp" :style="{ background: `linear-gradient(90deg, ${PALETTES.warm.join(',')})` }" />
          {{ heatMode === 'risk' ? '预计借不到车' : '借不到车' }}</span>
        <span><i class="ramp" :style="{ background: `linear-gradient(90deg, ${PALETTES.cool.join(',')})` }" />
          {{ heatMode === 'risk' ? '预计停满溢出' : '满站还不进' }}</span>
      </template>
      <span v-else><i class="ramp" :style="{ background: `linear-gradient(90deg, ${PALETTES.warm.join(',')})` }" />借车 + 还车次数</span>
      <span class="muted">最深 ≈ {{ num(heat.ref, 0) }} {{ heatMode === 'risk' ? '辆' : '次' }}</span>
    </div>
    <div v-else class="map-legend">
      <span><i style="background:#dc2626" />缺车</span><span><i style="background:#f59e0b" />偏少</span>
      <span><i style="background:#16a34a" />正常</span><span><i style="background:#3b82f6" />偏满</span>
      <span><i style="background:#7c3aed" />满站</span>
      <span><i class="line" />封路</span><span><i class="ring" />活动范围</span>
    </div>
  </div>
  </div>
</template>
