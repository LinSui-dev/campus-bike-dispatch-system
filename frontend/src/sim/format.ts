import type { VehicleStatus } from './types'

const pad = (n: number) => String(n).padStart(2, '0')

/** 场景起点（分钟）+ 仿真秒 → “HH:MM”。 */
export function clock(startMinute: number, sec: number, seconds = false) {
  const total = Math.floor(startMinute * 60 + sec)
  const text = pad(Math.floor(total / 3600) % 24) + ':' + pad(Math.floor(total / 60) % 60)
  return seconds ? text + ':' + pad(total % 60) : text
}

export const num = (v: number | null | undefined, digits = 1) =>
  v == null || Number.isNaN(v) ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: digits })
export const pct = (v: number | null | undefined, digits = 1) => v == null ? '—' : num(v * 100, digits) + '%'

export const vehicleStatus: Record<VehicleStatus, string> = {
  idle: '空闲', empty_travel: '空车前往', loading: '装车中', loaded_travel: '载车行驶',
  unloading: '卸车中', blocked: '受阻', route_waiting: '收车', staged: '候车装车',
}
export const reasonText: Record<string, string> = {
  deficit: '补车：预计缺车', surplus: '取车：车多/将满站', unload: '卸空车上余车',
}
export const eventKind: Record<string, string> = { activity: '大型活动', exam_week: '考试周', road_closure: '道路施工' }
export const eventName: Record<string, string> = {
  'event-activity-in': '体育馆活动 · 入场', 'event-activity-out': '体育馆活动 · 散场',
  'event-exam-week': '考试周 · 晚间自习', 'event-roadwork': '教学区道路施工',
}

/** 站点库存占比 → 颜色（缺车红、偏少橙、正常绿、偏满蓝、满站紫）。热力图后续按参考项目重做。 */
export function stockColor(stock: number, capacity: number) {
  if (stock <= 0) return '#c0392b'
  const r = stock / capacity
  if (r >= 1) return '#6c3fb5'
  if (r < 0.2) return '#e67e22'
  if (r > 0.85) return '#2471a3'
  return '#1e8449'
}

const VEHICLE_COLORS = ['#7d3cc8', '#d35400', '#117a65', '#b03a2e', '#2e4053', '#9a7d0a']
/** 每辆调度车的固定颜色（按车辆在车队中的序号）。 */
export const colorOf = (id: string, ids: string[]) =>
  VEHICLE_COLORS[Math.max(0, ids.indexOf(id)) % VEHICLE_COLORS.length]

export const ZONE_COLORS: Record<string, string> = {
  宿舍: '#2e86c1', 教学: '#d35400', 图书馆: '#8e44ad', 食堂: '#27ae60', 体育: '#b7950b', 活动: '#c0392b', 办公: '#5d6d7e',
}
export const zoneColor = (zone?: string) => ZONE_COLORS[zone ?? ''] ?? '#7f8c8d'
