import L from 'leaflet'

/** 一个热力通道：一组点（权重 0–1）用同一套色带渲染。 */
export type HeatChannel = { points: { lat: number; lng: number; w: number }[]; palette: keyof typeof PALETTES }

export const PALETTES = {
  // 需求 / 借不到车：黄 → 橙 → 红
  warm: ['#ffffb2', '#fecc5c', '#fd8d3c', '#f03b20', '#bd0026'],
  // 还不进 / 满站：浅蓝 → 深紫
  cool: ['#d0e6f7', '#8fb9e0', '#5a86c9', '#4a4cb0', '#3f007d'],
}

const ramps = new Map<string, Uint8ClampedArray>()
function ramp(name: keyof typeof PALETTES) {
  let data = ramps.get(name)
  if (!data) {
    const c = document.createElement('canvas')
    c.width = 256; c.height = 1
    const g = c.getContext('2d')!
    const grad = g.createLinearGradient(0, 0, 256, 0)
    PALETTES[name].forEach((color, i, all) => grad.addColorStop(i / (all.length - 1), color))
    g.fillStyle = grad
    g.fillRect(0, 0, 256, 1)
    data = g.getImageData(0, 0, 256, 1).data
    ramps.set(name, data)
  }
  return data
}

/**
 * 轻量热力图层（CRS.Simple 下按地图单位给半径，缩放时同步变化）。
 * 做法：先在离屏画布上按权重叠加径向透明度，再用色带给每个像素着色。
 */
export class HeatLayer extends L.Layer {
  private canvas!: HTMLCanvasElement
  private channels: HeatChannel[] = []

  constructor(private radius: number) { super() }

  setData(channels: HeatChannel[]) {
    this.channels = channels
    this.redraw()
    return this
  }

  onAdd(map: L.Map) {
    this.canvas = L.DomUtil.create('canvas', 'heat-canvas') as HTMLCanvasElement
    this.canvas.style.pointerEvents = 'none'
    map.getPane('overlayPane')!.appendChild(this.canvas)
    map.on('moveend resize zoomend viewreset', this.redraw, this)
    map.on('zoomstart', this.hide, this)
    this.redraw()
    return this
  }

  onRemove(map: L.Map) {
    map.off('moveend resize zoomend viewreset', this.redraw, this)
    map.off('zoomstart', this.hide, this)
    this.canvas.remove()
    return this
  }

  private hide() { if (this.canvas) this.canvas.style.visibility = 'hidden' }

  redraw() {
    const map = this._map
    if (!map || !this.canvas) return
    const size = map.getSize()
    const canvas = this.canvas
    canvas.style.visibility = ''
    L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0]))
    canvas.width = size.x
    canvas.height = size.y
    const ctx = canvas.getContext('2d')!
    ctx.clearRect(0, 0, size.x, size.y)
    const r = Math.max(8, this.radius * Math.pow(2, map.getZoom()))
    for (const channel of this.channels) {
      const points = channel.points.filter(p => p.w > 0.005)
      if (!points.length) continue
      const off = document.createElement('canvas')
      off.width = size.x
      off.height = size.y
      const g = off.getContext('2d')!
      for (const p of points) {
        const c = map.latLngToContainerPoint([p.lat, p.lng])
        if (c.x < -r || c.y < -r || c.x > size.x + r || c.y > size.y + r) continue
        const grad = g.createRadialGradient(c.x, c.y, 0, c.x, c.y, r)
        grad.addColorStop(0, `rgba(0,0,0,${Math.min(1, p.w)})`)
        grad.addColorStop(0.35, `rgba(0,0,0,${Math.min(1, p.w) * 0.7})`)
        grad.addColorStop(1, 'rgba(0,0,0,0)')
        g.fillStyle = grad
        g.fillRect(c.x - r, c.y - r, 2 * r, 2 * r)
      }
      const image = g.getImageData(0, 0, size.x, size.y)
      const px = image.data
      const colors = ramp(channel.palette)
      for (let i = 3; i < px.length; i += 4) {
        const a = px[i]
        if (!a) continue
        const k = a * 4
        px[i - 3] = colors[k]; px[i - 2] = colors[k + 1]; px[i - 1] = colors[k + 2]
        px[i] = Math.min(225, 60 + a * 0.9)        // 边缘半透明，中心不完全遮住底图
      }
      g.putImageData(image, 0, 0)
      ctx.drawImage(off, 0, 0)
    }
  }
}
