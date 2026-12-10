import Foundation
import Observation
import UIKit

/// 一条应用内提醒（新任务、到下一站、受阻、封路等）。
struct Alert: Identifiable, Equatable {
    enum Kind { case task, info, warning }
    let id = UUID()
    var kind: Kind
    var title: String
    var detail: String
}

@MainActor
@Observable
final class DriverStore {
    var serverText: String {
        didSet { UserDefaults.standard.set(serverText, forKey: "server") }
    }
    var vehicleId: String? {
        didSet { UserDefaults.standard.set(vehicleId, forKey: "vehicle"); lastRouteId = nil; lastStop = nil }
    }
    private(set) var view: DriverView?
    private(set) var setup: SetupInfo?
    private(set) var connected = false
    private(set) var lastError: String?
    var alert: Alert?

    private var lastRouteId: String?
    private var lastStop: Int?
    private var lastBlocked = false
    private var seenNotices = Set<String>()
    private var polling: Task<Void, Never>?

    init() {
        serverText = UserDefaults.standard.string(forKey: "server") ?? "http://localhost:8000"
        vehicleId = UserDefaults.standard.string(forKey: "vehicle")
    }

    private var client: APIClient? {
        guard let url = URL(string: serverText.trimmingCharacters(in: .whitespaces)), url.scheme != nil else { return nil }
        return APIClient(baseURL: url)
    }

    func start() {
        polling?.cancel()
        polling = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refresh()
                try? await Task.sleep(for: .milliseconds(800))
            }
        }
    }

    func reconnect() {
        setup = nil
        seenNotices = []
        lastRouteId = nil
        start()
    }

    func refresh() async {
        guard let client else { connected = false; lastError = "服务器地址无效"; return }
        do {
            if setup == nil { setup = try await client.setup() }
            let fresh = try await client.driver(vehicleId: vehicleId)
            connected = true
            lastError = nil
            if vehicleId == nil, let first = fresh.vehicleIds?.first { vehicleId = first }
            detectChanges(fresh)
            view = fresh
        } catch {
            connected = false
            lastError = "无法连接 \(serverText)"
        }
    }

    /// 与上一次状态比较，生成提醒并振动。
    private func detectChanges(_ fresh: DriverView) {
        guard fresh.run != nil else { return }
        let start = fresh.run?.startMinute ?? 0
        if let route = fresh.route, route.id != lastRouteId {
            if lastRouteId != nil || view != nil, let first = route.stops.first(where: { $0.status != "completed" }) {
                let verb = first.isPickup ? "取" : "送"
                var detail = "前往 \(first.stationName) \(verb) \(first.quantity) 辆"
                if let d = first.deadlineSec { detail += "，\(Format.clock(start, d)) 前到达" }
                notify(Alert(kind: .task, title: route.queued == true ? "已排队的新任务" : "新调度任务", detail: detail),
                       haptic: .success)
            }
            lastRouteId = route.id
            lastStop = route.stopIndex
        } else if let route = fresh.route, let last = lastStop, route.stopIndex > last {
            if route.stopIndex < route.stops.count {
                let next = route.stops[route.stopIndex]
                notify(Alert(kind: .info, title: "下一站：\(next.stationName)",
                             detail: "\(next.isPickup ? "取" : "送") \(next.quantity) 辆 · \(next.reason)"), haptic: .success)
            }
            lastStop = route.stopIndex
        } else if fresh.route == nil, lastRouteId != nil {
            notify(Alert(kind: .info, title: "本条路线已完成", detail: "车辆空闲，等待下一次调度"), haptic: .success)
            lastRouteId = nil
            lastStop = nil
        }
        let blocked = fresh.vehicle?.status == "blocked"
        if blocked && !lastBlocked {
            notify(Alert(kind: .warning, title: "道路受阻", detail: fresh.vehicle?.blockedReason ?? "前方道路封闭，等待重新规划"),
                   haptic: .warning)
        }
        lastBlocked = blocked
        for notice in fresh.notices ?? [] where notice.status == "active" && !seenNotices.contains(notice.id) {
            seenNotices.insert(notice.id)
            notify(Alert(kind: .warning, title: notice.name, detail: "进行中 \(notice.time)"), haptic: .warning)
        }
    }

    private func notify(_ alert: Alert, haptic: UINotificationFeedbackGenerator.FeedbackType) {
        self.alert = alert
        UINotificationFeedbackGenerator().notificationOccurred(haptic)
        let id = alert.id
        Task { [weak self] in
            try? await Task.sleep(for: .seconds(6))
            if self?.alert?.id == id { self?.alert = nil }
        }
    }
}
