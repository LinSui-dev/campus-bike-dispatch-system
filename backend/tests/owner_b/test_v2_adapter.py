"""A v2 执行器适配：只用 A 草案格式的假视图，不导入 A 的代码。

路网 S —400m— V —400m— A，step 60，12 km/h；V 散场缺车（同 test_route_planner 的场景）。
"""
import copy

from app.dispatch.v2_adapter import (V2DispatchService, estimated_route_end, idle_vehicles,
                                     make_engine_planner, plannable_vehicles)
from contracts.python_interfaces import NetworkError

from .graph_network import GraphNetwork
from .test_route_planner import EDGES, od, params, scenario, state, station


class TimedNetwork:
    """A 的 NetworkView 形态：route(s, d, at_sec=t)。"""
    def __init__(self, graph):
        self.graph, self.calls = graph, []

    def route(self, s, d, *, at_sec=None):
        self.calls.append(at_sec)
        return self.graph.route(s, d)


def vehicle(vid, at="S", status="idle", cargo=0, route_id=None):
    return {"id": vid, "capacity": 20, "station_id": at, "status": status, "cargo": cargo, "route_id": route_id}


def view(vehicles, routes=(), claims=None, stocks=(30, 2, 10), max_dispatch=50):
    st = state([station("S", stocks[0], cap=40), station("V", stocks[1]), station("A", stocks[2], cap=40)])
    st["fleet"] = {"vehicles": vehicles, "routes": list(routes), "queue": [],
                   "planning_claims": claims or {"pickup": {}, "dropoff": {}}}
    # 散场已由 A 叠加进场景：V→A 在 [10, 20) 分钟每分钟 1 人
    sc = scenario(od("V", "A", 1, [{"start_min": 0, "end_min": 10, "multiplier": 0},
                                   {"start_min": 20, "end_min": 10**6, "multiplier": 0}]))
    return {"state": st, "scenario": sc, "params": params(max_dispatch=max_dispatch),
            "network": TimedNetwork(GraphNetwork(EDGES))}


def test_plans_match_executor_draft_format():
    plans = make_engine_planner("nearest_neighbor")(view([vehicle("t1")]))
    assert plans and set(plans[0]) == {"id", "vehicle_id", "stops"}
    stops = plans[0]["stops"]
    assert all(set(s) == {"station_id", "action", "quantity", "estimated_arrival_sec"} for s in stops)
    load = 0
    for s in stops:          # A 的校验：沿途载量 0..容量，最终卸清
        load += s["quantity"] if s["action"] == "pickup" else -s["quantity"]
        assert 0 <= load <= 20
    assert load == 0
    assert sum(s["quantity"] for s in stops if s["station_id"] == "V" and s["action"] == "dropoff") == 13


def test_busy_vehicles_skipped_and_claims_subtracted():
    """t1 忙（已承诺给 V 送 10），只给空闲的 t2 规划，且只再补 V 剩下的 3。"""
    v = view([vehicle("t1", status="loaded_travel", cargo=10, route_id="r1"), vehicle("t2")],
             claims={"pickup": {"S": 10}, "dropoff": {"V": 10}})
    plans = make_engine_planner("nearest_neighbor")(v)
    assert [p["vehicle_id"] for p in plans] == ["t2"]
    assert sum(s["quantity"] for s in plans[0]["stops"] if s["action"] == "dropoff" and s["station_id"] == "V") == 3


def test_hard_caps_and_budget():
    """S 当前只有 4 辆、另有 3 辆已被承诺：最多取 1 辆；max_dispatch=1 时整批取车总量也 ≤ 1。"""
    v = view([vehicle("t1")], claims={"pickup": {"S": 3}, "dropoff": {}}, stocks=(4, 2, 0), max_dispatch=1)
    for method in ("nearest_neighbor", "alns", "pair_min_cost_flow"):
        plans = make_engine_planner(method)(copy.deepcopy(v))
        picked = sum(s["quantity"] for p in plans for s in p["stops"] if s["action"] == "pickup")
        assert picked <= 1


def test_no_plan_when_queue_has_unassigned_route_or_method_none():
    v = view([vehicle("t1")], routes=[{"id": "r9", "vehicle_id": None, "status": "queued"}])
    assert idle_vehicles(v["state"]["fleet"]) == []
    assert make_engine_planner("nearest_neighbor")(v) == []
    assert make_engine_planner("none")(view([vehicle("t1")])) == []


def test_queries_use_departure_time_and_deterministic():
    v = view([vehicle("t1"), vehicle("t2", at="A")])
    first = make_engine_planner("alns", seed=3)(copy.deepcopy(v))
    assert make_engine_planner("alns", seed=3)(copy.deepcopy(v)) == first
    net = v["network"]
    make_engine_planner("nearest_neighbor")(v)
    # 预测用当前时刻查路（at_sec 省略 = A 的当前时刻）；路线按各段出发时刻查路
    assert None in net.calls and any(t is not None and t > 0 for t in net.calls)


def test_v2_dispatch_service_skips_unreachable_od():
    """修路断开 V→X：v1 的 estimate 报错，V2DispatchService 跳过该 OD。"""
    st = state([station("V", 5), station("X", 0)])
    sc = scenario(od("V", "X", 1))
    net = GraphNetwork({"vy": ("V", "Y", 100)})
    try:
        from app.dispatch import DispatchService
        DispatchService().estimate(st, sc, params(), net)
        raised = False
    except NetworkError:
        raised = True
    assert raised
    sd = V2DispatchService().estimate(st, sc, params(), net)
    assert {r["station_id"] for r in sd["stations"]} == {"V", "X"}


# ---- 忙碌车辆排队：车辆全忙时，给“下一次检查前跑完”的车追加排队路线 ----

def busy_truck(vid="t1", *, due=240, last_eta=240, last_qty=5, status="loaded_travel"):
    """t1 已在 S 取 5 辆，正载货驶向 A 卸 5 辆（停靠点 1）。默认按计划于 240 秒到达 A。"""
    route = {"id": "r1", "vehicle_id": vid, "status": "active",
             "stops": [{"station_id": "S", "action": "pickup", "quantity": last_qty, "actual_quantity": last_qty,
                        "estimated_arrival_sec": 0, "arrival_sec": 0, "status": "completed"},
                       {"station_id": "A", "action": "dropoff", "quantity": last_qty, "actual_quantity": 0,
                        "estimated_arrival_sec": last_eta, "arrival_sec": None, "status": "travelling"}]}
    truck = vehicle(vid, at="S", status=status, cargo=last_qty, route_id="r1")
    truck.update(stop_index=1, due_sec=due)
    return truck, route


def busy_view(truck, route, *, extra=(), interval=None, queued=()):
    v = view([truck, *extra], routes=[route, *queued], claims={"pickup": {}, "dropoff": {"A": 5}})
    if interval is not None:
        v["state"]["context"] = {"check_interval_sec": interval}
    return v


def test_route_end_hand_calculation():
    """按时到达：240 + 5 辆 × 6 秒 = 270；本段晚到 100 秒（due=340）则整体顺延到 370。"""
    truck, route = busy_truck()
    assert estimated_route_end(truck, route, 0, 6) == 270
    late, route = busy_truck(due=340)
    assert estimated_route_end(late, route, 0, 6) == 370
    unloading, route = busy_truck(status="unloading")
    route["stops"][1]["arrival_sec"] = 300          # 装卸中按实际到站时刻计算延误
    assert estimated_route_end(unloading, route, 0, 6) == 330
    route["stops"][1]["estimated_arrival_sec"] = None
    assert estimated_route_end(unloading, route, 0, 6) is None


def test_busy_vehicle_finishing_before_next_check_gets_queued_route():
    """车辆全忙：t1 预计 270 秒在 A 卸完，早于下一次检查（900 秒），从 A、270 秒出发规划一条排队路线。"""
    truck, route = busy_truck()
    v = busy_view(truck, route)
    cursors = plannable_vehicles(v["state"]["fleet"], 0, 900, 6)
    assert cursors == [{"id": "t1", "capacity": 20, "station_id": "A", "available_sec": 270,
                        "load": 0, "locked_stop": None}]
    plans = make_engine_planner("nearest_neighbor")(v)
    assert [p["vehicle_id"] for p in plans] == ["t1"]          # 指定车辆，进入 A 的队列等待该车
    stops = plans[0]["stops"]
    assert stops[0]["estimated_arrival_sec"] >= 270
    load = 0
    for s in stops:
        load += s["quantity"] if s["action"] == "pickup" else -s["quantity"]
        assert 0 <= load <= 20
    assert load == 0
    assert any(s["station_id"] == "V" and s["action"] == "dropoff" for s in stops)


def test_old_behaviour_available_for_comparison():
    truck, route = busy_truck()
    assert make_engine_planner("nearest_neighbor", queue_busy=False)(busy_view(truck, route)) == []


def test_busy_vehicle_not_queued_when_finishing_after_next_check_or_blocked():
    late, route = busy_truck(last_eta=1000, due=1000)          # 1000 + 30 > 900
    assert plannable_vehicles(busy_view(late, route)["state"]["fleet"], 0, 900, 6) == []
    truck, route = busy_truck()                                 # 间隔取自 A 快照的 context：270 > 120
    assert make_engine_planner("nearest_neighbor")(busy_view(truck, route, interval=120)) == []
    blocked, route = busy_truck(status="blocked")
    assert plannable_vehicles(busy_view(blocked, route)["state"]["fleet"], 0, 900, 6) == []
    truck, route = busy_truck()                                 # 已有指定给 t1 的排队路线：不再追加
    queued = {"id": "r2", "vehicle_id": "t1", "status": "queued", "stops": []}
    assert plannable_vehicles(busy_view(truck, route, queued=[queued])["state"]["fleet"], 0, 900, 6) == []


def test_idle_and_busy_vehicles_planned_together_without_double_claims():
    """t2 空闲在 S、t1 270 秒后在 A 空闲：一起规划，取车总量不超过 S 的现有库存减承诺量。"""
    truck, route = busy_truck()
    v = busy_view(truck, route, extra=[vehicle("t2")])
    cursors = plannable_vehicles(v["state"]["fleet"], 0, 900, 6)
    assert [(c["id"], c["station_id"], c["available_sec"]) for c in cursors] == [("t1", "A", 270), ("t2", "S", 0)]
    plans = make_engine_planner("nearest_neighbor")(v)
    picked = {}
    for p in plans:
        for s in p["stops"]:
            if s["action"] == "pickup":
                picked[s["station_id"]] = picked.get(s["station_id"], 0) + s["quantity"]
    assert all(q <= {"S": 30, "V": 2, "A": 10}[sid] for sid, q in picked.items())
    assert len({p["id"] for p in plans}) == len(plans)
