<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ConfigPanel from '../components/ConfigPanel.vue'
import DecisionLog from '../components/DecisionLog.vue'
import RunBar from '../components/RunBar.vue'
import SimMap from '../components/SimMap.vue'
import StationInsight from '../components/StationInsight.vue'
import Timeline from '../components/Timeline.vue'
import TrendPanel from '../components/TrendPanel.vue'
import { clock } from '../sim/format'
import { heatAt } from '../sim/heat'
import { select, sim } from '../sim/store'

const tab = ref<'station' | 'decisions' | 'trend'>('decisions')
const locked = computed(() => !!sim.run && ['running', 'paused'].includes(sim.run.status))
/** 地图显示的状态：回看时用那一刻的快照，否则用实时状态 */
const view = computed(() => (sim.replay != null && sim.frame) ? sim.frame : sim.run)
const stations = computed(() => view.value?.stations ?? sim.setup?.stations ?? [])
const heat = computed(() => sim.run
  ? heatAt(sim.heat, sim.heatMode, sim.replay ?? sim.run.sim_time_sec, sim.heatWindow) : null)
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
        :vehicles="view?.vehicles ?? []" :routes="view?.routes ?? []" :events="view?.events ?? []"
        :selected="sim.selected" :heat="heat" :heat-mode="sim.heatMode" @select="select">
        <div v-if="sim.run && sim.replay != null" class="replay-badge">
          回看 {{ clock(sim.run.start_minute, sim.frame?.sim_time_sec ?? sim.replay) }}<small>（实时 {{ clock(sim.run.start_minute, sim.run.sim_time_sec) }}）</small>
        </div>
      </SimMap>
      <Timeline v-if="sim.run" />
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
