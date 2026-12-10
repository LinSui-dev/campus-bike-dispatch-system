<script setup lang="ts">
import { computed } from 'vue'
import { clock } from '../sim/format'
import { demandBuckets, HEAT_MODES, HEAT_WINDOWS } from '../sim/heat'
import { live, play, seek, sim, stopPlay } from '../sim/store'

const run = computed(() => sim.run!)
const end = computed(() => run.value.sim_time_sec)
const shown = computed(() => sim.replay ?? end.value)
const buckets = computed(() => demandBuckets(sim.heat, run.value.duration_sec))
const peak = computed(() => Math.max(1, ...buckets.value))
const help = computed(() => HEAT_MODES.find(m => m.value === sim.heatMode)?.help ?? '')
const speeds = [{ v: 300, l: '5 分钟/秒' }, { v: 600, l: '10 分钟/秒' }, { v: 1800, l: '30 分钟/秒' }]
const pos = (t: number) => (t / run.value.duration_sec) * 100 + '%'

function clickTrack(e: MouseEvent) {
  const rect = (e.currentTarget as HTMLElement).getBoundingClientRect()
  stopPlay()
  seek(((e.clientX - rect.left) / rect.width) * run.value.duration_sec)
}
function drag(e: MouseEvent) { if (e.buttons === 1) clickTrack(e) }
</script>

<template>
  <div class="replay-bar">
    <div class="tl-row">
      <label>热力图
        <select v-model="sim.heatMode">
          <option v-for="m in HEAT_MODES" :key="m.value" :value="m.value">{{ m.label }}</option>
        </select>
      </label>
      <select v-if="sim.heatMode === 'demand' || sim.heatMode === 'unmet'" v-model.number="sim.heatWindow">
        <option v-for="w in HEAT_WINDOWS" :key="w.value" :value="w.value">{{ w.label }}</option>
      </select>
      <small class="muted ellipsis" :title="help">{{ help }}</small>
      <button v-if="!sim.playing" title="从当前回看位置（或当天开始）按时间顺序播放" @click="play">▶&nbsp;回放</button>
      <button v-else @click="stopPlay">⏸&nbsp;暂停</button>
      <select v-model.number="sim.playSpeed" title="回放速度">
        <option v-for="s in speeds" :key="s.v" :value="s.v">{{ s.l }}</option>
      </select>
      <button :class="sim.replay == null ? 'on' : 'primary'" :disabled="sim.replay == null" @click="live">
        {{ sim.replay == null ? '● 实时' : '回到实时' }}</button>
    </div>
    <div class="tl-track" title="点击或拖动回看任意时刻；柱高 = 每 15 分钟的借车请求数"
      @mousedown="clickTrack" @mousemove="drag">
      <i v-for="(b, k) in buckets" :key="k" class="bar" :style="{ left: (k / buckets.length) * 100 + '%',
        width: 100 / buckets.length + '%', height: (b / peak) * 100 + '%' }" />
      <div class="done" :style="{ width: pos(end) }" />
      <div class="cursor" :class="{ replay: sim.replay != null }" :style="{ left: pos(shown) }">
        <span>{{ clock(run.start_minute, shown) }}</span>
      </div>
    </div>
    <div class="tl-axis">
      <span v-for="h in Math.floor(run.duration_sec / 3600) + 1" :key="h" :style="{ left: pos((h - 1) * 3600) }">
        {{ clock(run.start_minute, (h - 1) * 3600) }}</span>
    </div>
  </div>
</template>
