<script setup lang="ts">
import { computed } from 'vue'
import EChart from './EChart.vue'
import { clock, num } from '../sim/format'
import { sim } from '../sim/store'

const ins = computed(() => sim.insight)
const run = computed(() => sim.run)
const minutes = computed(() => (ins.value ? Math.round(ins.value.horizon_sec / 60) : 0))
const t = (sec: number) => clock(run.value?.start_minute ?? 0, sec)

const fOption = computed(() => {
  const i = ins.value!
  const [low, high] = i.interval
  return {
    grid: { left: 44, right: 16, top: 26, bottom: 34 },
    tooltip: { trigger: 'axis', valueFormatter: (v: number) => num(v, 2) + ' 次' },
    xAxis: { type: 'category', name: '库存 x', nameLocation: 'middle', nameGap: 22, data: i.unsatisfaction.map((_, x) => x) },
    yAxis: { type: 'value', name: 'F(x)', nameGap: 8 },
    series: [{
      type: 'line', name: '预计失败次数', data: i.unsatisfaction, symbol: 'none', smooth: true, lineStyle: { width: 2.5, color: '#2563eb' },
      markArea: { silent: true, itemStyle: { color: 'rgba(22,163,74,0.10)' }, data: [[{ xAxis: low, name: '可接受区间' }, { xAxis: high }]] },
      markLine: { symbol: 'none', label: { formatter: '{b}' }, data: [
        { xAxis: i.optimal, name: '最优 x*=' + i.optimal, lineStyle: { color: '#16a34a', type: 'solid' } },
        { xAxis: Math.min(i.stock, i.capacity), name: '当前 ' + i.stock, lineStyle: { color: '#dc2626', type: 'dashed' } },
      ] },
    }],
  }
})

const pathOption = computed(() => {
  const i = ins.value!
  return {
    grid: { left: 40, right: 16, top: 22, bottom: 30 },
    tooltip: { trigger: 'axis', valueFormatter: (v: number) => num(v, 1) + ' 辆' },
    xAxis: { type: 'category', data: i.forecast_path.map(([s]) => t(s)), axisLabel: { interval: 'auto' } },
    yAxis: { type: 'value', min: (v: { min: number }) => Math.min(0, Math.floor(v.min)), max: (v: { max: number }) => Math.max(i.capacity, Math.ceil(v.max)) },
    series: [{
      type: 'line', name: '预测库存（不调度）', data: i.forecast_path.map(([, v]) => v), symbol: 'none', lineStyle: { color: '#f59e0b', width: 2 },
      areaStyle: { color: 'rgba(245,158,11,0.10)' },
      markLine: { symbol: 'none', silent: true, data: [
        { yAxis: 0, name: '缺车线', lineStyle: { color: '#dc2626' }, label: { formatter: '缺车' } },
        { yAxis: i.capacity, name: '满站线', lineStyle: { color: '#7c3aed' }, label: { formatter: '满站' } },
      ] },
    }],
  }
})

const historyOption = computed(() => {
  const s = sim.series
  const id = ins.value?.station_id
  if (!s || !id || !s.stocks[id]) return null
  return {
    grid: { left: 40, right: 16, top: 14, bottom: 30 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: s.time_sec.map(t), axisLabel: { interval: 'auto' } },
    yAxis: { type: 'value', max: ins.value!.capacity },
    series: [{ type: 'line', data: s.stocks[id], symbol: 'none', step: 'end', lineStyle: { color: '#0ea5e9' }, areaStyle: { color: 'rgba(14,165,233,0.10)' } }],
  }
})
</script>

<template>
  <div v-if="!sim.selected" class="empty">在地图上点击一个站点，查看它的预测与最优库存。</div>
  <div v-else-if="!ins" class="empty">{{ run ? '计算中…' : '开始仿真后可查看站点的预测与最优库存。' }}</div>
  <div v-else class="insight">
    <h3>{{ ins.name }}</h3>
    <div class="facts">
      <div><span>当前库存</span><b>{{ ins.stock }} / {{ ins.capacity }}</b></div>
      <div><span>未来 {{ minutes }} 分钟</span><b>借 {{ num(ins.expected_borrow) }} · 还 {{ num(ins.expected_return) }}</b></div>
      <div><span>预计开始缺车</span><b :class="{ bad: ins.first_shortage_sec != null }">{{ ins.first_shortage_sec == null ? '窗口内不会' : t(ins.first_shortage_sec) }}</b></div>
      <div><span>预计开始满站</span><b :class="{ warn: ins.first_full_sec != null }">{{ ins.first_full_sec == null ? '窗口内不会' : t(ins.first_full_sec) }}</b></div>
      <div><span>累计借车失败</span><b>{{ ins.borrow_failed }} 次</b></div>
      <div><span>累计缺车</span><b>{{ num(ins.shortage_min, 0) }} 分钟</b></div>
    </div>

    <h4>生灭过程：库存与不满意度 F(x)</h4>
    <p v-if="ins.expected_borrow + ins.expected_return < 0.05" class="explain">
      未来 {{ minutes }} 分钟内这个站几乎没有借还需求，任何库存的不满意度都接近 0，不需要调度。
    </p>
    <p v-else class="explain">
      把借车、还车看作随机到达，F(x) 是从库存 x 出发、未来 {{ minutes }} 分钟内<b>预计借不到车 + 还不进车</b>的次数。
      最优库存 <b>x* = {{ ins.optimal }}</b>，不满意度不超过最小值 + {{ ins.tolerance }} 的
      <b>[{{ ins.interval[0] }}, {{ ins.interval[1] }}]</b> 都可接受；当前 {{ ins.stock }} 辆时
      F = {{ num(ins.unsatisfaction_now, 2) }}（最优 {{ num(ins.unsatisfaction_best, 2) }}）。
      <template v-if="ins.stock < ins.interval[0]">需要<b class="bad">补 {{ ins.interval[0] - ins.stock }} 辆</b>。</template>
      <template v-else-if="ins.stock > ins.interval[1]">可以<b class="warn">取走 {{ ins.stock - ins.interval[1] }} 辆</b>。</template>
      <template v-else>当前库存在可接受区间内。</template>
    </p>
    <EChart :option="fOption" :height="200" />

    <h4>预测：不调度时的库存走势</h4>
    <EChart :option="pathOption" :height="170" />

    <template v-if="historyOption">
      <h4>实际库存（本次运行）</h4>
      <EChart :option="historyOption" :height="140" />
    </template>
  </div>
</template>
