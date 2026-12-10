<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ConfigPanel from '../components/ConfigPanel.vue'
import DecisionLog from '../components/DecisionLog.vue'
import RunBar from '../components/RunBar.vue'
import SimMap from '../components/SimMap.vue'
import StationInsight from '../components/StationInsight.vue'
import TrendPanel from '../components/TrendPanel.vue'
import { getPath, select, sim } from '../sim/store'

const tab = ref<'station' | 'decisions' | 'trend'>('decisions')
const locked = computed(() => !!sim.run && ['running', 'paused'].includes(sim.run.status))
const stations = computed(() => {
  if (sim.run) return sim.run.stations
  // 未开始时按所选场景的初始库存显示（工作日场景为早 7 点的分布）
  const field = sim.setup?.schema.groups.flatMap(g => g.fields).find(f => f.path === 'scenario_id')
  const layout = field?.options?.find(o => o.value === getPath(sim.config, 'scenario_id'))?.initial_stock
  return (sim.setup?.stations ?? []).map(s => layout?.[s.id] != null ? { ...s, initial_stock: Math.min(s.capacity, layout[s.id]) } : s)
})
watch(() => sim.selected, id => { if (id) tab.value = 'station' })
</script>

<template>
  <div v-if="sim.setup" class="sim-page">
    <ConfigPanel :locked="locked" />
    <section class="stage">
      <RunBar v-if="sim.run" />
      <div v-else class="intro">
        <h2>校园共享单车调度仿真</h2>
        <p>在左侧设置需求、调度车队和调度策略，然后开始仿真。仿真会按真实时钟推进一天：
          用户借还车按需求随机发生，调度系统每隔一段时间预测各站未来的缺车和满站，规划调度车的取送路线。</p>
      </div>
      <SimMap :width="sim.setup.map.width" :height="sim.setup.map.height" :image-url="sim.setup.map.image_url"
        :profile="sim.setup.map.profile" :roads="sim.setup.roads.edges" :stations="stations"
        :vehicles="sim.run?.vehicles ?? []" :routes="sim.run?.routes ?? []" :events="sim.run?.events ?? []"
        :selected="sim.selected" @select="select" />
    </section>
    <aside class="side">
      <nav class="tabs">
        <button :class="{ on: tab === 'decisions' }" @click="tab = 'decisions'">调度决策</button>
        <button :class="{ on: tab === 'station' }" @click="tab = 'station'">站点分析</button>
        <button :class="{ on: tab === 'trend' }" @click="tab = 'trend'">全天趋势</button>
      </nav>
      <div class="side-body">
        <DecisionLog v-if="tab === 'decisions'" />
        <StationInsight v-else-if="tab === 'station'" />
        <TrendPanel v-else />
      </div>
    </aside>
  </div>
  <div v-else class="loading">{{ sim.error || '正在连接后端…' }}</div>
</template>
