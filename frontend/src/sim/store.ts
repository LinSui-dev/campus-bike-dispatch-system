import { reactive } from 'vue'
import { api, ApiError, stream } from './api'
import type { Config, Decision, Insight, RunState, Series, Setup } from './types'

type Store = {
  setup: Setup | null
  config: Config
  run: RunState | null
  error: string
  busy: boolean
  selected: string | null
  insight: Insight | null
  decisions: Decision[]
  series: Series | null
}

export const sim = reactive<Store>({
  setup: null, config: {}, run: null, error: '', busy: false,
  selected: null, insight: null, decisions: [], series: null,
})

let closeStream: (() => void) | null = null
let lastDecisionCount = -1
let insightAt = 0
let seriesAt = 0

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v))
const message = (e: unknown) => e instanceof ApiError || e instanceof Error ? e.message : String(e)

export function getPath(cfg: Config, path: string): unknown {
  return path.split('.').reduce<any>((node, key) => node?.[key], cfg)
}
export function setPath(cfg: Config, path: string, value: unknown) {
  const keys = path.split('.')
  let node = cfg
  for (const key of keys.slice(0, -1)) node = node[key] ??= {}
  node[keys[keys.length - 1]] = value
}

async function guard(task: () => Promise<void>) {
  sim.busy = true
  sim.error = ''
  try { await task() } catch (e) { sim.error = message(e) } finally { sim.busy = false }
}

export async function load() {
  await guard(async () => {
    sim.setup = await api.setup()
    sim.config = clone(sim.setup.schema.defaults)
    const current = sim.setup.current.run_id
    if (current) {
      try { attach(await api.state(current)) } catch { /* 运行已结束或已重置 */ }
    }
  })
}

function attach(state: RunState) {
  sim.run = state
  sim.config = clone(state.config)
  sim.decisions = []
  sim.series = null
  sim.insight = null
  lastDecisionCount = -1
  closeStream?.()
  closeStream = stream(state.run_id, onState, () => { closeStream = null })
  void refresh(true)
}

function onState(state: RunState) {
  if (sim.run && state.run_id !== sim.run.run_id) return
  sim.run = state
  void refresh(false)
}

/** 状态推进后按需刷新：决策记录（有新规划时）、时间序列与站点洞察（节流）。 */
async function refresh(force: boolean) {
  const run = sim.run
  if (!run) return
  const now = performance.now()
  const settled = run.status !== 'running'
  try {
    if (force || run.auto_checks !== lastDecisionCount || settled) {
      lastDecisionCount = run.auto_checks
      sim.decisions = (await api.decisions(run.run_id)).items
    }
    if (force || settled || now - seriesAt > 1500) {
      seriesAt = now
      sim.series = await api.series(run.run_id)
    }
    if (sim.selected && (force || settled || now - insightAt > 1000)) {
      insightAt = now
      sim.insight = await api.station(run.run_id, sim.selected)
    }
  } catch { /* 运行被重置时忽略 */ }
}

export async function start() {
  await guard(async () => attach(await api.start(sim.config)))
}

export async function control(action: 'pause' | 'resume' | 'stop' | 'reset' | 'speed', value?: number) {
  const run = sim.run
  if (!run) return
  await guard(async () => {
    const result = await api.control(run.run_id, action, value)
    if ('run_id' in result) { sim.run = result; void refresh(true) }
    else {
      closeStream?.(); closeStream = null
      sim.run = null; sim.decisions = []; sim.series = null; sim.insight = null
    }
  })
}

export async function step(steps: number) {
  const run = sim.run
  if (!run) return
  await guard(async () => { sim.run = await api.step(run.run_id, steps); await refresh(true) })
}

export async function dispatchNow() {
  const run = sim.run
  if (!run) return
  await guard(async () => { sim.run = await api.dispatchNow(run.run_id); await refresh(true) })
}

export async function select(stationId: string | null) {
  sim.selected = stationId
  sim.insight = null
  if (stationId && sim.run) {
    try { sim.insight = await api.station(sim.run.run_id, stationId) } catch (e) { sim.error = message(e) }
  }
}

export const resetConfig = () => { if (sim.setup) sim.config = clone(sim.setup.schema.defaults) }
export const stationName = (id: string) =>
  sim.setup?.stations.find(s => s.id === id)?.name ?? id

/** 站点改动后刷新地图用的站点列表（保留当前配置）。 */
export async function reloadStations() {
  const fresh = await api.setup()
  if (sim.setup) sim.setup.stations = fresh.stations
}
