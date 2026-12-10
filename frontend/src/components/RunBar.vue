<script setup lang="ts">
import { computed } from 'vue'
import { clock, eventName, num, pct } from '../sim/format'
import { control, dispatchNow, sim, step } from '../sim/store'

const run = computed(() => sim.run!)
const progress = computed(() => run.value.sim_time_sec / run.value.duration_sec)
const statusText: Record<string, string> = { running: '运行中', paused: '已暂停', stopped: '已停止', completed: '已完成', aborted: '异常中断' }
const live = computed(() => ['running', 'paused'].includes(run.value.status))
const speeds = [1, 10, 30, 60, 120, 300, 600]
const active = computed(() => run.value.events.filter(e => e.status !== 'ended'))
const m = computed(() => run.value.metrics)
</script>

<template>
  <div class="runbar">
    <div class="clock">
      <time :title="run.scenario_name">{{ clock(run.start_minute, run.sim_time_sec) }}</time>
      <span class="status" :class="run.status">{{ statusText[run.status] }}</span>
    </div>
    <div class="progress"><i :style="{ width: progress * 100 + '%' }" /></div>
    <div class="controls">
      <button v-if="run.status === 'running'" :disabled="sim.busy" @click="control('pause')">暂停</button>
      <button v-else-if="run.status === 'paused'" class="primary" :disabled="sim.busy" @click="control('resume')">继续</button>
      <button v-if="run.status === 'paused'" :disabled="sim.busy" title="推进 1 个步长" @click="step(1)">+1 步</button>
      <button v-if="run.status === 'paused'" :disabled="sim.busy" title="推进 15 个步长" @click="step(15)">+15 步</button>
      <button v-if="live" :disabled="sim.busy" title="不等下一次检查，立即预测并派车" @click="dispatchNow">立即规划</button>
      <select v-if="live" :value="run.current_speed" :disabled="sim.busy" title="播放倍速"
        @change="control('speed', Number(($event.target as HTMLSelectElement).value))">
        <option v-for="s in speeds" :key="s" :value="s">{{ s }}×</option>
      </select>
      <button v-if="live" class="ghost" :disabled="sim.busy" @click="control('stop')">结束</button>
      <button class="ghost danger" :disabled="sim.busy" @click="control('reset')">重置</button>
    </div>
  </div>
  <div class="kpis">
    <div :title="`成功 ${m.borrow_success} / 请求 ${m.requests}`"><span>借车成功率</span><b>{{ pct(m.borrow_success_rate) }}</b></div>
    <div><span>借车失败</span><b class="bad">{{ m.borrow_failed }}<i class="unit">次</i></b></div>
    <div title="站·分钟"><span>缺车时长</span><b>{{ num(m.shortage_station_min, 0) }}<i class="unit">站·分</i></b></div>
    <div title="站·分钟"><span>满站时长</span><b>{{ num(m.full_station_min, 0) }}<i class="unit">站·分</i></b></div>
    <div :title="`行驶 ${num(m.fleet_km, 1)} km`"><span>调度搬运</span><b>{{ m.picked }}<i class="unit">辆</i></b></div>
    <div :title="`排队 ${run.queue} 条`"><span>车队利用率</span><b>{{ pct(m.fleet_utilization, 0) }}</b></div>
    <div :title="`共 ${run.bikes.total} 辆单车`"><span>骑行中</span><b>{{ run.bikes.riding }}<i class="unit">辆</i></b></div>
  </div>
  <div v-if="active.length" class="event-strip">
    <span v-for="e in active" :key="e.id" class="event" :class="e.status" :title="e.status === 'active' ? '进行中' : '已公告，尚未开始'">
      {{ eventName[e.id] ?? e.id }} · {{ clock(run.start_minute, e.start_sec) }}–{{ clock(run.start_minute, e.end_sec) }}
    </span>
  </div>
</template>
