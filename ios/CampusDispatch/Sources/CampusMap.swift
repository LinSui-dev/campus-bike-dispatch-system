import SwiftUI

/// 校园小地图：道路、封路、站点库存、本车行驶路线与后续站点。自动缩放到本车路线附近。
struct CampusMap: View {
    let setup: SetupInfo
    let view: DriverView

    var body: some View {
        Canvas { ctx, size in
            let stations = Dictionary(uniqueKeysWithValues: (view.stations ?? []).map { ($0.id, $0) })
            let focus = focusPoints(stations)
            let t = transform(for: focus, in: size)
            let closed = Set(view.closedEdgeIds ?? [])

            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(Color(red: 0.92, green: 0.95, blue: 0.91)))
            // 道路
            for road in setup.roads.edges {
                guard road.polyline.count > 1 else { continue }
                var p = Path()
                p.addLines(road.polyline.map { t($0) })
                if closed.contains(road.id) {
                    ctx.stroke(p, with: .color(.red), style: StrokeStyle(lineWidth: 4, lineCap: .round, dash: [6, 5]))
                } else {
                    ctx.stroke(p, with: .color(.white), style: StrokeStyle(lineWidth: road.crossCampus ? 5 : 3.5, lineCap: .round))
                }
            }
            // 后续站点连线（虚线）
            if let route = view.route {
                let rest = route.stops.filter { $0.status != "completed" }.compactMap { stations[$0.stationId] }
                if rest.count > 1 {
                    var p = Path()
                    p.addLines(rest.map { t([$0.x, $0.y]) })
                    ctx.stroke(p, with: .color(.blue.opacity(0.55)), style: StrokeStyle(lineWidth: 2.5, dash: [6, 6]))
                }
            }
            // 当前行驶路段
            if let leg = view.vehicle?.leg, leg.polyline.count > 1 {
                var p = Path()
                p.addLines(leg.polyline.map { t($0) })
                ctx.stroke(p, with: .color(.blue), style: StrokeStyle(lineWidth: 5, lineCap: .round, lineJoin: .round))
            }
            // 站点
            let onRoute = Dictionary((view.route?.stops ?? []).filter { $0.status != "completed" }.map { ($0.stationId, $0) },
                                     uniquingKeysWith: { a, _ in a })
            for s in stations.values {
                let c = t([s.x, s.y])
                let r: CGFloat = onRoute[s.id] != nil ? 11 : 7
                let circle = Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
                ctx.fill(circle, with: .color(stockColor(s)))
                ctx.stroke(circle, with: .color(.white), lineWidth: 2)
                if let stop = onRoute[s.id] {
                    ctx.draw(Text("\(stop.index + 1)").font(.caption2.bold()).foregroundColor(.white), at: c)
                    ctx.draw(Text("\(s.name) \(stop.isPickup ? "取" : "送")\(stop.quantity)")
                                .font(.caption2.weight(.semibold)).foregroundColor(.primary),
                             at: CGPoint(x: c.x, y: c.y + 20))
                } else {
                    ctx.draw(Text("\(s.stock)").font(.system(size: 8, weight: .bold)).foregroundColor(.white), at: c)
                }
            }
            // 本车
            if let v = view.vehicle, v.position.count == 2 {
                let c = t(v.position)
                let box = Path(roundedRect: CGRect(x: c.x - 15, y: c.y - 30, width: 30, height: 20), cornerRadius: 5)
                ctx.fill(box, with: .color(.blue))
                ctx.draw(Text(Image(systemName: "truck.box.fill")).font(.caption).foregroundColor(.white),
                         at: CGPoint(x: c.x, y: c.y - 20))
                ctx.fill(Path(ellipseIn: CGRect(x: c.x - 4, y: c.y - 4, width: 8, height: 8)), with: .color(.blue))
            }
        }
        .overlay(alignment: .bottomLeading) {
            HStack(spacing: 10) {
                legend(.red, "缺车"); legend(.orange, "偏少"); legend(.green, "正常"); legend(.purple, "满站")
            }
            .font(.caption2)
            .padding(6)
            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 8))
            .padding(8)
        }
    }

    private func legend(_ c: Color, _ s: String) -> some View {
        HStack(spacing: 3) { Circle().fill(c).frame(width: 8, height: 8); Text(s) }
    }

    private func stockColor(_ s: StationInfo) -> Color {
        if s.stock <= 0 { return .red }
        let r = Double(s.stock) / Double(max(s.capacity, 1))
        if r >= 1 { return .purple }
        if r < 0.2 { return .orange }
        if r > 0.85 { return .blue }
        return .green
    }

    /// 需要显示的点：本车位置、当前路段、未完成的停靠站；没有任务时显示全图。
    private func focusPoints(_ stations: [String: StationInfo]) -> [[Double]] {
        var pts: [[Double]] = []
        if let v = view.vehicle, v.position.count == 2 { pts.append(v.position) }
        pts += view.vehicle?.leg?.polyline ?? []
        for stop in view.route?.stops ?? [] where stop.status != "completed" {
            if let s = stations[stop.stationId] { pts.append([s.x, s.y]) }
        }
        return pts.count > 1 ? pts : [[0, 0], [setup.map.width, setup.map.height]]
    }

    private func transform(for pts: [[Double]], in size: CGSize) -> ([Double]) -> CGPoint {
        var minX = pts.map { $0[0] }.min()!, maxX = pts.map { $0[0] }.max()!
        var minY = pts.map { $0[1] }.min()!, maxY = pts.map { $0[1] }.max()!
        let pad = 260.0
        minX -= pad; maxX += pad; minY -= pad; maxY += pad
        // 至少显示 1400×1000 的范围，并保持比例
        let w = max(maxX - minX, 1400), h = max(maxY - minY, 1000)
        let cx = (minX + maxX) / 2, cy = (minY + maxY) / 2
        let scale = min(size.width / w, size.height / h)
        return { p in
            CGPoint(x: size.width / 2 + (p[0] - cx) * scale, y: size.height / 2 + (p[1] - cy) * scale)
        }
    }
}
