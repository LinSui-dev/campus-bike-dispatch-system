import SwiftUI

struct ContentView: View {
    @Environment(DriverStore.self) private var store
    @State private var showSettings = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    if let view = store.view, let run = view.run {
                        StatusHeader(run: run, vehicle: view.vehicle)
                        ForEach(view.notices ?? []) { NoticeRow(notice: $0) }
                        TaskCard(view: view, run: run)
                        if let setup = store.setup {
                            CampusMap(setup: setup, view: view)
                                .frame(height: 300)
                                .clipShape(RoundedRectangle(cornerRadius: 14))
                        }
                        if let route = view.route { StopList(route: route, startMinute: run.startMinute) }
                        FleetSection(fleet: view.fleet ?? [], current: view.vehicle?.id, metrics: view.metrics)
                    } else if store.connected {
                        EmptyState(icon: "pause.circle", title: "仿真未运行",
                                   detail: "请在电脑上的仿真页点「开始仿真」，任务会自动出现在这里。")
                    } else {
                        EmptyState(icon: "wifi.exclamationmark", title: "未连接服务器",
                                   detail: (store.lastError ?? "正在连接…") + "\n点右上角齿轮修改服务器地址。")
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.horizontal, 16)
                .padding(.bottom, 24)
            }
            .background(Color(.systemGroupedBackground))
            .navigationTitle(store.vehicleId ?? "单车调度")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) { VehiclePicker() }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showSettings = true } label: { Image(systemName: "gearshape") }
                }
            }
            .sheet(isPresented: $showSettings) { SettingsView() }
            .overlay(alignment: .top) { AlertBanner() }
        }
    }
}

struct VehiclePicker: View {
    @Environment(DriverStore.self) private var store
    var body: some View {
        Menu {
            ForEach(store.view?.vehicleIds ?? [], id: \.self) { id in
                Button { store.vehicleId = id } label: {
                    if id == store.vehicleId { Label(id, systemImage: "checkmark") } else { Text(id) }
                }
            }
        } label: {
            Label("车辆", systemImage: "truck.box")
        }
    }
}

struct StatusHeader: View {
    let run: RunInfo
    let vehicle: Vehicle?
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 2) {
                Text(run.clock).font(.system(size: 34, weight: .bold, design: .rounded)).monospacedDigit()
                Text("\(run.scenarioName) · 仿真时间 \(Int(run.speed))×")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if let v = vehicle {
                VStack(alignment: .trailing, spacing: 4) {
                    Text(Format.vehicleStatus[v.status] ?? v.status)
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, 10).padding(.vertical, 4)
                        .background(statusColor(v.status).opacity(0.15), in: Capsule())
                        .foregroundStyle(statusColor(v.status))
                    Text("车上 \(v.cargo)/\(v.capacity) 辆").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .padding(.top, 8)
    }
}

func statusColor(_ status: String) -> Color {
    switch status {
    case "idle", "route_waiting": return .gray
    case "loading", "staged": return .green
    case "unloading": return .orange
    case "blocked": return .red
    default: return .blue
    }
}

struct NoticeRow: View {
    let notice: Notice
    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: notice.status == "active" ? "exclamationmark.triangle.fill" : "megaphone")
                .foregroundStyle(notice.status == "active" ? .red : .orange)
            VStack(alignment: .leading, spacing: 1) {
                Text(notice.name).font(.subheadline.weight(.semibold))
                Text((notice.status == "active" ? "进行中 " : "已公告 ") + notice.time)
                    .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
        }
        .padding(12)
        .background(.background, in: RoundedRectangle(cornerRadius: 12))
    }
}

struct FleetSection: View {
    let fleet: [FleetItem]
    let current: String?
    let metrics: Metrics?
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("车队概况").font(.headline)
            ForEach(fleet) { v in
                HStack {
                    Image(systemName: "truck.box.fill").foregroundStyle(v.id == current ? .blue : .secondary)
                    Text(v.id).fontWeight(v.id == current ? .semibold : .regular)
                    Spacer()
                    Text(Format.vehicleStatus[v.status] ?? v.status).foregroundStyle(statusColor(v.status))
                    Text("\(v.cargo)/\(v.capacity)").monospacedDigit().foregroundStyle(.secondary)
                }
                .font(.subheadline)
            }
            if let m = metrics {
                Divider()
                HStack {
                    Label(m.borrowSuccessRate.map { String(format: "借车成功率 %.1f%%", $0 * 100) } ?? "借车成功率 —",
                          systemImage: "bicycle")
                    Spacer()
                    Text("已搬运 \(m.picked) 辆")
                }
                .font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(14)
        .background(.background, in: RoundedRectangle(cornerRadius: 14))
    }
}

struct EmptyState: View {
    let icon: String, title: String, detail: String
    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: icon).font(.system(size: 48)).foregroundStyle(.secondary)
            Text(title).font(.title3.weight(.semibold))
            Text(detail).font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.center)
        }
        .padding(.top, 120)
        .padding(.horizontal, 24)
    }
}

struct AlertBanner: View {
    @Environment(DriverStore.self) private var store
    var body: some View {
        if let alert = store.alert {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: icon(alert.kind)).font(.title2).foregroundStyle(.white)
                VStack(alignment: .leading, spacing: 2) {
                    Text(alert.title).font(.headline).foregroundStyle(.white)
                    Text(alert.detail).font(.subheadline).foregroundStyle(.white.opacity(0.9))
                }
                Spacer()
            }
            .padding(14)
            .background(color(alert.kind), in: RoundedRectangle(cornerRadius: 16))
            .shadow(radius: 8, y: 4)
            .padding(.horizontal, 12)
            .transition(.move(edge: .top).combined(with: .opacity))
            .onTapGesture { store.alert = nil }
            .animation(.spring, value: alert)
        }
    }
    private func icon(_ k: Alert.Kind) -> String {
        switch k { case .task: "bell.badge.fill"; case .info: "checkmark.circle.fill"; case .warning: "exclamationmark.triangle.fill" }
    }
    private func color(_ k: Alert.Kind) -> Color {
        switch k { case .task: .blue; case .info: .green; case .warning: .red }
    }
}

struct SettingsView: View {
    @Environment(DriverStore.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var server = ""
    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("http://192.168.1.10:8000", text: $server)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                } header: { Text("仿真服务器") } footer: {
                    Text("模拟器用 http://localhost:8000；真机请填运行后端那台电脑的局域网 IP（后端需以 --host 0.0.0.0 启动）。")
                }
                Section("状态") {
                    LabeledContent("连接", value: store.connected ? "已连接" : (store.lastError ?? "未连接"))
                    LabeledContent("当前车辆", value: store.vehicleId ?? "—")
                }
            }
            .navigationTitle("设置")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成") { store.serverText = server; store.reconnect(); dismiss() }
                }
            }
            .onAppear { server = store.serverText }
        }
    }
}
