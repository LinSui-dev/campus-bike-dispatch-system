import type { OD, Point, State } from './types'

// Local view models. E owns the wire adapter and the versioned public contracts.
export type MergeInput = { source_ids: string[]; start_minute: number; duration_min: number }
export type MergeOverlap = {
  origin_id: string; destination_id: string; start_min: number; end_min: number
  source_ids: string[]; effective_rate_per_min: number
}
export type MergePreview = MergeInput & {
  source_fingerprint: string; od_demands: OD[]; overlaps: MergeOverlap[]; expected_requests: number
}
export type MergeCreate = MergeInput & { id: string; name: string; source_fingerprint: string }
export type FlowOptions = { auto_dispatch: boolean }
export type FleetVehicle = {
  id: string; position: Point; capacity: number; cargo: number
  status: 'idle' | 'empty_travel' | 'loading' | 'loaded_travel' | 'unloading' | 'blocked' | 'route_waiting'
}
export type FlowEvent = {
  id: string; name: string; kind: 'activity' | 'exam_week' | 'road_closure'
  start_sec: number; end_sec: number; status: 'announced' | 'active' | 'ended'
  closed_edge_ids: string[]
}
export type RunFlow = {
  autoDispatch: boolean; checkIntervalSec: number
  vehicles: FleetVehicle[]; queued: number; events: FlowEvent[]
}
export type FlowState = State & { campusFlow?: RunFlow }

export const fleetStatus: Record<FleetVehicle['status'], string> = {
  idle: '空闲', empty_travel: '空车行驶', loading: '装车中', loaded_travel: '载货行驶',
  unloading: '卸车中', blocked: '受阻', route_waiting: '等待继续运输',
}
export const eventKind: Record<FlowEvent['kind'], string> = {
  activity: '大型活动', exam_week: '考试周', road_closure: '道路施工',
}
export const eventStatus: Record<FlowEvent['status'], string> = {
  announced: '已预告', active: '生效中', ended: '已结束',
}

export function clockMinute(start: number, offset = 0) {
  const total = Math.round((start + offset) * 60)
  const minute = Math.floor(total / 60)
  const dd = (value: number) => String(value).padStart(2, '0')
  return (minute >= 1440 ? '次日 ' : '') + dd(Math.floor(minute / 60) % 24) + ':' + dd(minute % 60)
    + (total % 60 ? ':' + dd(total % 60) : '')
}
