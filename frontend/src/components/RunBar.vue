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
      <time>{{ clock(run.start_minute, run.sim_time_sec) }}</time>
      <small>{{ run.scenario_name }} · {{ statusText[run.status] }}</small>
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
    <div><span>借车成功率</span><b>{{ pct(m.borrow_success_rate) }}</b><small>{{ m.borrow_success }} / {{ m.requests }}</small></div>
    <div><span>借车失败</span><b class="bad">{{ m.borrow_failed }}</b><small>次</small></div>
    <div><span>缺车时长</span><b>{{ num(m.shortage_station_min, 0) }}</b><small>站·分钟</small></div>
    <div><span>满站时长</span><b>{{ num(m.full_station_min, 0) }}</b><small>站·分钟</small></div>
    <div><span>调度搬运</span><b>{{ m.picked }}</b><small>辆 · {{ num(m.fleet_km, 1) }} km</small></div>
    <div><span>车队利用率</span><b>{{ pct(m.fleet_utilization, 0) }}</b><small>排队 {{ run.queue }} 条</small></div>
    <div><span>骑行中</span><b>{{ run.bikes.riding }}</b><small>共 {{ run.bikes.total }} 辆单车</small></div>
  </div>
  <div v-if="active.length" class="event-strip">
    <span v-for="e in active" :key="e.id" class="event" :class="e.status">
      {{ e.status === 'active' ? '进行中' : '已公告' }} · {{ eventName[e.id] ?? e.id }}
      <small>{{ clock(run.start_minute, e.start_sec) }}–{{ clock(run.start_minute, e.end_sec) }}</small>
    </span>
  </div>
</template>
