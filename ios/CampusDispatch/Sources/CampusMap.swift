import SwiftUI

/// 地图视角：中心（地图坐标，与站点坐标相同，原点左上、单位为底图像素）和缩放（每个地图单位多少屏幕点）。
struct MapCamera: Equatable {
    var center: CGPoint
    var scale: CGFloat
}

/// 校园地图：完整底图（与网页端相同，含建筑与道路名称）+ 封路、站点库存、本车路线与位置。
/// camera 为 nil 时自动对准本车路线。
struct CampusMapCanvas: View {
    let setup: SetupInfo
    let view: DriverView
    var camera: MapCamera?

    var body: some View {
        Canvas { ctx, size in
            let stations = Dictionary(uniqueKeysWithValues: (view.stations ?? []).map { ($0.id, $0) })
            let cam = camera ?? CampusMapCanvas.fit(points: focusPoints(stations), setup: setup, in: size)
            let t: ([Double]) -> CGPoint = { p in
                CGPoint(x: size.width / 2 + (p[0] - cam.center.x) * cam.scale,
                        y: size.height / 2 + (p[1] - cam.center.y) * cam.scale)
            }
            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(Color(red: 0.86, green: 0.9, blue: 0.84)))
            // 底图
            let origin = t([0, 0])
            ctx.draw(ctx.resolve(Image("CampusMap")),
                     in: CGRect(x: origin.x, y: origin.y, width: setup.map.width * cam.scale, height: setup.map.height * cam.scale))
            // 封闭路段
            let closed = Set(view.closedEdgeIds ?? [])
            for road in setup.roads.edges where closed.contains(road.id) && road.polyline.count > 1 {
                var p = Path(); p.addLines(road.polyline.map { t($0) })
                ctx.stroke(p, with: .color(.red), style: StrokeStyle(lineWidth: 5, lineCap: .round, dash: [7, 6]))
            }
            // 后续站点连线
            if let route = view.route {
                let rest = route.stops.filter { $0.status != "completed" }.compactMap { stations[$0.stationId] }
                if rest.count > 1 {
                    var p = Path(); p.addLines(rest.map { t([$0.x, $0.y]) })
                    ctx.stroke(p, with: .color(.blue.opacity(0.6)), style: StrokeStyle(lineWidth: 3, dash: [7, 6]))
                }
            }
            // 当前行驶路段（沿道路）
            if let leg = view.vehicle?.leg, leg.polyline.count > 1 {
                var p = Path(); p.addLines(leg.polyline.map { t($0) })
                ctx.stroke(p, with: .color(.white), style: StrokeStyle(lineWidth: 9, lineCap: .round, lineJoin: .round))
                ctx.stroke(p, with: .color(.blue), style: StrokeStyle(lineWidth: 5.5, lineCap: .round, lineJoin: .round))
            }
            // 站点
            let onRoute = Dictionary((view.route?.stops ?? []).filter { $0.status != "completed" }.map { ($0.stationId, $0) },
                                     uniquingKeysWith: { a, _ in a })
            for s in stations.values {
                let c = t([s.x, s.y])
                guard c.x > -40, c.y > -40, c.x < size.width + 40, c.y < size.height + 40 else { continue }
                let stop = onRoute[s.id]
                let r: CGFloat = stop != nil ? 13 : 10
                let circle = Path(ellipseIn: CGRect(x: c.x - r, y: c.y - r, width: 2 * r, height: 2 * r))
                ctx.fill(circle, with: .color(stockColor(s)))
                ctx.stroke(circle, with: .color(.white), lineWidth: 2.5)
                ctx.draw(Text("\(s.stock)").font(.system(size: stop != nil ? 11 : 9, weight: .bold)).foregroundColor(.white), at: c)
                if let stop {
                    let label = Text("\(stop.index + 1). \(stop.isPickup ? "取" : "送") \(stop.quantity)")
                        .font(.caption2.bold()).foregroundColor(.white)
                    let resolved = ctx.resolve(label)
                    let sz = resolved.measure(in: size)
                    let box = CGRect(x: c.x - sz.width / 2 - 6, y: c.y + r + 3, width: sz.width + 12, height: sz.height + 4)
                    ctx.fill(Path(roundedRect: box, cornerRadius: 6), with: .color(actionColor(stop)))
                    ctx.draw(resolved, at: CGPoint(x: box.midX, y: box.midY))
                }
            }
            // 本车
            if let v = view.vehicle, v.position.count == 2 {
                let c = t(v.position)
                ctx.fill(Path(ellipseIn: CGRect(x: c.x - 6, y: c.y - 6, width: 12, height: 12)), with: .color(.white))
                ctx.fill(Path(ellipseIn: CGRect(x: c.x - 4.5, y: c.y - 4.5, width: 9, height: 9)), with: .color(.blue))
                let box = CGRect(x: c.x - 17, y: c.y - 36, width: 34, height: 24)
                ctx.fill(Path(roundedRect: box, cornerRadius: 6), with: .color(.blue))
                ctx.stroke(Path(roundedRect: box, cornerRadius: 6), with: .color(.white), lineWidth: 1.5)
                ctx.draw(Text(Image(systemName: "truck.box.fill")).font(.callout).foregroundColor(.white),
                         at: CGPoint(x: box.midX, y: box.midY))
            }
        }
    }

    private func stockColor(_ s: StationInfo) -> Color {
        if s.stock <= 0 { return .red }
        let r = Double(s.stock) / Double(max(s.capacity, 1))
        if r >= 1 { return .purple }
        if r < 0.2 { return .orange }
        if r > 0.85 { return .blue }
        return .green
    }

    /// 自动视角关注的点：本车、当前路段、未完成的停靠站；没有任务时以本车为中心。
    private func focusPoints(_ stations: [String: StationInfo]) -> [CGPoint] {
        var pts: [CGPoint] = []
        if let v = view.vehicle, v.position.count == 2 { pts.append(CGPoint(x: v.position[0], y: v.position[1])) }
        pts += (view.vehicle?.leg?.polyline ?? []).map { CGPoint(x: $0[0], y: $0[1]) }
        for stop in view.route?.stops ?? [] where stop.status != "completed" {
            if let s = stations[stop.stationId] { pts.append(CGPoint(x: s.x, y: s.y)) }
        }
        return pts
    }

    /// 让一组点（外加留白）完整落在视图内；范围至少 900×650 地图单位，避免放得太大。
    static func fit(points: [CGPoint], setup: SetupInfo, in size: CGSize, pad: CGFloat = 220,
                    minSpan: CGSize = CGSize(width: 900, height: 650)) -> MapCamera {
        guard size.width > 0, size.height > 0 else { return MapCamera(center: .zero, scale: 1) }
        guard !points.isEmpty else { return whole(setup: setup, in: size) }
        let xs = points.map(\.x), ys = points.map(\.y)
        let w = max(xs.max()! - xs.min()! + 2 * pad, minSpan.width)
        let h = max(ys.max()! - ys.min()! + 2 * pad, minSpan.height)
        return MapCamera(center: CGPoint(x: (xs.min()! + xs.max()!) / 2, y: (ys.min()! + ys.max()!) / 2),
                         scale: min(size.width / w, size.height / h))
    }

    static func whole(setup: SetupInfo, in size: CGSize) -> MapCamera {
        MapCamera(center: CGPoint(x: setup.map.width / 2, y: setup.map.height / 2),
                  scale: min(size.width / setup.map.width, size.height / setup.map.height))
    }
}

/// 卡片里的小地图：自动对准本车路线，点一下打开全屏地图。
struct CampusMap: View {
    let setup: SetupInfo
    let view: DriverView
    @State private var fullScreen = false

    var body: some View {
        CampusMapCanvas(setup: setup, view: view)
            .overlay(alignment: .bottomLeading) { MapLegend().padding(8) }
            .overlay(alignment: .topTrailing) {
                Image(systemName: "arrow.up.left.and.arrow.down.right")
                    .font(.callout.weight(.semibold))
                    .padding(8)
                    .background(.ultraThinMaterial, in: Circle())
                    .padding(8)
            }
            .contentShape(Rectangle())
            .onTapGesture { fullScreen = true }
            .fullScreenCover(isPresented: $fullScreen) { MapScreen(setup: setup) }
    }
}

/// 全屏地图：双指缩放、拖动；可跟随本车或查看全图。
struct MapScreen: View {
    let setup: SetupInfo
    @Environment(DriverStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var camera: MapCamera?
    @State private var gestureStart: MapCamera?
    @State private var follow = true
    @State private var size: CGSize = .zero

    var body: some View {
        GeometryReader { geo in
            ZStack(alignment: .top) {
                if let view = store.view {
                    CampusMapCanvas(setup: setup, view: view, camera: camera)
                        .gesture(pan.simultaneously(with: zoom))
                        .ignoresSafeArea()
                }
                controls
            }
            .onAppear { size = geo.size; camera = followCamera() ?? CampusMapCanvas.whole(setup: setup, in: geo.size) }
            .onChange(of: geo.size) { _, new in size = new }
        }
        .ignoresSafeArea(edges: .bottom)
        .onChange(of: store.view?.run?.simTimeSec) { _, _ in
            if follow, let c = followCamera(keepScale: true) { camera = c }
        }
    }

    private var controls: some View {
        HStack {
            Button { dismiss() } label: { Image(systemName: "xmark").padding(12) }
                .background(.regularMaterial, in: Circle())
            Spacer()
            if let run = store.view?.run {
                Text(run.clock).font(.headline.monospacedDigit())
                    .padding(.horizontal, 14).padding(.vertical, 8)
                    .background(.regularMaterial, in: Capsule())
            }
            Spacer()
            Menu {
                Button { follow = true; camera = followCamera() } label: { Label("跟随本车", systemImage: "location.fill") }
                Button { follow = false; camera = CampusMapCanvas.whole(setup: setup, in: size) } label: {
                    Label("查看全图", systemImage: "map")
                }
            } label: {
                Image(systemName: follow ? "location.fill" : "location").padding(12)
            }
            .background(.regularMaterial, in: Circle())
        }
        .font(.title3)
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .overlay(alignment: .bottomLeading) { EmptyView() }
    }

    private func followCamera(keepScale: Bool = false) -> MapCamera? {
        guard let v = store.view?.vehicle, v.position.count == 2 else { return nil }
        let center = CGPoint(x: v.position[0], y: v.position[1])
        let base = CampusMapCanvas.whole(setup: setup, in: size).scale
        return MapCamera(center: center, scale: keepScale ? (camera?.scale ?? base * 3) : min(max(base * 3, 0.3), 0.7))
    }

    private var minScale: CGFloat { CampusMapCanvas.whole(setup: setup, in: size).scale * 0.9 }

    private var pan: some Gesture {
        DragGesture(minimumDistance: 4)
            .onChanged { g in
                follow = false
                if gestureStart == nil { gestureStart = camera }
                guard let start = gestureStart else { return }
                camera = MapCamera(center: CGPoint(x: start.center.x - g.translation.width / start.scale,
                                                   y: start.center.y - g.translation.height / start.scale),
                                   scale: camera?.scale ?? start.scale)
            }
            .onEnded { _ in gestureStart = nil }
    }

    private var zoom: some Gesture {
        MagnifyGesture()
            .onChanged { g in
                if gestureStart == nil { gestureStart = camera }
                guard let start = gestureStart else { return }
                // 上限约为底图原始清晰度（4500 像素宽的底图在 3 倍屏上 1:1）
                let scale = min(max(start.scale * g.magnification, minScale), 0.7)
                camera = MapCamera(center: camera?.center ?? start.center, scale: scale)
            }
            .onEnded { _ in gestureStart = nil }
    }
}

struct MapLegend: View {
    var body: some View {
        HStack(spacing: 9) {
            item(.red, "缺车"); item(.orange, "偏少"); item(.green, "正常"); item(.blue, "偏满"); item(.purple, "满站")
        }
        .font(.caption2)
        .padding(.horizontal, 8).padding(.vertical, 5)
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 8))
    }
    private func item(_ c: Color, _ s: String) -> some View {
        HStack(spacing: 3) { Circle().fill(c).frame(width: 8, height: 8); Text(s) }
    }
}
