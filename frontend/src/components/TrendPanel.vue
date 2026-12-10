<script setup lang="ts">
import { computed } from 'vue'
import EChart from './EChart.vue'
import { clock } from '../sim/format'
import { sim } from '../sim/store'

const labels = computed(() => (sim.series?.time_sec ?? []).map(s => clock(sim.run?.start_minute ?? 0, s)))
const base = (y: any) => ({
  grid: { left: 42, right: 14, top: 26, bottom: 28 }, tooltip: { trigger: 'axis' },
  xAxis: { type: 'category', data: labels.value, axisLabel: { interval: 'auto' } }, yAxis: y,
})
const rateOption = computed(() => ({
  ...base({ type: 'value', min: (v: { min: number }) => Math.max(0, Math.floor(v.min * 20) / 20), max: 1,
    axisLabel: { formatter: (v: number) => Math.round(v * 100) + '%' } }),
  series: [{ type: 'line', name: '累计借车成功率', symbol: 'none', data: sim.series?.borrow_success_rate ?? [], lineStyle: { color: '#16a34a' }, areaStyle: { color: 'rgba(22,163,74,0.08)' } }],
}))
const stationOption = computed(() => ({
  ...base({ type: 'value', minInterval: 1 }),
  legend: { top: 0, right: 0, itemWidth: 14 },
  series: [
    { type: 'line', name: '空站数', symbol: 'none', step: 'end', data: sim.series?.empty_stations ?? [], lineStyle: { color: '#dc2626' }, itemStyle: { color: '#dc2626' }, areaStyle: { color: 'rgba(220,38,38,0.08)' } },
    { type: 'line', name: '忙碌调度车', symbol: 'none', step: 'end', data: sim.series?.busy_vehicles ?? [], lineStyle: { color: '#2563eb' }, itemStyle: { color: '#2563eb' } },
  ],
}))
const cargoOption = computed(() => ({
  ...base({ type: 'value', minInterval: 1 }),
  series: [{ type: 'line', name: '车队在载单车', symbol: 'none', step: 'end', data: sim.series?.fleet_cargo ?? [], lineStyle: { color: '#f59e0b' }, areaStyle: { color: 'rgba(245,158,11,0.12)' } }],
}))
</script>

<template>
  <div v-if="!sim.series" class="empty">开始仿真后显示全天趋势。</div>
  <div v-else class="trends">
    <h4>累计借车成功率</h4><EChart :option="rateOption" :height="170" />
    <h4>空站数与忙碌调度车</h4><EChart :option="stationOption" :height="170" />
    <h4>车队在载单车</h4><EChart :option="cargoOption" :height="150" />
  </div>
</template>
