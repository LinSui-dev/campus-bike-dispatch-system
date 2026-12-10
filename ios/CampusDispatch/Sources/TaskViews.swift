import SwiftUI

/// 当前任务卡：去哪站、取/送几辆、几点到、为什么。
struct TaskCard: View {
    let view: DriverView
    let run: RunInfo

    var body: some View {
        let start = run.startMinute
        if let route = view.route, let stop = currentStop(route) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(route.queued == true ? "下一条任务（排队中）" : "当前任务")
                        .font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                    Spacer()
                    Text("第 \(stop.index + 1)/\(route.stops.count) 站").font(.caption).foregroundStyle(.secondary)
                }
                HStack(alignment: .center, spacing: 14) {
                    ZStack {
                        Circle().fill(actionColor(stop).gradient).frame(width: 58, height: 58)
                        Text(stop.isPickup ? "取" : "送").font(.title.bold()).foregroundStyle(.white)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(stop.stationName).font(.title2.bold()).lineLimit(2).minimumScaleFactor(0.7)
                        Text("\(stop.isPickup ? "装上" : "卸下") \(stop.quantity) 辆")
                            .font(.title3.weight(.semibold)).foregroundStyle(actionColor(stop))
                    }
                }
                if let v = view.vehicle, let s = v.service, ["loading", "unloading"].contains(v.status) {
                    VStack(alignment: .leading, spacing: 4) {
                        ProgressView(value: Double(s.done), total: Double(max(s.total, 1))).tint(actionColor(stop))
                        Text("\(v.status == "loading" ? "已装" : "已卸") \(s.done)/\(s.total) 辆")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                }
                Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 6) {
                    GridRow {
                        if arrived(stop) {
                            info("状态", Format.stopStatus[stop.status] ?? stop.status)
                        } else {
                            info("预计到达", Format.clock(start, stop.etaSec))
                        }
                        info(stop.isPickup ? "需在此前腾位" : "需在此前送到", Format.clock(start, stop.deadlineSec),
                             highlight: !arrived(stop) && late(stop))
                    }
                    if let ready = stop.notBeforeSec {
                        GridRow {
                            info("到站候车至", Format.clock(start, ready))
                            info("候车原因", "等下课停进来的车")
                        }
                    }
                }
                Label(stop.reason, systemImage: "lightbulb")
                    .font(.subheadline).foregroundStyle(.primary)
                    .padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(.secondarySystemBackground), in: RoundedRectangle(cornerRadius: 10))
                if (view.queuedRoutes ?? 0) > 0 {
                    Text("之后还有 \(view.queuedRoutes!) 条路线排队").font(.caption).foregroundStyle(.secondary)
                }
            }
            .padding(16)
            .background(.background, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(actionColor(stop).opacity(0.35), lineWidth: 1.5))
        } else {
            VStack(spacing: 8) {
                Image(systemName: "checkmark.seal").font(.largeTitle).foregroundStyle(.green)
                Text("暂无调度任务").font(.headline)
                Text("在 \(view.vehicle?.stationName ?? "当前位置") 待命。系统每 15 分钟预测一次缺车/满站，有任务会提醒你。")
                    .font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(20)
            .background(.background, in: RoundedRectangle(cornerRadius: 16))
        }
    }

    private func currentStop(_ route: RouteInfo) -> Stop? {
        route.stops.first { $0.status != "completed" } ?? nil
    }
    /// 已到站（候车或装卸中）：不再显示规划时的预计到达时间
    private func arrived(_ s: Stop) -> Bool { ["waiting", "servicing"].contains(s.status) }
    private func late(_ s: Stop) -> Bool {
        guard let d = s.deadlineSec, let e = s.etaSec else { return false }
        return e > d
    }
    @ViewBuilder private func info(_ title: String, _ value: String, highlight: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            Text(value).font(.headline).monospacedDigit().foregroundStyle(highlight ? .red : .primary)
        }
    }
}

func actionColor(_ s: Stop) -> Color { s.isPickup ? .green : .orange }

/// 本条路线的全部停靠点。
struct StopList: View {
    let route: RouteInfo
    let startMinute: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("路线 · \(route.stops.count) 站").font(.headline).padding(.bottom, 8)
            ForEach(route.stops) { stop in
                HStack(alignment: .top, spacing: 12) {
                    VStack(spacing: 0) {
                        ZStack {
                            Circle().fill(stop.status == "completed" ? Color.gray.opacity(0.4) : actionColor(stop))
                                .frame(width: 26, height: 26)
                            if stop.status == "completed" {
                                Image(systemName: "checkmark").font(.caption.bold()).foregroundStyle(.white)
                            } else {
                                Text("\(stop.index + 1)").font(.caption.bold()).foregroundStyle(.white)
                            }
                        }
                        if stop.index < route.stops.count - 1 {
                            Rectangle().fill(Color.secondary.opacity(0.3)).frame(width: 2).frame(minHeight: 30)
                        }
                    }
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(stop.stationName).font(.subheadline.weight(.semibold))
                                .strikethrough(stop.status == "completed")
                            Spacer()
                            Text("\(stop.isPickup ? "取" : "送") \(stop.status == "completed" ? stop.actualQuantity : stop.quantity)")
                                .font(.subheadline.bold()).foregroundStyle(actionColor(stop))
                        }
                        Text("\(Format.stopStatus[stop.status] ?? stop.status) · 预计 \(Format.clock(startMinute, stop.etaSec)) · \(stop.reason)")
                            .font(.caption).foregroundStyle(.secondary).lineLimit(2)
                    }
                    .padding(.bottom, 10)
                }
                .opacity(stop.status == "completed" ? 0.6 : 1)
            }
        }
        .padding(14)
        .background(.background, in: RoundedRectangle(cornerRadius: 14))
    }
}
