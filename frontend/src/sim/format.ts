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
  if (stock <= 0) return '#dc2626'
  const r = stock / capacity
  if (r >= 1) return '#7c3aed'
  if (r < 0.2) return '#f59e0b'
  if (r > 0.85) return '#3b82f6'
  return '#16a34a'
}

const VEHICLE_COLORS = ['#7c3aed', '#ea580c', '#0d9488', '#db2777', '#334155', '#ca8a04']
/** 每辆调度车的固定颜色（按车辆在车队中的序号）。 */
export const colorOf = (id: string, ids: string[]) =>
  VEHICLE_COLORS[Math.max(0, ids.indexOf(id)) % VEHICLE_COLORS.length]

export const ZONE_COLORS: Record<string, string> = {
  宿舍: '#3b82f6', 教学: '#ea580c', 图书馆: '#8b5cf6', 食堂: '#16a34a', 体育: '#ca8a04', 活动: '#dc2626', 办公: '#64748b',
}
export const zoneColor = (zone?: string) => ZONE_COLORS[zone ?? ''] ?? '#94a3b8'
