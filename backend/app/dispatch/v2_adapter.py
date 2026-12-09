"""把 B 的多站路线规划接到 A 的 v2 执行器（feat/a-v2 的 CampusFlowEngine(planner=...)）。

A 调用 planner(view)，view = {state, scenario, params, network}：
    state["fleet"]      车辆（status/cargo/route_id）、路线、排队、planning_claims（已承诺未完成的取送）
    scenario            已叠加“当前可见”事件的需求（B 不再叠加事件）
    network.route(s, d, at_sec=t)  按出发时刻处理已知封路
返回 [{id, vehicle_id, stops[{station_id, action, quantity, estimated_arrival_sec}]}]。

A 的执行器按“当前库存/空位 − 已承诺”校验，并限制每批取车总量 ≤ max_dispatch，校验不过整批拒收，
所以这里打开硬上限与预算；只给空闲且没有排队路线的车规划，忙碌车辆的承诺量已从余量中扣除。
字段均为 A 的内部草案（未冻结契约），见 docs/integration/requests/B-v2预测与多站派车接口.md。
"""
from __future__ import annotations

from typing import Any, Callable

from .route_planner import ROUTE_METHODS, plan_routes
from .service import DispatchService

DEFAULT_HANDLING_SEC = 6   # 与 A 执行器默认装/卸每辆 6 秒一致


def idle_vehicles(fleet: dict[str, Any]) -> list[dict[str, Any]]:
    queued_for = {r.get("vehicle_id") for r in fleet.get("routes", []) if r.get("status") == "queued"}
    if None in queued_for:      # 有未指定车辆的排队路线：先让执行方消化，不再追加
        return []
    return [v for v in sorted(fleet.get("vehicles", []), key=lambda v: v["id"])
            if v.get("status") == "idle" and v.get("route_id") is None and v["id"] not in queued_for
            and int(v.get("cargo", 0)) == 0]


def to_engine_plans(plan: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    out = []
    for route in plan["routes"]:
        if not route["stops"] or route["end_load"] != 0 or route["start_load"] != 0:
            continue    # 执行方要求从空车出发并卸清；卸不清的路线整条不提交
        out.append({"id": f"{prefix}-{route['vehicle_id']}", "vehicle_id": route["vehicle_id"],
                    "stops": [{"station_id": s["station_id"], "action": s["action"], "quantity": s["quantity"],
                               "estimated_arrival_sec": int(s["eta_sec"])} for s in route["stops"]]})
    return out


def make_engine_planner(method: str = "nearest_neighbor", *, seed: int = 0,
                        handling_sec_per_bike: float = DEFAULT_HANDLING_SEC,
                        alns_max_iterations: int | None = None, overflow_weight: float | None = None,
                        target_method: str = "fluid-v2", bd_tolerance: float | None = None,
                        log: list | None = None) -> Callable:
    if method not in ROUTE_METHODS:
        raise ValueError(f"未知路线方法: {method}")

    def planner(view: dict[str, Any]) -> list[dict[str, Any]]:
        state, params = view["state"], dict(view["params"])
        fleet = state["fleet"]
        vehicles = idle_vehicles(fleet)
        if not vehicles or method == "none":
            return []
        now = int(state["sim_time_sec"])
        params["handling_sec_per_bike"] = handling_sec_per_bike
        params["unreachable_od"] = "skip"     # 修路可能让部分 OD 断开：执行方记失败、不取车
        params["target_method"] = target_method
        if bd_tolerance is not None:
            params["bd_tolerance"] = bd_tolerance
        if overflow_weight is not None:
            params["overflow_weight"] = overflow_weight
        if alns_max_iterations is not None:
            params["alns_max_iterations"] = alns_max_iterations
        context = {"state": state, "scenario": view["scenario"], "params": params, "events": [],
                   "method": method, "seed": seed + now,
                   "fleet": [{"id": v["id"], "capacity": int(v["capacity"]), "station_id": v["station_id"],
                              "available_sec": now, "load": 0, "locked_stop": None} for v in vehicles],
                   "execution": {"claims": fleet.get("planning_claims") or {}, "hard_caps": True,
                                 "timed_network": True, "pickup_budget": int(params["max_dispatch"])}}
        plan = plan_routes(context, view["network"])
        if log is not None:
            log.append({"now_sec": now, "objective": plan["objective"], "search": plan.get("search"),
                        "unassigned": plan["unassigned"]})
        return to_engine_plans(plan, f"b{now:06d}-{len(fleet.get('routes', []))}")

    return planner


class V2DispatchService(DispatchService):
    """v2 执行器用的 dispatcher（A 用它做每步供需采样）：修路断开的 OD 跳过而不是报错。"""

    def estimate(self, snapshot, scenario, params, network):
        return super().estimate(snapshot, scenario, dict(params, unreachable_od="skip"), network)
