<script setup lang="ts">
import { computed, onActivated, onMounted, ref } from 'vue'
import SimMap from '../components/SimMap.vue'
import { api } from '../sim/api'
import { zoneColor } from '../sim/format'
import { reloadStations, sim } from '../sim/store'
import type { Point, StationsView } from '../sim/types'

const view = ref<StationsView | null>(null)
const error = ref('')
const saving = ref<string | null>(null)
const selected = ref<string | null>(null)
const placing = ref(false)
const filter = ref<'all' | 'active' | 'inactive'>('all')
const ZONE_NOTE: Record<string, string> = {
  宿舍: '上课前借车、下课和饭后还车', 教学: '每节课到达 ≈ 0.8 × 车位数', 图书馆: '饭后与晚间自习',
  食堂: '饭点集中还车、饭后借车', 体育: '下午运动', 活动: '只受大型活动影响', 办公: '不参与日常通勤',
}

async function load() {
  try { view.value = await api.stations(); error.value = '' } catch (e) { error.value = (e as Error).message }
}
onMounted(load)
onActivated(load)

const rows = computed(() => (view.value?.stations ?? [])
  .filter(s => filter.value === 'all' || (filter.value === 'active') === s.active)
  .sort((a, b) => Number(b.active) - Number(a.active) || a.campus.localeCompare(b.campus) || a.id.localeCompare(b.id)))
const busy = computed(() => !!sim.run && ['running', 'paused', 'completed', 'stopped'].includes(sim.run.status))

async function apply(task: () => Promise<StationsView>, id: string) {
  saving.value = id
  try {
    view.value = await task()
    error.value = ''
    await reloadStations()
  } catch (e) {
    const message = (e as Error).message
    await load()
    error.value = message        // load 成功会清空错误，这里再写回
  } finally { saving.value = null }
}
function patch(id: string, field: string, raw: string | boolean) {
  const value = typeof raw === 'boolean' || field === 'name' || field === 'zone' ? raw : Math.round(Number(raw))
  if (typeof value === 'number' && !Number.isFinite(value)) return
  apply(() => api.patchStation(id, { [field]: value }), id)
}
/** 把点击位置投影到最近的道路上（离道路太远则提示），保证新站点在路网上。 */
function snap([x, y]: Point): Point | null {
  let best: { d: number; p: Point } | null = null
  for (const road of sim.setup?.roads.edges ?? []) {
    for (let i = 1; i < road.polyline.length; i++) {
      const [ax, ay] = road.polyline[i - 1], [bx, by] = road.polyline[i]
      const len = (bx - ax) ** 2 + (by - ay) ** 2
      const t = len ? Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / len)) : 0
      const p: Point = [ax + t * (bx - ax), ay + t * (by - ay)]
      const d = Math.hypot(p[0] - x, p[1] - y)
      if (!best || d < best.d) best = { d, p }
    }
  }
  return best && best.d <= 150 ? best.p : null
}
function place(point: Point) {
  placing.value = false
  const onRoad = snap(point)
  if (!onRoad) { error.value = '请点在道路附近（新站点会自动放到最近的道路上）'; return }
  apply(() => api.createStation({ x: onRoad[0], y: onRoad[1], zone: '教学', capacity: 40, initial_stock: 0 }), 'new')
}
function remove(id: string) { apply(() => api.deleteStation(id), id) }
</script>

<template>
  <div v-if="sim.setup" class="stations-page">
    <section class="stage">
      <div class="station-summary" v-if="view">
        <div><span>启用站点</span><b>{{ view.summary.active }}</b><small>共 {{ view.stations.length }} 个</small></div>
        <div><span>单车总数</span><b>{{ view.summary.bikes }}</b><small>= 各站早 7 点库存之和</small></div>
        <div><span>车位总数</span><b>{{ view.summary.docks }}</b></div>
        <div><span>教学楼车位</span><b>{{ view.summary.class_size }}</b><small>决定每节课的人流规模</small></div>
        <div><span>工作日预计骑行</span><b>{{ view.summary.weekday_trips }}</b><small>次 / 天（需求强度 1×）</small></div>
      </div>
      <div class="map-wrap">
        <SimMap :width="sim.setup.map.width" :height="sim.setup.map.height" :image-url="sim.setup.map.image_url"
          :profile="sim.setup.map.profile" :roads="sim.setup.roads.edges" :stations="view?.stations ?? []"
          :vehicles="[]" :routes="[]" :events="[]" :selected="selected" editing :placing="placing"
          @select="id => (selected = id)" @place="place" />
        <div class="place-bar">
          <button :class="placing ? 'primary' : ''" :disabled="busy" @click="placing = !placing">
            {{ placing ? '点击地图上的道路放置站点…（再点取消）' : '＋ 新建站点' }}</button>
        </div>
      </div>
    </section>
    <aside class="side station-side">
      <header class="row between">
        <h2>站点设置</h2>
        <select v-model="filter"><option value="all">全部</option><option value="active">已启用</option><option value="inactive">未启用</option></select>
      </header>
      <p class="explain">工作日需求由站点属性和车位数自动生成：改属性、车位或启用新站点，人流随之变化。
        “早 7 点库存”是仿真开始时的车辆分布，合计即单车总数。</p>
      <p v-if="busy" class="error">仿真占用中：请先在仿真页点「重置」，再修改站点。</p>
      <p v-if="error" class="error">{{ error }}</p>
      <div class="scroll">
        <table class="station-table">
          <thead><tr><th>启用</th><th>名称</th><th>属性</th><th>车位</th><th>早 7 点</th><th></th></tr></thead>
          <tbody>
            <tr v-for="s in rows" :key="s.id" :class="{ off: !s.active, on: s.id === selected, saving: saving === s.id }" @click="selected = s.id">
              <td><input type="checkbox" :checked="s.active" :disabled="busy" @change="patch(s.id, 'active', ($event.target as HTMLInputElement).checked)" /></td>
              <td><input class="name" :value="s.name" :disabled="busy" @change="patch(s.id, 'name', ($event.target as HTMLInputElement).value)" />
                <small>{{ s.id }} · {{ s.campus === 'main' ? '主校区' : '东校区' }}</small></td>
              <td><select :value="s.zone" :disabled="busy" :style="{ borderLeft: '4px solid ' + zoneColor(s.zone) }" :title="ZONE_NOTE[s.zone]"
                  @change="patch(s.id, 'zone', ($event.target as HTMLSelectElement).value)">
                  <option v-for="z in view?.zones" :key="z" :value="z">{{ z }}</option></select></td>
              <td><input type="number" min="1" max="500" :value="s.capacity" :disabled="busy" @change="patch(s.id, 'capacity', ($event.target as HTMLInputElement).value)" /></td>
              <td><input type="number" min="0" :max="s.capacity" :value="s.initial_stock" :disabled="busy" @change="patch(s.id, 'initial_stock', ($event.target as HTMLInputElement).value)" /></td>
              <td><button v-if="s.id.startsWith('U')" class="ghost small danger" :disabled="busy" @click.stop="remove(s.id)">删除</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="hint">属性说明：<span v-for="(note, z) in ZONE_NOTE" :key="z"><b :style="{ color: zoneColor(z) }">{{ z }}</b> {{ note }}；</span></p>
    </aside>
  </div>
  <div v-else class="loading">{{ sim.error || '正在连接后端…' }}</div>
</template>
