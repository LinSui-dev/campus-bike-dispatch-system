<script setup lang="ts">
import { computed, ref } from 'vue'
import { getPath, resetConfig, setPath, sim, start } from '../sim/store'
import type { Field } from '../sim/types'

const props = defineProps<{ locked: boolean }>()
const open = ref<Record<string, boolean>>({ demand: true, fleet: true, dispatch: true, sim: false })
const groups = computed(() => sim.setup?.schema.groups ?? [])

/** 只在相关时显示的字段：算法为 ALNS 才显示迭代次数，生灭过程才显示容差，自动调度才显示间隔。 */
function visible(f: Field) {
  const method = getPath(sim.config, 'dispatch.method')
  if (f.path === 'dispatch.alns_iterations') return method === 'alns'
  if (f.path === 'dispatch.bd_tolerance') return getPath(sim.config, 'dispatch.target_method') === 'birth-death'
  if (f.path === 'dispatch.check_interval_min') return getPath(sim.config, 'dispatch.auto') === true
  if (f.path === 'demand.background_per_hour') return getPath(sim.config, 'scenario_id') === 'weekday'
  if (f.path === 'events.exam_week') return getPath(sim.config, 'scenario_id') === 'campus-class-day'
  return true
}
const value = (f: Field) => getPath(sim.config, f.path)
function update(f: Field, raw: string | boolean) {
  if (f.type === 'bool') return setPath(sim.config, f.path, raw)
  if (f.type === 'choice') {
    const option = f.options?.find(o => String(o.value) === raw)
    return setPath(sim.config, f.path, option ? option.value : raw)
  }
  const n = Number(raw)
  if (raw !== '' && Number.isFinite(n)) setPath(sim.config, f.path, f.type === 'int' ? Math.round(n) : n)
}
const scenarioInfo = computed(() => {
  const f = groups.value[0]?.fields.find(x => x.path === 'scenario_id')
  const o = f?.options?.find(x => x.value === getPath(sim.config, 'scenario_id'))
  if (!o || o.start_minute == null || o.duration_min == null) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  const t = (m: number) => pad(Math.floor(m / 60) % 24) + ':' + pad(m % 60)
  return `${t(o.start_minute)}–${t(o.start_minute + o.duration_min)}，共 ${o.duration_min} 分钟`
})
</script>

<template>
  <aside class="config">
    <header>
      <h2>运行配置</h2>
      <button class="ghost small" :disabled="props.locked" @click="resetConfig">恢复默认</button>
    </header>
    <p v-if="props.locked" class="hint">运行中配置已锁定，重置后可修改。</p>
    <section v-for="g in groups" :key="g.id" class="group">
      <button class="group-head" @click="open[g.id] = !open[g.id]">
        <span>{{ g.label }}</span><span class="chev">{{ open[g.id] ? '−' : '+' }}</span>
      </button>
      <div v-show="open[g.id]" class="fields">
        <template v-for="f in g.fields" :key="f.path">
          <label v-if="visible(f)" class="field" :class="{ check: f.type === 'bool' }" :title="f.help">
            <template v-if="f.type === 'bool'">
              <input type="checkbox" :checked="value(f) === true" :disabled="props.locked"
                @change="update(f, ($event.target as HTMLInputElement).checked)" />
              <span>{{ f.label }}</span>
            </template>
            <template v-else>
              <span class="label">{{ f.label }}<small v-if="f.unit">（{{ f.unit }}）</small></span>
              <select v-if="f.type === 'choice'" :value="String(value(f))" :disabled="props.locked"
                @change="update(f, ($event.target as HTMLSelectElement).value)">
                <option v-for="o in f.options" :key="String(o.value)" :value="String(o.value)">{{ o.label }}</option>
              </select>
              <div v-else-if="f.path === 'demand.scale'" class="range">
                <input type="range" :min="f.min" :max="f.max" :step="f.step" :value="value(f) as number" :disabled="props.locked"
                  @input="update(f, ($event.target as HTMLInputElement).value)" />
                <b>{{ (value(f) as number).toFixed(1) }}×</b>
              </div>
              <input v-else type="number" :min="f.min" :max="f.max" :step="f.step" :value="value(f) as number" :disabled="props.locked"
                @change="update(f, ($event.target as HTMLInputElement).value)" />
            </template>
            <small v-if="f.help && f.type !== 'bool'" class="help">{{ f.help }}</small>
          </label>
        </template>
        <p v-if="g.id === 'demand' && scenarioInfo" class="hint">{{ scenarioInfo }}</p>
      </div>
    </section>
    <button class="primary wide" :disabled="props.locked || sim.busy || !sim.setup" @click="start">开始仿真</button>
  </aside>
</template>
