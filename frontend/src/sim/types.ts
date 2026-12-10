export type Point = [number, number]

export type Field = {
  path: string; label: string; type: 'int' | 'float' | 'bool' | 'choice'; default: unknown
  unit?: string; min?: number; max?: number; step?: number; help?: string
  options?: { value: string | number | boolean; label: string; start_minute?: number; duration_min?: number; initial_stock?: Record<string, number> | null }[]
}
export type Group = { id: string; label: string; fields: Field[] }
export type Config = Record<string, any>

export type Station = {
  id: string; name: string; campus: string; zone?: string; x: number; y: number; capacity: number
  initial_stock?: number; stock?: number; active?: boolean
}
export type StationSummary = { active: number; bikes: number; docks: number; class_size: number; weekday_trips: number }
export type StationsView = { zones: string[]; stations: (Station & { zone: string; initial_stock: number; active: boolean })[]; summary: StationSummary }
export type Road = { id: string; polyline: Point[]; cross_campus: boolean; length_m: number }
export type Setup = {
  schema: { groups: Group[]; defaults: Config }
  map: { width: number; height: number; image_url: string; profile: string; network_version: string }
  roads: { version: string; edges: Road[] }
  stations: Station[]
  current: { run_id: string | null }
}

export type VehicleStatus = 'idle' | 'empty_travel' | 'loading' | 'loaded_travel' | 'unloading' | 'blocked' | 'route_waiting' | 'staged'
export type Vehicle = {
  id: string; status: VehicleStatus; cargo: number; capacity: number; station_id: string; position: Point
  service?: { done: number; total: number } | null
  route_id: string | null; stop_index: number; blocked_reason: string | null
  leg: { to_id: string; polyline: Point[] } | null
}
export type RouteStop = {
  station_id: string; action: 'pickup' | 'dropoff'; quantity: number; actual_quantity: number
  status: string; estimated_arrival_sec: number | null; not_before_sec: number | null
}
export type ActiveRoute = { id: string; vehicle_id: string | null; status: 'active' | 'queued'; stops: RouteStop[] }
export type SimEvent = {
  id: string; kind: 'activity' | 'exam_week' | 'road_closure'; start_sec: number; end_sec: number
  status: 'announced' | 'active' | 'ended'; closed_edge_ids: string[]
  demand_adjustments: { origin_id: string; destination_id: string }[]
}
export type Metrics = {
  requests: number; borrow_success: number; borrow_failed: number; borrow_success_rate: number | null
  shortage_station_min: number; full_station_min: number; picked: number; delivered: number
  fleet_km: number; fleet_utilization: number | null; routes_completed: number; queue_wait_min: number; algorithm_ms: number
}
export type RunState = {
  run_id: string; seq: number; status: 'running' | 'paused' | 'stopped' | 'completed' | 'aborted'
  sim_time_sec: number; duration_sec: number; start_minute: number; scenario_name: string; current_speed: number
  config: Config; stations: Station[]; vehicles: Vehicle[]; routes: ActiveRoute[]; queue: number
  events: SimEvent[]; station_metrics: Record<string, { borrow_failed: number; shortage_sec: number }>
  bikes: { parked: number; riding: number; waiting: number; transporting: number; total: number }
  metrics: Metrics; auto_checks: number
}

export type Insight = {
  station_id: string; name: string; now_sec: number; horizon_sec: number; capacity: number; stock: number
  expected_borrow: number; expected_return: number; expected_served: number
  first_shortage_sec: number | null; first_full_sec: number | null
  forecast_path: [number, number][]; unsatisfaction: number[]; optimal: number; interval: [number, number]
  tolerance: number; unsatisfaction_now: number; unsatisfaction_best: number; borrow_failed: number; shortage_min: number
}

export type PlanStop = {
  seq: number; station_id: string; action: 'pickup' | 'dropoff'; quantity: number; reason: string
  eta_sec: number; ready_sec?: number; wait_sec?: number; depart_sec: number; load_after: number; deadline_sec: number | null; late_sec: number
}
export type Decision = {
  now_sec: number; method: string; target_method: string
  objective: Record<string, number>; search: null | {
    iterations: number; initial_cost: number; best_cost: number; baseline_cost: number; used: string
    history: number[]; destroy_weights: Record<string, number>; repair_weights: Record<string, number>
  }
  unassigned: { station_id: string; action: string; quantity: number }[]
  vehicles: { id: string; station_id: string; available_sec: number }[]
  routes: { vehicle_id: string; start_station_id: string; start_sec: number; stops: PlanStop[] }[]
  stations: { station_id: string; supply: number; demand: number; overflow: number; first_shortage_sec: number | null; first_full_sec: number | null }[]
  submitted_route_ids: string[]; accepted: boolean; error: string | null
}

export type Series = {
  time_sec: number[]; borrow_success_rate: (number | null)[]; borrow_failed: number[]
  empty_stations: number[]; busy_vehicles: number[]; fleet_cargo: number[]; stocks: Record<string, number[]>
}

export type CI = { n: number; mean: number | null; low: number | null; high: number | null; stddev: number | null }
export type CompareJob = {
  id: string; status: 'preparing' | 'running' | 'completed' | 'failed' | 'cancelled'; done: number; total: number; failed: number
  eta_sec: number | null; workers: number | null; partial?: boolean
  variants: { label: string; config: Config }[]; seeds: number[]; error: string | null
  results: { variant: number | null; seed: number | null; status: string; metrics?: Record<string, number | null>; error?: string }[]
  summary: null | {
    table: { index: number; label: string; metrics: Record<string, CI> }[]
    comparisons: { metric: string; baseline: string; rows: {
      variant: number; label: string; n: number; diff: { mean: number | null; low: number | null; high: number | null }
      t_p: number | null; wilcoxon_p: number; t_p_holm: number; wilcoxon_p_holm: number; better: number; tie: number; worse: number
    }[] }[]
    metrics: Record<string, { label: string; unit: string; higher_better: boolean }>
  }
}

export type RiskRecord = { time_sec: number; horizon_sec: number; stations: Record<string, {
  shortage: number; overflow: number; first_shortage_sec: number | null; first_full_sec: number | null }> }
/** 逐步累计的逐站计数：[借车请求, 借车失败, 到站还车, 满站还不进]。 */
export type HeatData = { station_ids: string[]; time_sec: number[]; counts: number[][][]; risks: RiskRecord[] }
export type HeatChunk = HeatData & { since: number; next: number; risk_since: number; risk_next: number }
