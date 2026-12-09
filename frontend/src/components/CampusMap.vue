<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import L from 'leaflet'
import type { ImageOverlay, LayerGroup, Map as LeafletMap, Marker } from 'leaflet'
import { fmt, fromMap, reserved, routePoint, stationStatus, stock, taskProgress, toMap } from '../domain'
import { fleetStatus } from '../campusFlow'
import type { FleetVehicle, FlowEvent } from '../campusFlow'
import type { MapInfo, Point, RoadNetwork, Station, StationState, Task } from '../types'

type MapStation = Station | StationState
const props = withDefaults(defineProps<{
  info: MapInfo
  roads: RoadNetwork | null
  stations: MapStation[]
  tasks?: Task[]
  time?: number
  selected?: string
  taskId?: string
  editable?: boolean
  choosing?: boolean
  inventory?: boolean
  fleet?: FleetVehicle[]
  events?: FlowEvent[]
}>(), { tasks: () => [], events: () => [], time: 0 })
const emit = defineEmits<{ select: [id: string]; place: [point: Point]; move: [id: string, point: Point] }>()
const mapElement = ref<HTMLElement>()
const roadsVisible = ref(false)
const heat = ref(false)
const failed = ref(false)
const detailVisible = ref(false)
const closed = computed(() => new Set(props.events.filter(event => event.status === 'active')
  .flatMap(event => event.closed_edge_ids)))
const bands = [
  { id: 'empty', label: '0%' }, { id: 'low', label: '≤25%' }, { id: 'mid', label: '<75%' },
  { id: 'high', label: '<100%' }, { id: 'full', label: '100%' },
]
let map: LeafletMap
let background: LayerGroup
let roadLayer: LayerGroup
let stationsLayer: LayerGroup
let routes: LayerGroup
let fleetLayer: LayerGroup
let observer: ResizeObserver
let detail: ImageOverlay | undefined
let detailLoaded = false
let fittedZoom = 0
const markers = new Map<string, Marker>()
const vehicleMarkers = new Map<string, { marker: Marker; offset: number }>()
const dragging = new Set<string>()

const latLng = (point: Point) => L.latLng(...toMap(point, props.info.height))
const bounds = () => L.latLngBounds([0, 0], [props.info.height, props.info.width])
function panBounds() {
  const image = bounds()
  const northWest = map.project(image.getNorthWest())
  const southEast = map.project(image.getSouthEast())
  const size = map.getSize()
  // Freeze axes that already fit, with equal gutters on either side.
  const gutter = L.point(
    Math.max(0, (size.x - (southEast.x - northWest.x)) / 2),
    Math.max(0, (size.y - (southEast.y - northWest.y)) / 2),
  )
  map.setMaxBounds(L.latLngBounds(map.unproject(northWest.subtract(gutter)), map.unproject(southEast.add(gutter))))
}
function updateFitZoom() {
  const size = map.getSize().subtract([20, 20])
  const scale = Math.min(size.x / props.info.width, size.y / props.info.height)
  const zoom = map.getScaleZoom(scale, 0)
  const snap = map.options.zoomSnap ?? 0.25
  fittedZoom = Math.min(map.getMaxZoom(), Math.floor(zoom / snap) * snap)
  map.setMinZoom(fittedZoom)
}
function fit() {
  map.setView(bounds().getCenter(), fittedZoom, { animate: false })
  panBounds()
  showDetail()
}
function showDetail() {
  detailVisible.value = detailLoaded && map.getZoom() >= fittedZoom + 0.75
  detail?.setOpacity(detailVisible.value ? 1 : 0)
}
function showBase() {
  failed.value = detailVisible.value = detailLoaded = false
  detail = undefined
  background.clearLayers()
  const { profile, image_url } = props.info
  const campusAsset = (file: string) => new URL(file, new URL(image_url, location.href)).href
  const alt = profile === 'fixture' ? '双校区虚拟联调底图' : '校园地图'
  const base = L.imageOverlay(profile === 'campus' ? campusAsset('campus-map.svg') : image_url, bounds(),
    { alt, pane: 'campus-base', className: 'campus-base-image' })
  if (profile === 'campus') {
    // A v1 server can still supply its original image when the D variants are absent.
    base.once('error', () => base.setUrl(image_url))
    const labels = L.imageOverlay(campusAsset('campus-map-labels.svg'), bounds(),
      { alt: '', pane: 'campus-base', opacity: 0, className: 'campus-detail-image' })
    detail = labels
    labels.on('load', () => {
      if (detail !== labels) return
      detailLoaded = true
      showDetail()
    })
  }
  let firstError = profile === 'campus'
  base.on('error', () => {
    if (!background.hasLayer(base)) return
    if (firstError) firstError = false
    else failed.value = true
  }).addTo(background)
  detail?.addTo(background)
  updateFitZoom()
  fit()
}
function showRoads() {
  roadLayer.clearLayers()
  if (props.roads?.version !== props.info.network_version) return
  for (const road of props.roads.edges) {
    const blocked = closed.value.has(road.id)
    if (!roadsVisible.value && !blocked) continue
    const line = L.polyline(road.polyline.map(latLng), {
      color: blocked ? '#ab3038' : road.cross_campus ? '#225f9e' : '#527589',
      weight: blocked || road.cross_campus ? 5 : 3,
      opacity: 0.82, dashArray: blocked ? '4 5' : road.cross_campus ? '9 5' : undefined, interactive: false,
    }).addTo(roadLayer)
    if (blocked) line.getElement()?.setAttribute('data-closed-edge', road.id)
  }
}
const ratio = (station: MapStation) => stock(station) / station.capacity
function inventoryBand(station: MapStation) {
  const value = ratio(station)
  return value === 0 ? 'empty' : value <= 0.25 ? 'low' : value < 0.75 ? 'mid' : value < 1 ? 'high' : 'full'
}
function stationIcon(station: MapStation) {
  const status = stationStatus(station)
  const marker = document.createElement('span')
  marker.className = 'station-marker ' + status.key + (station.id === props.selected ? ' selected' : '')
  if (heat.value && station.active) {
    marker.classList.add('inventory-pin')
    marker.dataset.inventoryBand = inventoryBand(station)
  }
  marker.textContent = String(stock(station))
  return L.divIcon({ html: marker, className: 'station-pin', iconSize: [32, 32], iconAnchor: [16, 16], tooltipAnchor: [0, -16] })
}
function stationLabel(station: MapStation) {
  return station.name + '，' + stationStatus(station).label + '，库存 ' + stock(station) + ' / ' + station.capacity + ' 辆'
    + (heat.value && station.active ? '，可借库存占容量 ' + fmt(ratio(station) * 100, 1) + '%' : '')
}
function markerLabel(station: MapStation) {
  const element = document.createElement('span')
  element.textContent = stationLabel(station) + '，预留 ' + reserved(station) + ' 辆'
  return element
}
function showStations() {
  const ids = new Set(props.stations.map(station => station.id))
  for (const [id, marker] of markers) {
    if (!ids.has(id)) {
      stationsLayer.removeLayer(marker)
      markers.delete(id)
      dragging.delete(id)
    }
  }
  for (const station of props.stations) {
    if (dragging.has(station.id)) continue
    const location = latLng([station.x, station.y])
    let marker = markers.get(station.id)
    if (!marker) {
      const id = station.id
      marker = L.marker(location, { icon: stationIcon(station), draggable: Boolean(props.editable), keyboard: true })
        .bindTooltip(markerLabel(station)).addTo(stationsLayer)
      marker.on('click', () => emit('select', id))
      marker.on('dragstart', () => dragging.add(id))
      marker.on('dragend', event => {
        const target = event.target as Marker
        const position = target.getLatLng()
        const old = props.stations.find(item => item.id === id)
        dragging.delete(id)
        if (old) target.setLatLng(latLng([old.x, old.y]))
        if (bounds().contains(position)) emit('move', id, fromMap(position.lat, position.lng, props.info.height))
      })
      markers.set(id, marker)
    } else {
      marker.setLatLng(location).setIcon(stationIcon(station)).setTooltipContent(markerLabel(station))
    }
    const element = marker.getElement()
    element?.setAttribute('aria-label', stationLabel(station))
    element?.setAttribute('data-station', station.id)
    marker.setZIndexOffset(station.id === props.selected ? 400 : 100)
    if (props.editable) marker.dragging?.enable()
    else marker.dragging?.disable()
  }
}
function showRoutes() {
  routes.clearLayers()
  for (const task of props.tasks) {
    if (!task.route.length || task.id !== props.taskId && (props.taskId || task.status !== 'transporting')) continue
    L.polyline(task.route.map(latLng), { color: '#734bb4', weight: 5, opacity: 0.88, interactive: false }).addTo(routes)
    if (props.fleet) continue
    const point = routePoint(task.route, taskProgress(task, props.time))
    const dot = L.circleMarker(latLng(point), { radius: 7, weight: 3, color: 'white', fillColor: '#734bb4', fillOpacity: 1 })
    dot.bindTooltip('运输 ' + task.quantity + ' 辆').addTo(routes)
    dot.getElement()?.setAttribute('data-transport', task.id)
  }
}
function fleetIcon(offset: number) {
  return L.divIcon({ className: 'fleet-pin', html: '<span aria-hidden="true"></span>',
    iconSize: [33, 24], iconAnchor: [-offset, 26], tooltipAnchor: [16 + offset, -26] })
}
function showFleet() {
  const visible = (props.fleet ?? []).filter(vehicle => bounds().contains(latLng(vehicle.position)))
  const ids = new Set(visible.map(vehicle => vehicle.id))
  for (const [id, { marker }] of vehicleMarkers) {
    if (ids.has(id)) continue
    fleetLayer.removeLayer(marker)
    vehicleMarkers.delete(id)
  }
  const occupied = new Map<string, number>()
  for (const vehicle of visible) {
    const point = latLng(vehicle.position)
    const position = vehicle.position.join(',')
    const offset = occupied.get(position) ?? 0
    occupied.set(position, offset + 35)
    const label = vehicle.id + '，' + fleetStatus[vehicle.status] + '，载量 ' + vehicle.cargo + ' / ' + vehicle.capacity + ' 辆'
    const tooltip = document.createElement('span')
    tooltip.textContent = label
    const existing = vehicleMarkers.get(vehicle.id)
    const marker = existing?.marker ?? L.marker(point, { icon: fleetIcon(offset), zIndexOffset: 600, keyboard: true })
      .bindTooltip(tooltip).addTo(fleetLayer)
    if (existing && existing.offset !== offset) marker.setIcon(fleetIcon(offset))
    marker.setLatLng(point).setTooltipContent(tooltip)
    vehicleMarkers.set(vehicle.id, { marker, offset })
    const element = marker.getElement()
    element?.setAttribute('data-fleet', vehicle.id)
    element?.setAttribute('aria-label', label)
    element?.setAttribute('data-position', position)
  }
}
function focus() {
  if (props.choosing) return
  const station = props.stations.find(item => item.id === props.selected)
  if (!station) return
  map.panInside(latLng([station.x, station.y]), { animate: false, padding: [40, 40] })
  markers.get(station.id)?.openTooltip()
}
onMounted(() => {
  if (!mapElement.value) return
  map = L.map(mapElement.value, {
    crs: L.CRS.Simple, minZoom: -8, maxZoom: 4, zoomSnap: 0.25, zoomDelta: 0.5,
    attributionControl: false, maxBoundsViscosity: 1, inertia: false, zoomAnimation: false,
  })
  map.createPane('campus-base').style.zIndex = '200'
  background = L.layerGroup().addTo(map)
  roadLayer = L.layerGroup().addTo(map)
  routes = L.layerGroup().addTo(map)
  stationsLayer = L.layerGroup().addTo(map)
  fleetLayer = L.layerGroup().addTo(map)
  map.on('zoomend', () => { panBounds(); showDetail() })
  map.on('click', event => {
    if (props.choosing && bounds().contains(event.latlng))
      emit('place', fromMap(event.latlng.lat, event.latlng.lng, props.info.height))
  })
  showBase()
  showRoads()
  showStations()
  showRoutes()
  showFleet()
  observer = new ResizeObserver(() => {
    if (!mapElement.value?.clientWidth || !mapElement.value.clientHeight) return
    const wasFitted = map.getZoom() === fittedZoom
    map.invalidateSize({ animate: false })
    updateFitZoom()
    if (wasFitted) fit()
    else { panBounds(); showDetail() }
  })
  observer.observe(mapElement.value)
})
watch(() => props.info, () => { if (map) { showBase(); showRoads(); showStations(); showRoutes(); showFleet() } })
watch([roadsVisible, closed, () => props.roads], () => { if (map) showRoads() })
watch(() => [props.stations, props.editable, props.selected, heat.value], () => { if (map) showStations() })
watch(() => props.selected, () => { if (map) focus() })
watch(() => [props.tasks, props.time, props.taskId, props.fleet !== undefined], () => { if (map) showRoutes() })
watch(() => props.fleet, () => { if (map) showFleet() })
onBeforeUnmount(() => { observer?.disconnect(); map?.remove() })
</script>

<template>
  <div class="map-frame">
    <div class="map-controls toolbar">
      <label class="check"><input v-model="roadsVisible" type="checkbox" :disabled="!roads || roads.version !== info.network_version" />显示道路</label>
      <label v-if="inventory" class="check"><input v-model="heat" type="checkbox" />库存热力图</label>
      <button class="compact" @click="fit">全图</button>
    </div>
    <div ref="mapElement" class="campus-map" :class="{ choosing }"
      :data-labels="detailVisible ? 'detail' : 'overview'" aria-label="校园站点地图" />
    <p v-if="failed" class="banner error" role="alert">底图加载失败。</p>
    <div class="map-legend">
      <template v-if="heat">
        <strong>可借库存占容量</strong>
        <span v-for="band in bands" :key="band.id"><i class="legend-dot inventory-pin" :data-inventory-band="band.id" />{{ band.label }}</span>
      </template>
      <template v-else>
        <span><i class="legend-dot normal" />正常</span><span><i class="legend-dot empty" />缺车</span>
        <span><i class="legend-dot full" />满载</span>
      </template>
      <span><i class="legend-dot inactive" />已停用</span>
      <span v-if="roadsVisible"><i class="legend-line" />跨校区道路</span>
      <span v-if="tasks.length"><i class="legend-dot route" />调度路线</span>
      <span v-if="fleet?.length"><i class="legend-dot fleet" />调度车</span>
      <span v-if="closed.size"><i class="legend-line closure" />施工封路</span>
      <span v-if="info.profile === 'campus'" class="map-source">依据校方手绘图及 © OpenStreetMap contributors 概化</span>
      <span v-else-if="info.synthetic" class="map-source">{{ info.profile === 'fixture' ? '虚拟联调底图' : '合成数据' }}</span>
    </div>
  </div>
</template>
