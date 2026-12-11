<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import ConfigPanel from '../components/ConfigPanel.vue'
import DecisionLog from '../components/DecisionLog.vue'
import RunBar from '../components/RunBar.vue'
import SimMap from '../components/SimMap.vue'
import StationInsight from '../components/StationInsight.vue'
import Timeline from '../components/Timeline.vue'
import TrendPanel from '../components/TrendPanel.vue'
import { clock } from '../sim/format'
import { heatAt } from '../sim/heat'
import logo from '../assets/logo.svg'
import { getPath, select, sim, start } from '../sim/store'

const tab = ref<'station' | 'decisions' | 'trend'>('decisions')
const locked = computed(() => !!sim.run && ['running', 'paused'].includes(sim.run.status))
/** 地图显示的状态：回看时用那一刻的快照，否则用实时状态 */
const view = computed(() => (sim.replay != null && sim.frame) ? sim.frame : sim.run)
const stations = computed(() => view.value?.stations ?? sim.setup?.stations ?? [])
const heat = computed(() => sim.run
  ? heatAt(sim.heat, sim.heatMode, sim.replay ?? sim.run.sim_time_sec, sim.heatWindow) : null)
watch(() => sim.selected, id => { if (id) tab.value = 'station' })

/** 浮动面板遮住的地图边距（与 style.css 中 .sim-page 的面板宽度、间距一致） */
const vw = ref(window.innerWidth)
const onResize = () => { vw.value = window.innerWidth }
window.addEventListener('resize', onResize)
onBeforeUnmount(() => window.removeEventListener('resize', onResize))
const inset = computed<[number, number, number, number]>(() => {
  if (vw.value <= 1000) return [0, 0, 0, 0]
  const narrow = vw.value <= 1300
  const gap = narrow ? 10 : 12
  return [0, (narrow ? 360 : 408) + gap * 2, sim.run ? 118 : 0, (narrow ? 256 : 288) + gap * 2]
})

/** 准备就绪卡片上的当前配置摘要 */
const fields = computed(() => sim.setup?.schema.groups.flatMap(g => g.fields) ?? [])
const optionLabel = (path: string) => fields.value.find(f => f.path === path)?.options
  ?.find(o => o.value === getPath(sim.config, path))?.label
const summary = computed(() => [
  optionLabel('scenario_id'), `${getPath(sim.config, 'fleet.count')} 辆调度车`,
  optionLabel('dispatch.method'), `需求 ${getPath(sim.config, 'demand.scale')}×`,
].filter(Boolean))
</script>

<template>
  <div v-if="sim.setup" class="sim-page" :class="{ live: !!sim.run }">
    <!-- 底图铺满整页，其余面板悬浮在地图上 -->
    <SimMap class="sim-map" :width="sim.setup.map.width" :height="sim.setup.map.height" :image-url="sim.setup.map.image_url"
      :profile="sim.setup.map.profile" :roads="sim.setup.roads.edges" :stations="stations"
      :vehicles="view?.vehicles ?? []" :routes="view?.routes ?? []" :events="view?.events ?? []"
      :selected="sim.selected" :heat="heat" :heat-mode="sim.heatMode" :inset="inset" @select="select">
      <div v-if="sim.run && sim.replay != null" class="replay-badge">
        回看 {{ clock(sim.run.start_minute, sim.frame?.sim_time_sec ?? sim.replay) }}
      </div>
    </SimMap>
    <ConfigPanel :locked="locked" />
    <section class="stage">
      <RunBar v-if="sim.run" />
      <div v-else class="ready">
        <img :src="logo" alt="" />
        <div class="ready-text">
          <b>准备就绪</b>
          <span class="ready-tags"><i v-for="t in summary" :key="t">{{ t }}</i></span>
        </div>
        <button class="primary" :disabled="sim.busy" @click="start">▶ 开始仿真</button>
      </div>
      <div class="stage-fill" />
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
