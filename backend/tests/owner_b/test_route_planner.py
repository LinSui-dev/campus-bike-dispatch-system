"""v2 入口 plan_routes：事件可见性、提前腾位 / 补车、重规划、各方法、确定性；以及预测的截止时刻。

统一：step=60，骑行与调度车都是 12 km/h（每步 200 米），装卸 30 秒/辆，预测窗口 30 分钟，安全库存 5。
路网：S —400m— V —400m— A（相邻 2 步）。
"""
import copy

import pytest

from app.dispatch import DispatchService
from app.dispatch.forecast import forecast
from app.dispatch.route_planner import effective_scenario, is_visible, visible_closures
from app.dispatch.routing import RouteOracle, check_routes

from .graph_network import GraphNetwork

service = DispatchService()
EDGES = {"sv": ("S", "V", 400), "va": ("V", "A", 400)}


def station(sid, stock, cap=20):
    return {"id": sid, "capacity": cap, "stock": stock, "reserved_inbound": 0, "active": True}


def state(stations, now=0, duration=55800):
    return {"sim_time_sec": now, "duration_sec": duration, "stations": stations,
            "rides": [], "waiting": [], "tasks": []}


def params(**kw):
    p = {"duration_min": 930, "step_sec": 60, "ride_speed_kmh": 12, "dispatch_speed_kmh": 12, "speed": 60,
         "horizon_min": 30, "safety_stock": 5, "max_dispatch": 50, "handling_sec_per_bike": 30}
    p.update(kw)
    return p


def od(o, d, rate, periods=()):
    return {"origin_id": o, "destination_id": d, "rate_per_min": rate, "periods": list(periods)}


def scenario(*ods):
    return {"id": "day", "name": "全天", "start_minute": 420, "duration_min": 930, "description": "",
            "is_preset": False, "od_demands": list(ods)}


def truck(vid="t1", at="S", t=0, load=0, cap=20, locked=None):
    return {"id": vid, "capacity": cap, "station_id": at, "available_sec": t, "load": load, "locked_stop": locked}


def dispersal_event(visibility="announced", announced=0):
    """活动散场：V→A 每分钟 1 人，[600, 1200) 秒。"""
    return {"id": "ev-out", "kind": "activity", "visibility": visibility, "announced_sec": announced,
            "start_sec": 600, "end_sec": 1200, "od_demands": [od("V", "A", 1)]}


def context(stations, events=(), fleet=None, now=0, method="nearest_neighbor", ods=()):
    return {"state": state(stations, now), "scenario": scenario(*ods), "params": params(),
            "fleet": [truck()] if fleet is None else fleet, "events": list(events), "method": method, "seed": 42}


def base_stations():
    # S 是车场附近的大站；V 是活动场馆；A 是散场去向
    return [station("S", 30, cap=40), station("V", 2), station("A", 10, cap=40)]


# ---------------- 事件可见性 ----------------

def test_visibility_rules():
    ann = {"visibility": "announced", "announced_sec": 300, "start_sec": 600}
    sud = {"visibility": "sudden", "announced_sec": None, "start_sec": 600}
    assert not is_visible(ann, 299) and is_visible(ann, 300)
    assert not is_visible(sud, 599) and is_visible(sud, 600)


def test_activity_od_only_inside_window():
    sc = effective_scenario(scenario(), [dispersal_event()], 0)
    added = sc["od_demands"][0]
    rate_at = lambda m: next((p["multiplier"] for p in added["periods"] if p["start_min"] <= m < p["end_min"]), 1)
    assert (rate_at(9.9), rate_at(10), rate_at(19.9), rate_at(20)) == (0, 1, 1, 0)


def test_closures_only_when_visible():
    ev = {"id": "c1", "kind": "road_closure", "visibility": "sudden", "announced_sec": None,
          "start_sec": 600, "end_sec": 1200, "closed_edge_ids": ["sv"]}
    assert visible_closures([ev], 0) == []
    assert visible_closures([ev], 600) == [(600, 1200, ["sv"])]


# ---------------- 预测截止时刻 ----------------

def test_first_shortage_and_full_hand_calculation():
    """V 有 2 辆，散场 V→A 每分钟 1 人从 t=600 开始：水位 600 时 1、660 时 0、720 时 -1 → 首次缺车 720。
    A 有 39 辆（容量 40），这些车骑 2 步到 A：720 到 1 辆 → 水位 40，780 到 1 辆 → 41 > 40 → 首次满站 780。"""
    st = state([station("V", 2), station("A", 39, cap=40)])
    sc = effective_scenario(scenario(), [dispersal_event()], 0)
    fc, _ = forecast(st, sc, params(), GraphNetwork({"va": ("V", "A", 400)}))
    assert fc["V"].first_shortage_sec == 720 and fc["V"].first_full_sec is None
    assert fc["A"].first_full_sec == 780 and fc["A"].first_shortage_sec is None


def test_full_day_window_crosses_period_boundary():
    """全天场景：08:00 起（相对 30 分钟）倍率 3。now=1500 秒，窗口 [1500, 3300) 跨过 1800 的边界。
    借车桶 1560..3240 共 29 个：1560..1740 4 个×1 + 1800..3240 25 个×3 = 79。"""
    st = state([station("D", 200, cap=200), station("T", 0, cap=200)], now=1500)
    sc = scenario(od("D", "T", 1, [{"start_min": 30, "end_min": 140, "multiplier": 3}]))
    fc, horizon = forecast(st, sc, params(), GraphNetwork({"dt": ("D", "T", 400)}))
    assert horizon == 1800 and fc["D"].borrow == pytest.approx(79)


# ---------------- 预告活动：提前补车 / 腾位 ----------------

def test_announced_dispersal_triggers_restock_before_shortage():
    """有预告：V 潜在借车 10，最低水位 -8，S_i=max(5, Q95(Poisson(10))-10=5)=5 → T=2+5+8=15 → 缺 13。
    车在 S：S 取 13（到 0，装 390→420 秒）→ V 送 13（到 540 ≤ 首次缺车 720，不晚到）。"""
    plan = service.plan_routes(context(base_stations(), [dispersal_event()]), GraphNetwork(EDGES))
    v = next(s for s in plan["stations"] if s["station_id"] == "V")
    assert (v["demand"], v["first_shortage_sec"]) == (13, 720)
    stops = [(s["station_id"], s["action"], s["quantity"], s["eta_sec"], s["depart_sec"], s["late_sec"])
             for s in plan["routes"][0]["stops"]]
    assert stops == [("S", "pickup", 13, 0, 420, 0), ("V", "dropoff", 13, 540, 960, 0)]


def test_sudden_event_invisible_until_it_starts():
    """突发：t=0 时不可见，V 只缺到安全库存 3 辆且没有截止时刻；t=600 生效后能看到缺口。"""
    ev = dispersal_event(visibility="sudden", announced=None)
    before = service.plan_routes(context(base_stations(), [ev]), GraphNetwork(EDGES))
    v0 = next(s for s in before["stations"] if s["station_id"] == "V")
    assert (v0["demand"], v0["first_shortage_sec"]) == (3, None)
    after = service.plan_routes(context(base_stations(), [ev], now=600), GraphNetwork(EDGES))
    v1 = next(s for s in after["stations"] if s["station_id"] == "V")
    assert v1["demand"] > 3 and v1["first_shortage_sec"] is not None


def test_announced_arrival_triggers_clearing_before_full():
    """入场：A→V 每分钟 2 人，[600, 1200)。V 有 15 辆（容量 20），预计溢出，首次满站前去 V 取车腾位，
    送到缺车的 D。"""
    edges = {"av": ("A", "V", 400), "vd": ("V", "D", 400)}
    stations = [station("A", 40, cap=60), station("V", 15), station("D", 0)]
    ev = {"id": "ev-in", "kind": "activity", "visibility": "announced", "announced_sec": 0,
          "start_sec": 600, "end_sec": 1200, "od_demands": [od("A", "V", 2)]}
    ctx = context(stations, [ev], fleet=[truck(at="D")], ods=[od("D", "A", 0.5)])
    plan = service.plan_routes(ctx, GraphNetwork(edges))
    v = next(s for s in plan["stations"] if s["station_id"] == "V")
    assert v["first_full_sec"] is not None and v["overflow"] > 0
    pick = next(s for s in plan["routes"][0]["stops"] if s["station_id"] == "V" and s["action"] == "pickup")
    assert pick["deadline_sec"] == v["first_full_sec"] and pick["late_sec"] == 0


# ---------------- 重规划与锁定 ----------------

def test_replanning_keeps_locked_stop_and_unloads_carried_bikes():
    """车正在 S 装车（锁定：S 取 6，t=360 完成），载量 6。V 缺 13：锁定的 6 辆先送到 V，
    锁定停靠点不出现在输出里；S 的盈余先扣掉锁定的 6，不会被重复计算。"""
    locked = {"station_id": "S", "action": "pickup", "quantity": 6, "eta_sec": 180}
    fleet = [truck(at="S", t=360, load=6, locked=locked)]
    plan = service.plan_routes(context(base_stations(), [dispersal_event()], fleet=fleet), GraphNetwork(EDGES))
    route = plan["routes"][0]
    assert (route["start_station_id"], route["start_sec"], route["start_load"]) == ("S", 360, 6)
    first = route["stops"][0]
    assert (first["station_id"], first["action"], first["quantity"]) == ("V", "dropoff", 6)
    assert route["end_load"] == 0
    picked_at_s = sum(s["quantity"] for s in route["stops"] if s["station_id"] == "S" and s["action"] == "pickup")
    s_supply = next(s for s in plan["stations"] if s["station_id"] == "S")["supply"]
    assert picked_at_s + 6 <= s_supply


# ---------------- 方法、可行性、确定性 ----------------

@pytest.mark.parametrize("method", ["pair_greedy", "pair_min_cost_flow", "nearest_neighbor"])
def test_every_method_feasible(method):
    fleet = [truck("t1", at="S"), truck("t2", at="A")]
    ctx = context(base_stations(), [dispersal_event()], fleet=fleet, method=method)
    plan = service.plan_routes(ctx, GraphNetwork(EDGES))
    oracle = RouteOracle(GraphNetwork(EDGES), 60, 12)
    supply = {s["station_id"]: max(s["supply"], s["overflow"]) for s in plan["stations"]}
    demand = {s["station_id"]: s["demand"] for s in plan["stations"]}
    assert check_routes(plan["routes"], oracle, {}, 30, supply, demand, {"t1": 20, "t2": 20}) == []
    delivered = sum(s["quantity"] for r in plan["routes"] for s in r["stops"] if s["action"] == "dropoff")
    assert delivered == 13
    # 两辆车不能为同一个缺口重复取车、再原地卸回（曾经出现过的缺陷）
    assert all(s["reason"] != "unload" for r in plan["routes"] for s in r["stops"])


def test_none_method_has_no_stops():
    plan = service.plan_routes(context(base_stations(), [dispersal_event()], method="none"), GraphNetwork(EDGES))
    assert plan["routes"][0]["stops"] == []
    assert {"station_id": "V", "action": "dropoff", "quantity": 13} in plan["unassigned"]


def test_alns_never_worse_than_nearest_neighbor_and_reports_search():
    fleet = [truck("t1", at="S"), truck("t2", at="A")]
    nn = service.plan_routes(context(base_stations(), [dispersal_event()], fleet=fleet), GraphNetwork(EDGES))
    ctx = context(base_stations(), [dispersal_event()], fleet=fleet, method="alns")
    plan = service.plan_routes(ctx, GraphNetwork(EDGES))
    assert plan["objective"]["total"] <= nn["objective"]["total"] + 1e-9
    assert plan["search"]["baseline_cost"] == nn["objective"]["total"]
    assert plan["search"]["used"] in ("alns", "nearest_neighbor")
    assert service.plan_routes(ctx, GraphNetwork(EDGES)) == plan


def test_unknown_method():
    with pytest.raises(ValueError):
        service.plan_routes(context(base_stations(), method="magic"), GraphNetwork(EDGES))


def test_deterministic_and_input_unchanged_and_fleet_order_irrelevant():
    fleet = [truck("t2", at="A"), truck("t1", at="S")]
    ctx = context(base_stations(), [dispersal_event()], fleet=fleet)
    before = copy.deepcopy(ctx)
    first = service.plan_routes(ctx, GraphNetwork(EDGES))
    assert ctx == before
    assert service.plan_routes(ctx, GraphNetwork(EDGES)) == first
    ctx2 = copy.deepcopy(ctx)
    ctx2["fleet"].reverse()
    assert service.plan_routes(ctx2, GraphNetwork(EDGES)) == first
    assert [r["vehicle_id"] for r in first["routes"]] == ["t1", "t2"]


# ---------------- 候车装车 ----------------

def _staging_ctx(wait_min):
    """上课前到站高峰：A→V 每分钟 3 人，[600, 1200)。V 现在只有 2 辆（容量 20），预计 10 多分钟后满站。
    调度车在相邻的 D。不候车只能取到站时已有的 2 辆；候车可以等车停进来、满站前装走一车。"""
    edges = {"av": ("A", "V", 400), "vd": ("V", "D", 400)}
    stations = [station("A", 50, cap=60), station("V", 2), station("D", 0, cap=40)]
    ev = {"id": "ev-in", "kind": "activity", "visibility": "announced", "announced_sec": 0,
          "start_sec": 600, "end_sec": 1200, "od_demands": [od("A", "V", 3)]}
    ctx = context(stations, [ev], fleet=[truck(at="D")])
    ctx["params"]["staging_max_wait_min"] = wait_min
    return ctx, GraphNetwork(edges)


def _pickup_at_v(plan):
    return next((s for r in plan["routes"] for s in r["stops"]
                 if s["station_id"] == "V" and s["action"] == "pickup"), None)


@pytest.mark.parametrize("method", ["nearest_neighbor", "alns"])
def test_staging_waits_for_arrivals_and_loads_before_full(method):
    ctx, net = _staging_ctx(15)
    ctx["method"] = method
    plan = service.plan_routes(ctx, net)
    v = next(s for s in plan["stations"] if s["station_id"] == "V")
    pick = _pickup_at_v(plan)
    assert pick is not None and pick["wait_sec"] > 0
    assert pick["eta_sec"] < pick["ready_sec"] <= v["first_full_sec"]
    assert pick["quantity"] > 2 and pick["late_sec"] == 0
    assert pick["depart_sec"] > pick["ready_sec"]
    assert plan["objective"]["wait_min"] == pytest.approx(pick["wait_sec"] / 60)


def test_without_staging_only_current_stock_can_be_taken():
    ctx, net = _staging_ctx(0)
    pick = _pickup_at_v(service.plan_routes(ctx, net))
    assert pick is None or (pick["wait_sec"] == 0 and pick["quantity"] <= 2)


def test_staged_claims_are_not_planned_twice():
    ctx, net = _staging_ctx(15)
    first = _pickup_at_v(service.plan_routes(ctx, net))
    ctx["execution"] = {"claims": {"pickup": {}, "dropoff": {}, "staged_pickup": {"V": first["quantity"]}}}
    again = _pickup_at_v(service.plan_routes(ctx, net))
    assert again is None or again["quantity"] <= max(0, 32 - 20 - first["quantity"])
