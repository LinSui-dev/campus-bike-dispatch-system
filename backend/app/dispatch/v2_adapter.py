"""把 B 的多站路线规划接到 A 的 v2 执行器（feat/a-v2 的 CampusFlowEngine(planner=...)）。

A 调用 planner(view)，view = {state, scenario, params, network}：
    state["fleet"]      车辆（status/cargo/route_id）、路线、排队、planning_claims（已承诺未完成的取送）
    scenario            已叠加“当前可见”事件的需求（B 不再叠加事件）
    network.route(s, d, at_sec=t)  按出发时刻处理已知封路
返回 [{id, vehicle_id, stops[{station_id, action, quantity, estimated_arrival_sec}]}]。

A 的执行器按“当前库存/空位 − 已承诺”校验，并限制每批取车总量 ≤ max_dispatch，校验不过整批拒收，
所以这里打开硬上限与预算；忙碌车辆当前路线的承诺量已从余量中扣除。
字段均为 A 的内部草案（未冻结契约），见 docs/integration/requests/B-v2预测与多站派车接口.md。

规划哪些车（plannable_vehicles）：
    1. 空闲、无路线、无载货、没有排队路线的车：从当前站、当前时刻出发；
    2. 正在执行路线、没有排队路线、未受阻，且预计在下一次自动检查之前跑完的车：
       从当前路线最后一站、预计结束时刻出发，空车起步（A 要求每条路线卸清）。
       规划结果指定 vehicle_id 提交，进入 A 的队列，该车跑完当前路线后由 A 自动接上。
    预计在下一次检查之后才结束的车不规划，留给下一次检查用更新的状态安排，减少排队计划过时。
"""
from __future__ import annotations

from typing import Any, Callable

from .route_planner import ROUTE_METHODS, plan_routes
from .service import DispatchService

DEFAULT_HANDLING_SEC = 6   # 与 A 执行器默认装/卸每辆 6 秒一致
DEFAULT_CHECK_INTERVAL_SEC = 900   # 与 A 自动检查默认间隔一致；A 的快照在 state.context 中给出实际值
BUSY_STATUSES = ("empty_travel", "loaded_travel", "loading", "unloading")


def _queued_for(fleet: dict[str, Any]) -> set:
    return {r.get("vehicle_id") for r in fleet.get("routes", []) if r.get("status") == "queued"}


def idle_vehicles(fleet: dict[str, Any]) -> list[dict[str, Any]]:
    queued_for = _queued_for(fleet)
    if None in queued_for:      # 有未指定车辆的排队路线：先让执行方消化，不再追加
        return []
    return [v for v in sorted(fleet.get("vehicles", []), key=lambda v: v["id"])
            if v.get("status") == "idle" and v.get("route_id") is None and v["id"] not in queued_for
            and int(v.get("cargo", 0)) == 0]


def estimated_route_end(vehicle: dict[str, Any], route: dict[str, Any], now: int,
                        handling_sec_per_bike: float) -> int | None:
    """忙碌车辆跑完当前路线的预计时刻；无法估计时返回 None（该车本轮不规划）。

    以最后一站的计划到站时刻加装卸时间为基准，再加上当前停靠点已经产生的延误：
    行驶中按本段到达时刻（due_sec），装卸中按实际到站时刻（arrival_sec）与计划到站比较。
    """
    stops = route.get("stops") or []
    index = int(vehicle.get("stop_index", 0))
    if not stops or index >= len(stops):
        return None
    current, last = stops[index], stops[-1]
    if current.get("estimated_arrival_sec") is None or last.get("estimated_arrival_sec") is None:
        return None             # 手动提交的路线可能没有计划到站时刻
    status = vehicle.get("status")
    if status in ("empty_travel", "loaded_travel"):
        actual_arrival = vehicle.get("due_sec")
    else:
        actual_arrival = current.get("arrival_sec")
    if actual_arrival is None:
        actual_arrival = now
    delay = max(0, int(actual_arrival) - int(current["estimated_arrival_sec"]))
    service = int(last["quantity"]) * handling_sec_per_bike
    return int(last["estimated_arrival_sec"]) + delay + int(round(service))


def plannable_vehicles(fleet: dict[str, Any], now: int, check_interval_sec: int,
                       handling_sec_per_bike: float) -> list[dict[str, Any]]:
    """返回规划器的车辆游标：{id, capacity, station_id, available_sec, load, locked_stop}。"""
    queued_for = _queued_for(fleet)
    if None in queued_for:
        return []
    routes = {r["id"]: r for r in fleet.get("routes", [])}
    next_check = now + check_interval_sec
    cursors = []
    for v in sorted(fleet.get("vehicles", []), key=lambda v: v["id"]):
        if v["id"] in queued_for:
            continue
        if v.get("status") == "idle" and v.get("route_id") is None and int(v.get("cargo", 0)) == 0:
            cursors.append({"id": v["id"], "capacity": int(v["capacity"]), "station_id": v["station_id"],
                            "available_sec": now, "load": 0, "locked_stop": None})
            continue
        route = routes.get(v.get("route_id"))
        if v.get("status") not in BUSY_STATUSES or route is None or route.get("status") != "active":
            continue            # 受阻、终点等待或状态不明的车不追加排队路线
        end = estimated_route_end(v, route, now, handling_sec_per_bike)
        if end is None or end > next_check:
            continue
        cursors.append({"id": v["id"], "capacity": int(v["capacity"]),
                        "station_id": route["stops"][-1]["station_id"],
                        "available_sec": max(now, end), "load": 0, "locked_stop": None})
    return cursors


def _engine_stop(stop: dict[str, Any]) -> dict[str, Any]:
    out = {"station_id": stop["station_id"], "action": stop["action"], "quantity": stop["quantity"],
           "estimated_arrival_sec": int(stop["eta_sec"])}
    if stop.get("wait_sec", 0) > 0:
        out["not_before_sec"] = int(stop["ready_sec"])   # 候车装车：到站后等到此刻再装
    return out


def to_engine_plans(plan: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    out = []
    for route in plan["routes"]:
        if not route["stops"] or route["end_load"] != 0 or route["start_load"] != 0:
            continue    # 执行方要求从空车出发并卸清；卸不清的路线整条不提交
        out.append({"id": f"{prefix}-{route['vehicle_id']}", "vehicle_id": route["vehicle_id"],
                    "stops": [_engine_stop(s) for s in route["stops"]]})
    return out


def make_engine_planner(method: str = "nearest_neighbor", *, seed: int = 0,
                        handling_sec_per_bike: float = DEFAULT_HANDLING_SEC,
                        alns_max_iterations: int | None = None, overflow_weight: float | None = None,
                        target_method: str = "fluid-v2", bd_tolerance: float | None = None,
                        queue_busy: bool = True, staging_max_wait_min: float = 0,
                        log: list | None = None) -> Callable:
    """queue_busy=False 时退回“只规划空闲车”的旧行为，供对照实验使用。"""
    if method not in ROUTE_METHODS:
        raise ValueError(f"未知路线方法: {method}")

    def planner(view: dict[str, Any]) -> list[dict[str, Any]]:
        state, params = view["state"], dict(view["params"])
        fleet = state["fleet"]
        now = int(state["sim_time_sec"])
        if queue_busy:
            interval = int((state.get("context") or {}).get("check_interval_sec", DEFAULT_CHECK_INTERVAL_SEC))
            vehicles = plannable_vehicles(fleet, now, interval, handling_sec_per_bike)
        else:
            vehicles = [{"id": v["id"], "capacity": int(v["capacity"]), "station_id": v["station_id"],
                         "available_sec": now, "load": 0, "locked_stop": None} for v in idle_vehicles(fleet)]
        if not vehicles or method == "none":
            return []
        params["handling_sec_per_bike"] = handling_sec_per_bike
        params["unreachable_od"] = "skip"     # 修路可能让部分 OD 断开：执行方记失败、不取车
        params["target_method"] = target_method
        params["staging_max_wait_min"] = staging_max_wait_min
        if bd_tolerance is not None:
            params["bd_tolerance"] = bd_tolerance
        if overflow_weight is not None:
            params["overflow_weight"] = overflow_weight
        if alns_max_iterations is not None:
            params["alns_max_iterations"] = alns_max_iterations
        context = {"state": state, "scenario": view["scenario"], "params": params, "events": [],
                   "method": method, "seed": seed + now,
                   "fleet": vehicles,
                   "execution": {"claims": fleet.get("planning_claims") or {}, "hard_caps": True,
                                 "timed_network": True, "pickup_budget": int(params["max_dispatch"])}}
        plan = plan_routes(context, view["network"])
        plans = to_engine_plans(plan, f"b{now:06d}-{len(fleet.get('routes', []))}")
        if log is not None:
            # 决策记录：每辆车的路线（含停靠原因、截止时刻、预计晚到）、各站缺口/盈余、ALNS 搜索过程
            log.append({"now_sec": now, "method": method, "target_method": target_method,
                        "objective": plan["objective"], "search": plan.get("search"),
                        "unassigned": plan["unassigned"],
                        "vehicles": [{"id": v["id"], "station_id": v["station_id"],
                                      "available_sec": v["available_sec"]} for v in vehicles],
                        "routes": [r for r in plan["routes"] if r["stops"]],
                        "stations": plan["stations"],
                        "submitted_route_ids": [p["id"] for p in plans]})
        return plans

    return planner


class V2DispatchService(DispatchService):
    """v2 执行器用的 dispatcher（A 用它做每步供需采样）：修路断开的 OD 跳过而不是报错。"""

    def estimate(self, snapshot, scenario, params, network):
        return super().estimate(snapshot, scenario, dict(params, unreachable_od="skip"), network)
