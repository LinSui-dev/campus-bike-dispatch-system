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
/** 两侧面板是否展开（记在本机浏览器里，读写失败时默认展开） */
const remember = (key: string) => { try { return localStorage.getItem(key) !== '0' } catch { return true } }
const leftOpen = ref(remember('sim.leftOpen'))
const rightOpen = ref(remember('sim.rightOpen'))
watch([leftOpen, rightOpen], ([l, r]) => {
  try { localStorage.setItem('sim.leftOpen', l ? '1' : '0'); localStorage.setItem('sim.rightOpen', r ? '1' : '0') } catch { /* 忽略 */ }
})
const inset = computed<[number, number, number, number]>(() => {
  if (vw.value <= 1000) return [0, 0, 0, 0]
  const narrow = vw.value <= 1300
  const gap = narrow ? 10 : 12
  const left = leftOpen.value ? (narrow ? 264 : 300) : 0
  const right = rightOpen.value ? (narrow ? 360 : 400) : 0
  // 顶部：运行条 + 指标（或“准备就绪”卡片）；底部：时间轴
  return [sim.run ? 150 : 80, right + gap, sim.run ? 104 : 0, left + gap]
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
  <div v-if="sim.setup" class="sim-page" :class="{ live: !!sim.run, 'no-left': !leftOpen, 'no-right': !rightOpen }">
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
    <button class="dock-toggle left" :title="leftOpen ? '收起运行配置' : '展开运行配置'" @click="leftOpen = !leftOpen">
      <svg viewBox="0 0 10 10"><path :d="leftOpen ? 'M6.5 1.5 3 5l3.5 3.5' : 'M3.5 1.5 7 5 3.5 8.5'" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <button class="dock-toggle right" :title="rightOpen ? '收起右侧面板' : '展开右侧面板'" @click="rightOpen = !rightOpen">
      <svg viewBox="0 0 10 10"><path :d="rightOpen ? 'M3.5 1.5 7 5 3.5 8.5' : 'M6.5 1.5 3 5l3.5 3.5'" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <section class="stage">
      <RunBar v-if="sim.run" />
      <div v-else class="ready">
        <img :src="logo" alt="" />
        <div class="ready-text">
          <b>准备就绪</b>
          <span class="ready-tags"><i v-for="t in summary" :key="t">{{ t }}</i></span>
        </div>
        <button class="primary" :disabled="sim.busy" @click="start">开始仿真</button>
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
