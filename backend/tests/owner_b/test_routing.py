"""v2 多站路线：路线时间、载量、截断、不可达、封路、不重复占用、基线构造。

所有例子统一：step=60 秒，调度车 12 km/h（每步 200 米），装卸 30 秒/辆（按步向上取整）。
路网是一条线：A —400m— B —400m— C —400m— D，相邻站行驶 2 步（120 秒）。
"""
import pytest

from app.dispatch.forecast import StationForecast
from app.dispatch.routing import (DEFICIT, DROPOFF, PICKUP, SURPLUS, Planner, RouteOracle, StationBook,
                                  VehicleCursor, build_nearest_neighbor, build_pair_routes, check_routes,
                                  handling_sec)

from .graph_network import GraphNetwork

LINE = {"ab": ("A", "B", 400), "bc": ("B", "C", 400), "cd": ("C", "D", 400)}
HANDLING = 30


def make_planner(stations, edges=LINE, closures=(), now=0, window=1800):
    """stations: {id: dict(cap, stock, surplus=0, deficit=0, short=None, full=None)}；预计库存全程不变。"""
    rows, forecasts, capacity = {}, {}, {}
    for sid, s in stations.items():
        rows[sid] = {"surplus": s.get("surplus", 0), "deficit": s.get("deficit", 0),
                     "first_shortage_sec": s.get("short"), "first_full_sec": s.get("full")}
        forecasts[sid] = StationForecast(0, 0, 0, s["stock"], path=((now, float(s["stock"]), 0.0),))
        capacity[sid] = s["cap"]
    oracle = RouteOracle(GraphNetwork(edges), 60, 12, closures)
    return Planner(oracle, StationBook(rows, forecasts, capacity), now, now + window, HANDLING)


def cursor(vid="v1", at="A", t=0, load=0, cap=20):
    return VehicleCursor(vid, cap, at, t, load)


def stops_of(c):
    return [(s["station_id"], s["action"], s["quantity"], s["eta_sec"], s["depart_sec"], s["load_after"])
            for s in c.stops]


def problems(planner, cursors, supply=None, demand=None):
    return check_routes([planner.to_route(c) for c in cursors], planner.oracle, planner.book.capacity,
                        HANDLING, supply, demand, {c.vehicle_id: c.capacity for c in cursors})


# ---------------- 时间与基本计算 ----------------

def test_handling_rounds_up_to_step():
    assert handling_sec(0, 30, 60) == 0
    assert handling_sec(1, 30, 60) == 60
    assert handling_sec(4, 30, 60) == 120
    assert handling_sec(13, 30, 60) == 420     # 390 秒 → 7 步


def test_route_time_hand_calculation():
    """A 出发 t=0：B 取 4（到 120，装 120 秒，离 240）→ C 送 4（到 360，离 480）。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 4},
                      "C": {"cap": 20, "stock": 0, "deficit": 4, "short": 600}, "D": {"cap": 20, "stock": 0}})
    c = cursor()
    p.add_stop(c, "B", PICKUP, 4, SURPLUS)
    p.add_stop(c, "C", DROPOFF, 4, DEFICIT)
    assert stops_of(c) == [("B", "pickup", 4, 120, 240, 4), ("C", "dropoff", 4, 360, 480, 0)]
    assert c.stops[1]["deadline_sec"] == 600 and c.stops[1]["late_sec"] == 0
    assert problems(p, [c]) == []


# ---------------- 2.4 验收用例 ----------------

def test_idle_fleet_arrives_before_shortage():
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 6},
                      "C": {"cap": 20, "stock": 0, "deficit": 6, "short": 600}, "D": {"cap": 20, "stock": 0}})
    c = cursor()
    build_nearest_neighbor(p, [c])
    # B 取 6：到 120，装 180 → 300；C 送 6：到 420 ≤ 600
    assert stops_of(c) == [("B", "pickup", 6, 120, 300, 6), ("C", "dropoff", 6, 420, 600, 0)]
    assert all(s["late_sec"] == 0 for s in c.stops)


def test_busy_fleet_is_late():
    """车要到 t=900 才空闲：C 的送车到达 900+120+180+120 = 1320，截止 600，晚到 720 秒。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 6},
                      "C": {"cap": 20, "stock": 0, "deficit": 6, "short": 600}, "D": {"cap": 20, "stock": 0}})
    c = cursor(t=900)
    build_nearest_neighbor(p, [c])
    drop = c.stops[-1]
    assert (drop["station_id"], drop["eta_sec"], drop["late_sec"]) == ("C", 1320, 720)


def test_multi_stop_load_never_exceeds_capacity():
    """容量 10：A 盈余 6、B 盈余 6，C、D 各缺 6。载量全程在 0..10，先取后送。"""
    p = make_planner({"A": {"cap": 20, "stock": 10, "surplus": 6}, "B": {"cap": 20, "stock": 10, "surplus": 6},
                      "C": {"cap": 20, "stock": 0, "deficit": 6}, "D": {"cap": 20, "stock": 0, "deficit": 6}})
    c = cursor(cap=10)
    build_nearest_neighbor(p, [c])
    loads = [s["load_after"] for s in c.stops]
    assert all(0 <= x <= 10 for x in loads) and c.load == 0
    assert sum(s["quantity"] for s in c.stops if s["action"] == DROPOFF) == 12
    assert problems(p, [c], {"A": 6, "B": 6}, {"C": 6, "D": 6}) == []
    # 第一站必须是取车（空车不能送）
    assert c.stops[0]["action"] == PICKUP


def test_quantities_truncated_by_stock_and_free_docks():
    """B 名义盈余 8 但只有 2 辆车；C 名义缺口 10 但只剩 3 个空位：只取 2，送 2。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 2, "surplus": 8},
                      "C": {"cap": 20, "stock": 17, "deficit": 10}, "D": {"cap": 20, "stock": 0}})
    c = cursor()
    assert p.add_stop(c, "B", PICKUP, 8, SURPLUS)["quantity"] == 2
    assert p.add_stop(c, "C", DROPOFF, 10, DEFICIT)["quantity"] == 2
    c2 = cursor("v2", at="B", load=5)
    # C 只剩 1 个空位（20-17-已承诺 2）
    assert p.add_stop(c2, "C", DROPOFF, 5, DEFICIT)["quantity"] == 1


def test_unreachable_station_is_skipped_not_error():
    """D 与其他站不连通：D 的缺口不进入路线，留在未分配。"""
    edges = {"ab": ("A", "B", 400), "bc": ("B", "C", 400), "dx": ("D", "X", 400)}
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 8},
                      "C": {"cap": 20, "stock": 0, "deficit": 4}, "D": {"cap": 20, "stock": 0, "deficit": 4}},
                     edges=edges)
    c = cursor()
    build_nearest_neighbor(p, [c])
    assert all(s["station_id"] != "D" for s in c.stops)
    assert p.book.deficit["D"] == 4 and p.book.deficit["C"] == 0
    assert problems(p, [c]) == []


def test_closure_forces_detour_while_active():
    """环路 A-B 400 米，另有 A-E-B 共 1000 米。ab 在 [0,600) 封闭：t=0 出发绕行 5 步，t=600 后走直路 2 步。"""
    edges = {"ab": ("A", "B", 400), "ae": ("A", "E", 500), "eb": ("E", "B", 500)}
    oracle = RouteOracle(GraphNetwork(edges), 60, 12, [(0, 600, ["ab"])])
    assert oracle.travel_sec("A", "B", 0) == 300
    assert oracle.travel_sec("A", "B", 600) == 120
    cut = RouteOracle(GraphNetwork({"ab": ("A", "B", 400)}), 60, 12, [(0, 600, ["ab"])])
    assert cut.travel_sec("A", "B", 0) is None and cut.travel_sec("A", "B", 600) == 120


def test_no_double_occupancy_across_vehicles():
    """两辆车共享 B 的 5 辆盈余和 C、D 的缺口：取车合计不超过 5。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 5},
                      "C": {"cap": 20, "stock": 0, "deficit": 4}, "D": {"cap": 20, "stock": 0, "deficit": 4}})
    cs = [cursor("v1"), cursor("v2")]
    build_nearest_neighbor(p, cs)
    picked = sum(s["quantity"] for c in cs for s in c.stops if s["action"] == PICKUP)
    assert picked == 5
    assert problems(p, cs, {"B": 5}, {"C": 4, "D": 4}) == []


def test_loaded_vehicle_unloads_first():
    """重规划：车上已有 6 辆，C 缺 4。先给 C 送 4，剩 2 辆卸到最近有空位的站（unload）。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 20},
                      "C": {"cap": 20, "stock": 0, "deficit": 4}, "D": {"cap": 20, "stock": 0}})
    c = cursor(at="B", load=6)
    build_nearest_neighbor(p, [c])
    assert [(s["station_id"], s["action"], s["quantity"], s["reason"]) for s in c.stops][0] == \
        ("C", "dropoff", 4, "deficit")
    assert c.load == 0 and c.stops[-1]["reason"] == "unload"


# ---------------- 单段基线 ----------------

def test_pair_routes_split_by_capacity_and_earliest_vehicle():
    """配对 B→C 25 辆，容量 20：第一段 20 辆给 v1，第二段 5 辆给更早空闲的 v2。"""
    p = make_planner({"A": {"cap": 40, "stock": 0}, "B": {"cap": 40, "stock": 30, "surplus": 25},
                      "C": {"cap": 40, "stock": 0, "deficit": 25}, "D": {"cap": 40, "stock": 0}})
    v1, v2 = cursor("v1", at="B"), cursor("v2", at="A")
    build_pair_routes(p, [v1, v2], [("B", "C", 25)])
    assert [(s["station_id"], s["action"], s["quantity"]) for s in v1.stops] == [("B", "pickup", 20), ("C", "dropoff", 20)]
    assert [(s["station_id"], s["action"], s["quantity"]) for s in v2.stops] == [("B", "pickup", 5), ("C", "dropoff", 5)]
    # 每一段都是“一取一送”，段间载量回到 0
    assert v1.stops[1]["load_after"] == 0 and v2.stops[1]["load_after"] == 0
    assert problems(p, [v1, v2], {"B": 25}, {"C": 25}) == []


def test_pair_routes_stop_after_window():
    """唯一的车 t=1800 才空闲（窗口末），段无法开始，留作未分配。"""
    p = make_planner({"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10, "surplus": 5},
                      "C": {"cap": 20, "stock": 0, "deficit": 5}, "D": {"cap": 20, "stock": 0}})
    c = cursor(t=1800)
    build_pair_routes(p, [c], [("B", "C", 5)])
    assert c.stops == [] and p.book.deficit["C"] == 5


def test_nearest_neighbor_deterministic():
    spec = {"A": {"cap": 20, "stock": 10, "surplus": 3}, "B": {"cap": 20, "stock": 10, "surplus": 3},
            "C": {"cap": 20, "stock": 0, "deficit": 3}, "D": {"cap": 20, "stock": 0, "deficit": 3}}
    runs = []
    for _ in range(3):
        p = make_planner(spec)
        cs = [cursor("v1", at="B"), cursor("v2", at="C")]
        build_nearest_neighbor(p, cs)
        runs.append([p.to_route(c) for c in cs])
    assert runs[0] == runs[1] == runs[2]
