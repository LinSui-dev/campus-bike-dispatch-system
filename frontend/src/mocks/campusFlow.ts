import { inRange, routePoint, taskProgress } from '../domain'
import { ApiError } from '../transport'
import type { FleetVehicle, FlowEvent, FlowOptions, FlowState, MergeInput, MergeOverlap, MergePreview } from '../campusFlow'
import type { OD, Scenario } from '../types'

export const classDayId = 'campus-class-day'
export const checkIntervalSec = 15 * 60

export function classDayFixture(sources: Scenario[]): Scenario {
  const [morning, lunch] = sources
  return {
    id: classDayId, name: '全天上课日', start_minute: 420, duration_min: 930, is_preset: true,
    description: '界面自测用合成夹具。课堂、午餐和返寝时段用于验证场景选择。',
    od_demands: [...morning.od_demands, ...lunch.od_demands].map((od, index) => ({
      ...od, rate_per_min: 1,
      periods: (index < morning.od_demands.length
        ? [[0, 30, 0], [30, 60, 0.4], [60, 430, 0], [430, 450, 0.2], [450, 930, 0]]
        : [[0, 300, 0], [300, 310, 0.4], [310, 890, 0], [890, 930, 0.2]])
        .map(([start_min, end_min, multiplier]) => ({ start_min, end_min, multiplier })),
    })),
  }
}

export async function compose(input: MergeInput, scenarios: Scenario[]): Promise<MergePreview> {
  const { start_minute: start, duration_min: duration, source_ids: ids } = input
  if (!ids.length || new Set(ids).size !== ids.length || !inRange(start, 0, 1439, true) || !inRange(duration, 1, 1440, true))
    throw new ApiError(422, 'INVALID_MERGE', '请选择不同的来源，并检查目标时间。')
  const source_ids = [...ids].sort()
  const sources = source_ids.map(id => {
    const item = scenarios.find(scenario => scenario.id === id)
    if (!item) throw new ApiError(409, 'SOURCE_CHANGED', '来源已变化，请刷新场景列表后重新预览。')
    return item
  })
  const windows = sources.map(scenario => {
    const offset = [0, 1440, -1440].map(day => scenario.start_minute + day - start)
      .find(value => value >= 0 && value + scenario.duration_min <= duration)
    if (offset === undefined)
      throw new ApiError(422, 'OUT_OF_RANGE', '来源「' + scenario.name + '」的完整时间段超出目标范围。')
    return { scenario, offset }
  })
  const pairs = new Map<string, { id: string; od: OD; from: number; to: number }[]>()
  for (const { scenario, offset } of windows) {
    for (const od of scenario.od_demands) {
      const key = JSON.stringify([od.origin_id, od.destination_id])
      const rows = pairs.get(key) ?? []
      rows.push({ id: scenario.id, od, from: offset, to: offset + scenario.duration_min })
      pairs.set(key, rows)
    }
  }
  const overlaps: MergeOverlap[] = []
  let expected_requests = 0
  const od_demands = [...pairs.keys()].sort().map(key => {
    const rows = pairs.get(key)!
    const { origin_id, destination_id } = rows[0].od
    const cuts = [...new Set([0, duration, ...rows.flatMap(({ from, to, od }) =>
      [from, to, ...od.periods.flatMap(period => [from + period.start_min, from + period.end_min])])])].sort((a, b) => a - b)
    const periods: OD['periods'] = []
    for (let i = 1; i < cuts.length; i++) {
      const [a, b] = [cuts[i - 1], cuts[i]]
      const rates = rows.filter(({ from, to }) => from <= a && a < to).map(({ from, od, id }) => ({
        id, rate: od.rate_per_min * (od.periods.find(period => from + period.start_min <= a && a < from + period.end_min)?.multiplier ?? 1),
      }))
      const sum = rates.reduce((total, entry) => total + entry.rate, 0)
      const active = rates.filter(entry => entry.rate > 0).map(entry => entry.id)
      expected_requests += sum * (b - a)
      if (active.length > 1)
        overlaps.push({ origin_id, destination_id, start_min: a, end_min: b, source_ids: active, effective_rate_per_min: sum })
      const last = periods.at(-1)
      if (last?.multiplier === sum) last.end_min = b
      else periods.push({ start_min: a, end_min: b, multiplier: sum })
    }
    return { origin_id, destination_id, rate_per_min: 1, periods }
  })
  const bytes = new TextEncoder().encode(JSON.stringify({ start, duration, sources }))
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  const source_fingerprint = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
  return { source_ids, start_minute: start, duration_min: duration, source_fingerprint, od_demands, overlaps, expected_requests }
}

type EventFixture = Omit<FlowEvent, 'status'> & { announced: number | null }
const events: EventFixture[] = [
  { id: 'mock-event-activity', name: '社团活动', kind: 'activity', announced: 0, start_sec: 120, end_sec: 240, closed_edge_ids: [] },
  { id: 'mock-event-exam', name: '晚间自习需求', kind: 'exam_week', announced: 0, start_sec: 0, end_sec: 1800, closed_edge_ids: [] },
  { id: 'mock-event-road', name: '跨校区施工', kind: 'road_closure', announced: null, start_sec: 300, end_sec: 720, closed_edge_ids: ['e2'] },
]

// This projection exercises the UI. The existing fixture still owns tasks and stock.
export function flowSnapshot(state: FlowState, options: FlowOptions) {
  const now = state.sim_time_sec
  const visibleEvents = state.context.scenario_id === classDayId
    ? events.filter(event => now >= (event.announced ?? event.start_sec))
      .map(({ announced: _announced, ...event }): FlowEvent => ({
        ...event, status: now < event.start_sec ? 'announced' : now < event.end_sec ? 'active' : 'ended',
      }))
    : []
  const tasks = state.tasks.filter(task => task.status === 'transporting' && task.route.length > 0)
  const vehicles = state.stations.slice(0, 2).map((station, index): FleetVehicle => {
    const task = tasks[index]
    return {
      id: '调度车 ' + (index + 1), capacity: 20, cargo: task?.quantity ?? 0,
      position: task ? routePoint(task.route, taskProgress(task, now)) : [station.x, station.y],
      status: task ? 'loaded_travel' : 'idle',
    }
  })
  return { autoDispatch: options.auto_dispatch, checkIntervalSec, vehicles, queued: Math.max(0, tasks.length - vehicles.length), events: visibleEvents }
}
