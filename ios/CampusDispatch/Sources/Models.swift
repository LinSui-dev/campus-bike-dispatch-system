import Foundation

// 与后端 GET /api/sim/driver 对应（键名由 snake_case 自动转换）

struct DriverView: Decodable {
    var run: RunInfo?
    var vehicleIds: [String]?
    var vehicle: Vehicle?
    var route: RouteInfo?
    var queuedRoutes: Int?
    var fleet: [FleetItem]?
    var stations: [StationInfo]?
    var closedEdgeIds: [String]?
    var notices: [Notice]?
    var metrics: Metrics?
}

struct RunInfo: Decodable {
    var runId: String
    var status: String
    var simTimeSec: Double
    var clock: String
    var startMinute: Int
    var scenarioName: String
    var speed: Double
}

struct Service: Decodable, Equatable { var done: Int; var total: Int }
struct Leg: Decodable { var toId: String; var polyline: [[Double]] }

struct Vehicle: Decodable {
    var id: String
    var status: String
    var cargo: Int
    var capacity: Int
    var stationId: String
    var stationName: String?
    var position: [Double]
    var service: Service?
    var routeId: String?
    var stopIndex: Int
    var blockedReason: String?
    var leg: Leg?
}

struct RouteInfo: Decodable {
    var id: String
    var stopIndex: Int
    var stops: [Stop]
    var queued: Bool?
}

struct Stop: Decodable, Identifiable {
    var index: Int
    var stationId: String
    var stationName: String
    var action: String          // pickup / dropoff
    var quantity: Int
    var actualQuantity: Int
    var status: String          // pending / travelling / waiting / servicing / completed / blocked
    var etaSec: Double?
    var notBeforeSec: Double?
    var deadlineSec: Double?
    var reason: String
    var id: Int { index }
    var isPickup: Bool { action == "pickup" }
}

struct FleetItem: Decodable, Identifiable {
    var id: String
    var status: String
    var cargo: Int
    var capacity: Int
    var stationName: String
}

struct StationInfo: Decodable, Identifiable {
    var id: String
    var name: String
    var x: Double
    var y: Double
    var stock: Int
    var capacity: Int
}

struct Notice: Decodable, Identifiable {
    var id: String
    var name: String
    var status: String          // announced / active
    var time: String
}

struct Metrics: Decodable {
    var borrowSuccessRate: Double?
    var borrowFailed: Int
    var picked: Int
}

// GET /api/sim/setup 中画地图需要的部分
struct SetupInfo: Decodable {
    struct MapSize: Decodable { var width: Double; var height: Double }
    struct Road: Decodable { var id: String; var polyline: [[Double]]; var crossCampus: Bool }
    struct Roads: Decodable { var edges: [Road] }
    var map: MapSize
    var roads: Roads
}

enum Format {
    static func clock(_ startMinute: Int, _ sec: Double?) -> String {
        guard let sec else { return "—" }
        let total = startMinute * 60 + Int(sec)
        return String(format: "%02d:%02d", total / 3600 % 24, total / 60 % 60)
    }

    static let vehicleStatus: [String: String] = [
        "idle": "空闲待命", "empty_travel": "空车前往", "loading": "装车中", "loaded_travel": "载车行驶",
        "unloading": "卸车中", "blocked": "道路受阻", "route_waiting": "等待下一条路线", "staged": "候车装车",
    ]
    static let stopStatus: [String: String] = [
        "pending": "待执行", "travelling": "前往中", "waiting": "等待中", "servicing": "装卸中",
        "completed": "已完成", "blocked": "受阻",
    ]
}
