import type { CompareJob, Config, Decision, HeatChunk, Insight, RunState, Series, Setup, StationsView } from './types'

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) { super(message) }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      method, cache: 'no-store',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'NETWORK', '无法连接后端，请确认后端服务已启动。')
  }
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, payload?.code ?? 'HTTP_ERROR', payload?.message ?? 'HTTP ' + response.status, payload?.details)
  return payload as T
}

const run = (id: string) => '/api/sim/runs/' + encodeURIComponent(id)

export const api = {
  setup: () => request<Setup>('GET', '/api/sim/setup'),
  start: (config: Config) => request<RunState>('POST', '/api/sim/runs', { config }),
  state: (id: string) => request<RunState>('GET', run(id)),
  control: (id: string, action: 'pause' | 'resume' | 'stop' | 'reset' | 'speed', value?: number) =>
    request<RunState | { status: 'reset' }>('POST', run(id) + '/control', { action, value }),
  step: (id: string, steps: number) => request<RunState>('POST', run(id) + '/step', { steps }),
  dispatchNow: (id: string) => request<RunState>('POST', run(id) + '/dispatch'),
  station: (id: string, station: string) => request<Insight>('GET', run(id) + '/stations/' + encodeURIComponent(station)),
  decisions: (id: string) => request<{ items: Decision[] }>('GET', run(id) + '/decisions'),
  series: (id: string) => request<Series>('GET', run(id) + '/series'),
  heat: (id: string, since: number, riskSince: number) =>
    request<HeatChunk>('GET', run(id) + `/heat?since=${since}&risk_since=${riskSince}`),
  frame: (id: string, t: number) => request<RunState>('GET', run(id) + '/frame?t=' + Math.floor(t)),
  compare: (body: { base: Config; variants: { label: string; patch: Config }[]; seeds: number[] }) =>
    request<CompareJob>('POST', '/api/sim/compare', body),
  compareJob: (id: string) => request<CompareJob>('GET', '/api/sim/compare/' + encodeURIComponent(id)),
  compareList: () => request<{ items: { id: string; status: string }[] }>('GET', '/api/sim/compare'),
  compareCancel: (id: string) => request<CompareJob>('POST', '/api/sim/compare/' + encodeURIComponent(id) + '/cancel'),
  stations: () => request<StationsView>('GET', '/api/sim/stations'),
  patchStation: (id: string, patch: Record<string, unknown>) =>
    request<StationsView>('PATCH', '/api/sim/stations/' + encodeURIComponent(id), patch),
  createStation: (body: Record<string, unknown>) => request<StationsView>('POST', '/api/sim/stations', body),
  deleteStation: (id: string) => request<StationsView>('DELETE', '/api/sim/stations/' + encodeURIComponent(id)),
}

/** 订阅运行状态；连接断开时回调 onClose（由调用方决定是否重连）。 */
export function stream(id: string, onState: (state: RunState) => void, onClose: () => void) {
  const url = new URL('/ws/sim/' + encodeURIComponent(id), location.href)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  const socket = new WebSocket(url)
  socket.addEventListener('message', event => {
    try { onState(JSON.parse(event.data) as RunState) } catch { /* 忽略损坏的帧，保留上一状态 */ }
  })
  socket.addEventListener('close', onClose)
  return () => { socket.removeEventListener('close', onClose); socket.close() }
}
