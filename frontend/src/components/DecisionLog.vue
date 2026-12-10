<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import EChart from './EChart.vue'
import { clock, colorOf, num, reasonText } from '../sim/format'
import { sim, stationName } from '../sim/store'
import type { PlanStop } from '../sim/types'

const run = computed(() => sim.run)
const t = (sec: number | null) => (sec == null ? '—' : clock(run.value?.start_minute ?? 0, sec))
const items = computed(() => [...sim.decisions].reverse())
const pick = ref<number | null>(null)          // 选中的规划时刻（now_sec）；null = 最新一次有路线的
const followLatest = ref(true)
const current = computed(() => {
  if (!items.value.length) return null
  if (!followLatest.value && pick.value != null) return items.value.find(d => d.now_sec === pick.value) ?? null
  return items.value.find(d => d.routes.length) ?? items.value[0]
})
watch(() => sim.run?.run_id, () => { followLatest.value = true; pick.value = null })
function choose(sec: number) { pick.value = sec; followLatest.value = false }

const ids = computed(() => run.value?.vehicles.map(v => v.id) ?? [])
const objectiveRows = computed(() => {
  const o = current.value?.objective
  if (!o) return []
  return [
    ['未补缺口', o.unmet_shortage, '辆'], ['未腾满站', o.unmet_overflow, '辆'],
    ['预计晚到', o.late_bike_min, '辆·分钟'], ['车辆行驶', o.travel_min, '分钟'],
    ['候车等待', o.wait_min ?? 0, '分钟'], ['目标函数', o.total, ''],
  ] as [string, number, string][]
})
const alnsOption = computed(() => {
  const s = current.value?.search
  if (!s || !s.history.length) return null
  return {
    grid: { left: 48, right: 16, top: 24, bottom: 30 },
    tooltip: { trigger: 'axis', valueFormatter: (v: number) => num(v, 1) },
    xAxis: { type: 'category', name: '迭代', nameLocation: 'middle', nameGap: 20, data: s.history.map((_, i) => i + 1) },
    yAxis: { type: 'value', scale: true, name: '目标值' },
    series: [{
      type: 'line', data: s.history, symbol: 'none', step: 'end', lineStyle: { color: '#2563eb', width: 2 }, areaStyle: { color: 'rgba(37,99,235,0.08)' },
      markLine: { symbol: 'none', data: [{ yAxis: s.baseline_cost, name: '最近邻初始解', label: { formatter: '最近邻 {c}' }, lineStyle: { color: '#94a3b8', type: 'dashed' } }] },
    }],
  }
})
const improvement = computed(() => {
  const s = current.value?.search
  if (!s || !s.baseline_cost) return null
  return (s.baseline_cost - s.best_cost) / s.baseline_cost
})
const weights = computed(() => {
  const s = current.value?.search
  if (!s) return []
  const names: Record<string, string> = { random: '随机移除', worst: '最差移除', related: '相关移除', greedy: '贪心插入', regret2: '后悔值插入' }
  return [...Object.entries(s.destroy_weights), ...Object.entries(s.repair_weights)].map(([k, v]) => [names[k] ?? k, v] as [string, number])
})
/** 停靠原因：取车区分“给满站腾位”和“从车多的站取车供给缺车站”。 */
function why(s: PlanStop) {
  const st = current.value?.stations.find(x => x.station_id === s.station_id)
  if (s.reason === 'surplus' && st && st.overflow > 0)
    return st.first_full_sec != null ? `腾位：预计 ${t(st.first_full_sec)} 满站` : '腾位：预计满站'
  if (s.reason === 'surplus') return '取车：车多，供给缺车站'
  if (s.reason === 'deficit' && st?.first_shortage_sec != null) return `补车：预计 ${t(st.first_shortage_sec)} 缺车`
  return reasonText[s.reason] ?? s.reason
}
const unmet = computed(() => (current.value?.unassigned ?? []).filter(u => u.action === 'dropoff'))
const pressing = computed(() => (current.value?.stations ?? []).filter(s => s.demand > 0 || s.overflow > 0 || s.supply > 0)
  .sort((a, b) => (b.demand + b.overflow) - (a.demand + a.overflow)))
</script>

<template>
  <div v-if="!run" class="empty">开始仿真后显示每次调度规划</div>
  <div v-else-if="!items.length" class="empty">暂无规划，可点「立即规划」</div>
  <div v-else class="decisions">
    <div class="timeline">
      <button v-for="d in items.slice(0, 40)" :key="d.now_sec" class="tick"
        :class="{ on: current?.now_sec === d.now_sec, has: d.routes.length, bad: !d.accepted }"
        :title="d.routes.length ? d.routes.length + ' 条路线' : '无调度'" @click="choose(d.now_sec)">
        {{ t(d.now_sec) }}<i class="dots"><i v-for="k in Math.min(d.routes.length, 4)" :key="k" /></i>
      </button>
    </div>
    <label class="follow"><input v-model="followLatest" type="checkbox" />跟随最新</label>

    <template v-if="current">
      <h3>{{ t(current.now_sec) }} 的规划</h3>
      <p v-if="!current.accepted" class="error">执行方拒绝：{{ current.error }}</p>
      <p v-if="!current.routes.length" class="hint">本次无需调度</p>

      <div v-for="r in current.routes" :key="r.vehicle_id" class="route-card" :style="{ '--c': colorOf(r.vehicle_id, ids) }">
        <header><b>{{ r.vehicle_id }}</b><span>从 {{ stationName(r.start_station_id) }} · {{ t(r.start_sec) }} 出发</span></header>
        <div class="scroll"><table>
          <thead><tr><th>#</th><th>站点</th><th>动作</th><th>原因</th><th>到达</th><th>截止</th><th>车上</th></tr></thead>
          <tbody>
            <tr v-for="(s, i) in r.stops" :key="i" :class="{ late: s.late_sec > 0 }">
              <td>{{ i + 1 }}</td><td>{{ stationName(s.station_id) }}</td>
              <td :class="s.action">{{ s.action === 'pickup' ? '取' : '送' }} {{ s.quantity }}</td>
              <td>{{ why(s) }}</td>
              <td>{{ t(s.eta_sec) }}<small v-if="s.wait_sec" class="wait"><br />候车 {{ Math.round(s.wait_sec / 60) }} 分，{{ t(s.ready_sec ?? s.eta_sec) }} 装</small></td>
              <td>{{ t(s.deadline_sec) }}<small v-if="s.late_sec > 0" class="bad"> 晚 {{ Math.round(s.late_sec / 60) }} 分</small></td>
              <td>{{ s.load_after }}</td>
            </tr>
          </tbody>
        </table></div>
      </div>

      <div v-if="unmet.length" class="unassigned" title="车辆不够、赶不及，或超过单次取车上限">
        <b class="bad">没能补上的缺口：</b>
        <span v-for="u in unmet" :key="u.station_id">{{ stationName(u.station_id) }} 缺 {{ u.quantity }}</span>
      </div>

      <h4>目标函数分项</h4>
      <div class="facts small">
        <div v-for="[label, value, unit] in objectiveRows" :key="label"><span>{{ label }}</span><b>{{ num(value, 1) }} {{ unit }}</b></div>
      </div>

      <template v-if="alnsOption">
        <h4 title="从最近邻解出发，每轮拆掉部分停靠点再重新插入，按模拟退火决定是否接受">ALNS 搜索过程</h4>
        <p class="stat-line">
          <span>{{ current.search!.iterations }} 轮</span>
          <span>{{ num(current.search!.baseline_cost, 1) }} → <b>{{ num(current.search!.best_cost, 1) }}</b></span>
          <b v-if="improvement && improvement > 0" class="good">−{{ num(improvement * 100, 1) }}%</b>
          <span v-else class="muted">沿用最近邻</span>
        </p>
        <EChart :option="alnsOption" :height="170" />
        <div class="weights" title="算子最终权重：效果越好的算子越常被选中">
          <span v-for="[name, w] in weights" :key="name">{{ name }} <b>{{ num(w, 2) }}</b></span>
        </div>
      </template>

      <h4>本次需要处理的站点</h4>
      <table class="compact">
        <thead><tr><th>站点</th><th>缺口</th><th>需腾</th><th>可取</th><th>预计缺车</th><th>预计满站</th></tr></thead>
        <tbody>
          <tr v-for="s in pressing" :key="s.station_id">
            <td>{{ stationName(s.station_id) }}</td><td :class="{ bad: s.demand }">{{ s.demand || '' }}</td>
            <td :class="{ warn: s.overflow }">{{ s.overflow || '' }}</td><td>{{ s.supply || '' }}</td>
            <td>{{ t(s.first_shortage_sec) }}</td><td>{{ t(s.first_full_sec) }}</td>
          </tr>
        </tbody>
      </table>
    </template>
  </div>
</template>
