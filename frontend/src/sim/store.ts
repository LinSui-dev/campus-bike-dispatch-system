import { reactive } from 'vue'
import { api, ApiError, stream } from './api'
import type { HeatMode } from './heat'
import type { Config, Decision, HeatData, Insight, RunState, Series, Setup } from './types'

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
  /** 热力图：逐步累计计数与预测风险（增量拉取） */
  heat: HeatData | null
  heatMode: HeatMode
  heatWindow: number
  /** 时间轴回放：null 为实时；否则为回看的仿真时刻，frame 为该时刻的地图状态 */
  replay: number | null
  frame: RunState | null
  playing: boolean
  playSpeed: number
}

export const sim = reactive<Store>({
  setup: null, config: {}, run: null, error: '', busy: false,
  selected: null, insight: null, decisions: [], series: null,
  heat: null, heatMode: 'off', heatWindow: 900, replay: null, frame: null, playing: false, playSpeed: 600,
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

function clearRunViews() {
  sim.decisions = []; sim.series = null; sim.insight = null
  sim.heat = null; heatNext = 0; riskNext = 0
  live()
}

function attach(state: RunState) {
  sim.run = state
  sim.config = clone(state.config)
  clearRunViews()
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
      await pullHeat(run.run_id)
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
      sim.run = null
      clearRunViews()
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

let heatNext = 0
let riskNext = 0
/** 增量拉取热力数据并追加。 */
async function pullHeat(runId: string) {
  const chunk = await api.heat(runId, heatNext, riskNext)
  if (sim.run?.run_id !== runId || chunk.since !== heatNext) return
  const heat = sim.heat ?? { station_ids: chunk.station_ids, time_sec: [], counts: [], risks: [] }
  // 新数组替换，便于依赖它的计算属性更新
  sim.heat = {
    station_ids: chunk.station_ids,
    time_sec: heat.time_sec.concat(chunk.time_sec),
    counts: heat.counts.concat(chunk.counts),
    risks: heat.risks.concat(chunk.risks),
  }
  heatNext = chunk.next
  riskNext = chunk.risk_next
}

// ---- 时间轴回放 ----
let frameBusy = false
let frameWanted: number | null = null
let playTimer = 0

/** 跳到某个仿真时刻回看（地图显示那一刻的库存、调度车与路线）。 */
export function seek(t: number) {
  const run = sim.run
  if (!run) return
  const end = run.sim_time_sec
  t = Math.max(0, Math.min(end, t))
  if (t >= end && !sim.playing) { live(); return }
  sim.replay = t
  frameWanted = t
  void loadFrame(run.run_id)
}

async function loadFrame(runId: string) {
  if (frameBusy) return
  frameBusy = true
  try {
    while (frameWanted != null) {
      const t = frameWanted
      frameWanted = null
      const frame = await api.frame(runId, t)
      if (sim.run?.run_id !== runId || sim.replay == null) return
      sim.frame = frame
    }
  } catch { /* 运行被重置 */ } finally { frameBusy = false }
}

/** 回到实时画面。 */
export function live() {
  stopPlay()
  sim.replay = null
  sim.frame = null
}

export function play() {
  const run = sim.run
  if (!run) return
  if (sim.replay == null || sim.replay >= run.sim_time_sec) seek(0)
  sim.playing = true
  clearInterval(playTimer)
  let last = performance.now()
  playTimer = window.setInterval(() => {
    const now = performance.now()
    const dt = (now - last) / 1000
    last = now
    if (!sim.run || sim.replay == null) { stopPlay(); return }
    const next = sim.replay + dt * sim.playSpeed
    if (next >= sim.run.sim_time_sec) { stopPlay(); seek(sim.run.sim_time_sec); return }
    seek(next)
  }, 120)
}

export function stopPlay() {
  clearInterval(playTimer)
  sim.playing = false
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
