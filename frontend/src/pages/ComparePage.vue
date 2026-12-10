<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import EChart from '../components/EChart.vue'
import { api, ApiError } from '../sim/api'
import { num } from '../sim/format'
import { getPath, sim } from '../sim/store'
import type { CompareJob, Config } from '../sim/types'

type Dim = { id: string; label: string; path: string; values: { value: unknown; label: string }[] }
const methodField = computed(() => sim.setup?.schema.groups.flatMap(g => g.fields).find(f => f.path === 'dispatch.method'))
const dims = computed<Dim[]>(() => [
  { id: 'method', label: '调度算法', path: 'dispatch.method',
    values: (methodField.value?.options ?? []).map(o => ({ value: o.value, label: o.label })) },
  { id: 'fleet', label: '调度车数量', path: 'fleet.count', values: [1, 2, 3, 4].map(n => ({ value: n, label: n + ' 辆车' })) },
  { id: 'target', label: '目标库存方法', path: 'dispatch.target_method',
    values: [{ value: 'fluid-v2', label: '流体预测 + 泊松余量' }, { value: 'birth-death', label: '生灭过程最优库存' }] },
  { id: 'announce', label: '事件是否提前公告', path: 'events.announced',
    values: [{ value: false, label: '突发（发生时才知道）' }, { value: true, label: '提前 30 分钟公告' }] },
  { id: 'scale', label: '需求强度', path: 'demand.scale', values: [1, 1.5, 2, 3].map(n => ({ value: n, label: n + '× 需求' })) },
])
const dimId = ref('method')
const dim = computed(() => dims.value.find(d => d.id === dimId.value)!)
const chosen = ref<Set<string>>(new Set(['none', 'pair_greedy', 'nearest_neighbor', 'alns']))
watch(dimId, () => { chosen.value = new Set(dim.value.values.map(v => String(v.value))) })
const toggle = (v: unknown) => {
  const key = String(v)
  const next = new Set(chosen.value)
  next.has(key) ? next.delete(key) : next.add(key)
  chosen.value = next
}
const seeds = ref(10)
const job = ref<CompareJob | null>(null)
const error = ref('')
let timer = 0

const baseSummary = computed(() => {
  const c = sim.config
  const m = methodField.value?.options?.find(o => o.value === getPath(c, 'dispatch.method'))?.label
  return `需求 ${getPath(c, 'demand.scale')}× · ${getPath(c, 'fleet.count')} 辆车（每车 ${getPath(c, 'fleet.capacity')}）· ${m} · 检查间隔 ${getPath(c, 'dispatch.check_interval_min')} 分钟`
})

function patchFor(path: string, value: unknown): Config {
  const keys = path.split('.')
  const out: Config = {}
  let node = out
  keys.slice(0, -1).forEach(k => { node = node[k] = {} })
  node[keys[keys.length - 1]] = value
  return out
}

const active = computed(() => !!job.value && ['preparing', 'running'].includes(job.value.status))
async function run() {
  error.value = ''
  const values = dim.value.values.filter(v => chosen.value.has(String(v.value)))
  if (values.length < 2) { error.value = '至少选择两个方案。'; return }
  starting.value = true
  try {
    job.value = await api.compare({
      base: JSON.parse(JSON.stringify(sim.config)),
      variants: values.map(v => ({ label: v.label, patch: patchFor(dim.value.path, v.value) })),
      seeds: Array.from({ length: seeds.value }, (_, i) => i + 1),
    })
    poll()
  } catch (e) {
    // 已有任务在跑：直接接上它，而不是再开一个
    const other = e instanceof ApiError ? (e.details as { job_id?: string } | undefined)?.job_id : undefined
    if (other) { job.value = await api.compareJob(other); poll(); error.value = '已有对比任务在运行，已切换到该任务。' }
    else error.value = (e as Error).message
  } finally { starting.value = false }
}
async function cancel() {
  if (!job.value) return
  try { job.value = await api.compareCancel(job.value.id); poll() } catch (e) { error.value = (e as Error).message }
}
/** 打开页面时接上仍在运行的任务（例如切走后再回来、刷新页面）。 */
async function resume() {
  if (active.value) return
  try {
    const running = (await api.compareList()).items.find(j => j.status === 'preparing' || j.status === 'running')
    if (running) { job.value = await api.compareJob(running.id); poll() }
  } catch { /* 后端未连接时忽略 */ }
}
onMounted(resume)
onActivated(resume)
const starting = ref(false)
const statusText = computed(() => {
  const j = job.value
  if (!j) return ''
  const eta = j.eta_sec != null && j.status === 'running' && j.done ? `，预计还需 ${Math.max(1, Math.round(j.eta_sec / 60))} 分钟` : ''
  return ({ preparing: '正在生成各次运行的配置…', running: `运行中 ${j.done} / ${j.total}${eta}（${j.workers ?? '?'} 个进程并行）`,
    completed: `已完成 ${j.done} / ${j.total}`, failed: '失败', cancelled: `已取消（完成了 ${j.done} / ${j.total}）` } as Record<string, string>)[j.status]
})
function poll() {
  clearTimeout(timer)
  if (!job.value || !['preparing', 'running'].includes(job.value.status)) return
  timer = window.setTimeout(async () => {
    try { job.value = await api.compareJob(job.value!.id) } catch (e) { error.value = (e as Error).message }
    poll()
  }, 1000)
}
onBeforeUnmount(() => clearTimeout(timer))

const summary = computed(() => job.value?.summary ?? null)
const metric = ref('borrow_success_rate')
const metricInfo = computed(() => summary.value?.metrics[metric.value])
const scale = computed(() => (metricInfo.value?.unit === '%' ? 100 : 1))
const fmt = (v: number | null | undefined) => num(v == null ? null : v * scale.value, metricInfo.value?.unit === '%' ? 2 : 1)

const chartOption = computed(() => {
  const s = summary.value
  if (!s) return null
  const rows = s.table
  const k = scale.value
  return {
    grid: { left: 60, right: 20, top: 20, bottom: 40 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: rows.map(r => r.label), axisLabel: { interval: 0 } },
    yAxis: { type: 'value', scale: true, name: metricInfo.value?.unit },
    series: [
      { type: 'bar', name: '均值', data: rows.map(r => (r.metrics[metric.value].mean ?? 0) * k), itemStyle: { color: '#2563eb', borderRadius: [6, 6, 0, 0] }, barMaxWidth: 46 },
      { type: 'custom', name: '95% 置信区间', data: rows.map((r, i) => [i, (r.metrics[metric.value].low ?? 0) * k, (r.metrics[metric.value].high ?? 0) * k]),
        renderItem: (_: unknown, api: any) => {
          const lo = api.coord([api.value(0), api.value(1)])
          const hi = api.coord([api.value(0), api.value(2)])
          const w = 10
          const style = { stroke: '#0f172a', lineWidth: 1.5 }
          return { type: 'group', children: [
            { type: 'line', shape: { x1: lo[0], y1: lo[1], x2: hi[0], y2: hi[1] }, style },
            { type: 'line', shape: { x1: lo[0] - w, y1: lo[1], x2: lo[0] + w, y2: lo[1] }, style },
            { type: 'line', shape: { x1: hi[0] - w, y1: hi[1], x2: hi[0] + w, y2: hi[1] }, style },
          ] }
        }, z: 10 },
    ],
  }
})
const comparison = computed(() => summary.value?.comparisons.find(c => c.metric === metric.value) ?? null)
const sig = (p: number | null | undefined) => (p == null ? '—' : p < 0.001 ? '< 0.001' : num(p, 3))
</script>

<template>
  <div class="compare-page">
    <section class="panel setup-panel">
      <h2>算法对比实验</h2>
      <p class="explain"><b>这个页面用来得出论文里的结论</b>，例如“ALNS 比最近邻显著更好吗”“加一辆调度车能提升多少”。
        仿真页跑一次只是一个随机样本，偶然性很大；这里在后台把每个方案用多组随机种子各跑一整天（不显示动画），
        再给出均值、95% 置信区间和显著性检验。<br />
        做法：以“仿真”页当前的配置为基础（{{ baseSummary }}），只改变下面选的一个因素。同一种子下各方案面对<b>完全相同的用户需求</b>，
        所以可以逐种子配对比较。一次全天仿真约需半分钟到一分钟，任务会占满多个 CPU 核，同一时间只能运行一个。</p>
      <div class="row">
        <label class="field"><span class="label">比较什么</span>
          <select v-model="dimId"><option v-for="d in dims" :key="d.id" :value="d.id">{{ d.label }}</option></select>
        </label>
        <label class="field"><span class="label">随机种子数</span>
          <input v-model.number="seeds" type="number" min="2" max="100" />
        </label>
      </div>
      <div class="chips">
        <label v-for="v in dim.values" :key="String(v.value)" class="chip" :class="{ on: chosen.has(String(v.value)) }">
          <input type="checkbox" :checked="chosen.has(String(v.value))" @change="toggle(v.value)" />{{ v.label }}
        </label>
      </div>
      <p class="hint">第一个勾选的方案作为基准，其余方案都与它配对比较。共 {{ chosen.size * seeds }} 次全天仿真，多进程并行。</p>
      <div class="row">
        <button class="primary" :disabled="active || starting" @click="run">{{ starting ? '提交中…' : '开始对比' }}</button>
        <button v-if="active" class="ghost danger" @click="cancel">取消任务</button>
      </div>
      <p v-if="error" class="error">{{ error }}</p>
      <div v-if="job" class="job-progress">
        <div class="progress"><i :style="{ width: (job.done / job.total) * 100 + '%' }" /></div>
        <span>{{ statusText }}<template v-if="job.failed">（失败 {{ job.failed }}）</template></span>
        <p v-if="job.error" class="error">{{ job.error }}</p>
      </div>
    </section>

    <section v-if="summary" class="panel">
      <div class="row between">
        <h3>结果<small v-if="job?.partial">（运行中，以下为已完成 {{ job.done }} 次的部分结果）</small></h3>
        <select v-model="metric">
          <option v-for="(info, key) in summary.metrics" :key="key" :value="key">{{ info.label }}（{{ info.higher_better ? '越高越好' : '越低越好' }}）</option>
        </select>
      </div>
      <EChart v-if="chartOption" :option="chartOption" :height="260" />
      <table>
        <thead><tr><th>方案</th><th v-for="(info, key) in summary.metrics" :key="key">{{ info.label }}<small>（{{ info.unit }}）</small></th></tr></thead>
        <tbody>
          <tr v-for="row in summary.table" :key="row.index">
            <td><b>{{ row.label }}</b></td>
            <td v-for="(info, key) in summary.metrics" :key="key">
              {{ num(row.metrics[key].mean == null ? null : row.metrics[key].mean! * (info.unit === '%' ? 100 : 1), info.unit === '%' ? 2 : 1) }}
              <small v-if="row.metrics[key].low != null" class="ci">
                [{{ num(row.metrics[key].low! * (info.unit === '%' ? 100 : 1), info.unit === '%' ? 2 : 1) }},
                {{ num(row.metrics[key].high! * (info.unit === '%' ? 100 : 1), info.unit === '%' ? 2 : 1) }}]</small>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="hint">方括号为 95% 置信区间（t 分布）。</p>

      <template v-if="comparison && comparison.rows.length">
        <h3>配对比较：{{ metricInfo?.label }}，相对基准「{{ comparison.baseline }}」</h3>
        <table>
          <thead><tr><th>方案</th><th>差值均值 [95% CI]</th><th>更好 / 持平 / 更差</th><th>配对 t 检验 p（Holm）</th><th>Wilcoxon p（Holm）</th><th>结论</th></tr></thead>
          <tbody>
            <tr v-for="r in comparison.rows" :key="r.variant">
              <td><b>{{ r.label }}</b></td>
              <td>{{ fmt(r.diff.mean) }} <small class="ci">[{{ fmt(r.diff.low) }}, {{ fmt(r.diff.high) }}]</small></td>
              <td>{{ r.better }} / {{ r.tie }} / {{ r.worse }}</td>
              <td>{{ sig(r.t_p_holm) }}</td><td>{{ sig(r.wilcoxon_p_holm) }}</td>
              <td>
                <b v-if="r.t_p_holm < 0.05 && (r.better > r.worse)" class="good">显著更好</b>
                <b v-else-if="r.t_p_holm < 0.05" class="bad">显著更差</b>
                <span v-else class="muted">无显著差异</span>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="hint">“更好 / 持平 / 更差”是逐种子比较的次数；p 值经 Holm 方法校正多重比较，小于 0.05 视为显著。</p>
      </template>
    </section>
  </div>
</template>
