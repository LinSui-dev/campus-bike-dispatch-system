import type { HeatData } from './types'

export type HeatMode = 'off' | 'demand' | 'unmet' | 'risk'
/** 每站两个通道的数值：a 暖色（借车 / 借不到 / 预计缺车），b 冷色（还不进 / 预计满站）。 */
export type HeatValues = { values: Record<string, [number, number]>; ref: number; twoTone: boolean }

export const HEAT_MODES: { value: HeatMode; label: string; help: string }[] = [
  { value: 'off', label: '关闭', help: '' },
  { value: 'demand', label: '骑行需求', help: '每站借车 + 还车的次数：看校园人流在一天中怎么移动' },
  { value: 'unmet', label: '未满足需求', help: '红：借不到车；蓝：满站还不进车。对比不调度和调度最直观' },
  { value: 'risk', label: '预测风险', help: '规划器对未来 30 分钟的预测。红：预计借不到车；蓝：预计停满溢出' },
]
export const HEAT_WINDOWS = [
  { value: 900, label: '最近 15 分钟' }, { value: 3600, label: '最近 1 小时' }, { value: 0, label: '当天累计' },
]

/** 不晚于 t 的最后一个下标（times 递增）；都晚于 t 时返回 -1。 */
export function indexAt(times: number[], t: number) {
  let lo = 0, hi = times.length - 1, ans = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] <= t) { ans = mid; lo = mid + 1 } else hi = mid - 1
  }
  return ans
}

function windowed(data: HeatData, i: number, window: number, pick: (c: number[]) => [number, number]) {
  const out: [number, number][] = data.station_ids.map(() => [0, 0])
  if (i < 0) return out
  const j = window ? indexAt(data.time_sec, data.time_sec[i] - window) : -1
  data.counts[i].forEach((c, k) => {
    const [a, b] = pick(c)
    const [a0, b0] = j >= 0 ? pick(data.counts[j][k]) : [0, 0]
    out[k] = [a - a0, b - b0]
  })
  return out
}

const PICK = {
  demand: (c: number[]): [number, number] => [c[0] + c[2], 0],
  unmet: (c: number[]): [number, number] => [c[1], c[3]],
}

/** 参考值：全天到目前为止的最大值，使不同时刻的颜色可以相互比较（不会每一帧都“最红”）。 */
const refCache = new WeakMap<HeatData, Map<string, number>>()
function reference(data: HeatData, mode: 'demand' | 'unmet', window: number) {
  let cache = refCache.get(data)
  if (!cache) refCache.set(data, cache = new Map())
  const key = mode + window + ':' + data.time_sec.length
  let ref = cache.get(key)
  if (ref == null) {
    ref = 0
    const stepEvery = Math.max(1, Math.floor(data.time_sec.length / 200))
    for (let i = 0; i < data.time_sec.length; i += stepEvery) {
      for (const [a, b] of windowed(data, i, window, PICK[mode])) ref = Math.max(ref, a, b)
    }
    const last = windowed(data, data.time_sec.length - 1, window, PICK[mode])
    for (const [a, b] of last) ref = Math.max(ref, a, b)
    cache.set(key, ref)
  }
  return ref
}

export function heatAt(data: HeatData | null, mode: HeatMode, t: number, window: number): HeatValues | null {
  if (!data || mode === 'off' || !data.time_sec.length) return null
  const values: Record<string, [number, number]> = {}
  if (mode === 'risk') {
    const r = data.risks[indexAt(data.risks.map(x => x.time_sec), t)]
    let ref = 1
    for (const rec of data.risks) for (const s of Object.values(rec.stations)) ref = Math.max(ref, s.shortage, s.overflow)
    if (r) for (const [id, s] of Object.entries(r.stations)) values[id] = [s.shortage, s.overflow]
    return { values, ref, twoTone: true }
  }
  const i = indexAt(data.time_sec, t)
  windowed(data, i, window, PICK[mode]).forEach((v, k) => { values[data.station_ids[k]] = v })
  return { values, ref: Math.max(1, reference(data, mode, window)), twoTone: mode === 'unmet' }
}

/** 时间轴背景：每 15 分钟的借车请求总数。 */
export function demandBuckets(data: HeatData | null, duration: number, bucket = 900) {
  const n = Math.ceil(duration / bucket)
  const out = new Array<number>(n).fill(0)
  if (!data?.time_sec.length) return out
  const total = (i: number) => (i < 0 ? 0 : data.counts[i].reduce((s, c) => s + c[0], 0))
  for (let b = 0; b < n; b++) {
    const end = indexAt(data.time_sec, (b + 1) * bucket - 1)
    const start = indexAt(data.time_sec, b * bucket - 1)
    if (end < 0 || data.time_sec[data.time_sec.length - 1] < b * bucket) break
    out[b] = total(end) - total(start)
  }
  return out
}
