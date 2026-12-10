"""v2 派车入口：DispatchContext -> RoutePlan（字段为提案，见 docs/integration/requests/B-v2预测与多站派车接口.md）。

流程：
    1. 只取可见事件：预告事件 announced_sec<=now，突发事件 start_sec<=now
    2. 活动 OD 只在活动窗口内叠加到需求上，重新用 fluid-v2 预测完整窗口（每次检查都重新预测，不累加）
    3. 每站得到缺口 / 盈余及截止时刻：首次缺车（送车截止）、首次满站（取车截止）
    4. 扣除各车锁定停靠点的数量，按 method 生成每辆车的多站路线
"""
from __future__ import annotations

import copy
import math
from typing import Any, Mapping

from contracts.python_interfaces import NetworkPort

from . import alns, strategies
from .forecast import forecast
from .routing import (Planner, RouteOracle, StationBook, VehicleCursor, build_nearest_neighbor,
                      build_pair_routes, pair_legs, plan_cost)
from .supply_demand import DEFAULT_BD_TOLERANCE, build_supply_demand

ROUTE_METHODS = ("none", "pair_greedy", "pair_min_cost_flow", "nearest_neighbor", "alns")
DEFAULT_HANDLING_SEC = 30
DEFAULT_ALNS_ITERATIONS = 100
FAR_FUTURE_MIN = 10**6


def is_visible(event: Mapping[str, Any], now_sec: int) -> bool:
    if event.get("visibility") == "announced":
        announced = event.get("announced_sec")
        return announced is not None and announced <= now_sec
    return event["start_sec"] <= now_sec


def _window_od(od: Mapping[str, Any], start_sec: int, end_sec: int) -> dict[str, Any]:
    """活动 OD 只在 [start, end) 内生效：窗口外倍率 0，窗口内保留原倍率时段（裁剪到窗口）。"""
    start_min, end_min = start_sec / 60, end_sec / 60
    periods = [{"start_min": 0, "end_min": start_min, "multiplier": 0}] if start_min > 0 else []
    for p in od.get("periods", []):
        lo, hi = max(p["start_min"], start_min), min(p["end_min"], end_min)
        if hi > lo:
            periods.append({"start_min": lo, "end_min": hi, "multiplier": p["multiplier"]})
    periods.append({"start_min": end_min, "end_min": FAR_FUTURE_MIN, "multiplier": 0})
    return {"origin_id": od["origin_id"], "destination_id": od["destination_id"],
            "rate_per_min": od["rate_per_min"], "periods": periods}


def effective_scenario(scenario: Mapping[str, Any], events: list[Mapping[str, Any]], now_sec: int) -> dict:
    if not any(e.get("kind") == "activity" and is_visible(e, now_sec) for e in events):
        return scenario        # 没有要叠加的活动：原样使用（下游 forecast 会自行复制）
    sc = copy.deepcopy(dict(scenario))
    for event in sorted(events, key=lambda e: e["id"]):
        if event.get("kind") == "activity" and is_visible(event, now_sec):
            for od in event.get("od_demands", []):
                sc["od_demands"].append(_window_od(od, event["start_sec"], event["end_sec"]))
    return sc


def visible_closures(events: list[Mapping[str, Any]], now_sec: int) -> list[tuple[int, int, list[str]]]:
    return [(e["start_sec"], e["end_sec"], list(e.get("closed_edge_ids", [])))
            for e in sorted(events, key=lambda e: e["id"])
            if e.get("kind") == "road_closure" and is_visible(e, now_sec)]


def station_outlook(state: Mapping[str, Any], scenario: Mapping[str, Any], params: Mapping[str, Any],
                    network: NetworkPort):
    """返回 (每站 outlook 行, 每站预测, 窗口秒数)。

    surplus：可取量。站点有缺口时为 0；否则取 fluid-v2 的 supply 与“预计溢出量”两者较大者
    （溢出 = 水位最高点超过容量的部分，用于给满站腾位），且不超过当前库存。
    deficit：fluid-v2 的 demand。
    """
    predicted, horizon = forecast(state, scenario, params, network)
    method = params.get("target_method", "fluid-v2")
    staging = float(params.get("staging_max_wait_min", 0)) > 0
    sd = build_supply_demand(state["stations"], predicted, int(params["safety_stock"]),
                             int(state["sim_time_sec"]), horizon, method,
                             float(params.get("bd_tolerance", DEFAULT_BD_TOLERANCE)))
    stations = {s["id"]: s for s in state["stations"] if s.get("active", True)}
    rows = {}
    for row in sd["stations"]:
        sid = row["station_id"]
        fc = predicted[sid]
        cap, stock = int(stations[sid]["capacity"]), int(stations[sid]["stock"])
        if method == "birth-death":
            # 可接受区间：高于上限的部分需要腾（计入满站目标），降到下限以内都可以给出
            overflow = row["excess"]
            if staging:   # 候车装车时，窗口内预计溢出的车也可以等它停进来再取
                overflow = max(overflow, math.ceil(fc.max_level - cap - 1e-9))
            surplus = 0 if row["demand"] > 0 else max(row["supply"], overflow if staging else 0)
        else:
            overflow = max(0, math.ceil(fc.max_level - cap - 1e-9))
            # 不候车时只能取到站时已有的车，溢出量以当前库存为限
            surplus = 0 if row["demand"] > 0 else max(row["supply"], overflow if staging else min(stock, overflow))
        demand = row["demand"]
        if overflow > 0 and fc.first_shortage_sec is None:
            # 窗口内只会被停满、不会缺车（如上课前的教学楼）：低于安全库存也不用补，车马上会停进来
            demand = 0
            surplus = max(row["supply"], overflow if staging else min(stock, overflow))
        rows[sid] = {"station_id": sid, "supply": row["supply"], "demand": demand,
                     "surplus": surplus, "deficit": demand, "overflow": overflow,
                     "target": row["target"],
                     "first_shortage_sec": fc.first_shortage_sec, "first_full_sec": fc.first_full_sec}
    return rows, predicted, horizon


def plan_routes(context: Mapping[str, Any], network: NetworkPort) -> dict[str, Any]:
    ctx = copy.deepcopy(dict(context))
    state, params = ctx["state"], ctx["params"]
    method = ctx.get("method") or params.get("route_method") or "nearest_neighbor"
    if method not in ROUTE_METHODS:
        raise ValueError(f"未知路线方法: {method}")
    now = int(state["sim_time_sec"])
    events = ctx.get("events") or []

    scenario = effective_scenario(ctx["scenario"], events, now)
    rows, predicted, horizon = station_outlook(state, scenario, params, network)
    capacity = {s["id"]: int(s["capacity"]) for s in state["stations"] if s.get("active", True)}

    book = StationBook(rows, predicted, capacity)
    if "overflow_weight" in params:
        book.overflow_weight = float(params["overflow_weight"])
    exec_opts = ctx.get("execution") or {}
    claims = exec_opts.get("claims") or {}
    staged_claims = claims.get("staged_pickup") or {}
    for sid, q in [*(claims.get("pickup") or {}).items(), *staged_claims.items()]:
        # 执行方已承诺、尚未完成的取送（含候车取车）：不再重复安排
        if sid in book.surplus:
            book.surplus[sid] = max(0, book.surplus[sid] - int(q))
    for sid, q in (claims.get("dropoff") or {}).items():
        if sid in book.deficit:
            book.deficit[sid] = max(0, book.deficit[sid] - int(q))
    if exec_opts.get("hard_caps"):
        stations = {s["id"]: s for s in state["stations"] if s.get("active", True)}
        book.hard_pickup = {sid: max(0, int(st["stock"]) - int((claims.get("pickup") or {}).get(sid, 0)))
                            for sid, st in stations.items()}
        book.hard_dropoff = {sid: max(0, int(st["capacity"]) - int(st["stock"]) - int(st.get("reserved_inbound", 0))
                                      - int((claims.get("dropoff") or {}).get(sid, 0)))
                             for sid, st in stations.items()}
    fleet = sorted(ctx.get("fleet") or [], key=lambda v: v["id"])
    for vehicle in fleet:  # 锁定停靠点由 A 执行：先从余量中扣除，避免重复占用
        locked = vehicle.get("locked_stop")
        if locked and locked["station_id"] in capacity:
            sid, q = locked["station_id"], int(locked["quantity"])
            if locked["action"] == "pickup":
                book.surplus[sid] = max(0, book.surplus[sid] - q)
            else:
                book.deficit[sid] = max(0, book.deficit[sid] - q)

    oracle = RouteOracle(network, int(params["step_sec"]), float(params["dispatch_speed_kmh"]),
                         visible_closures(events, now), timed=bool(exec_opts.get("timed_network")))
    budget = exec_opts.get("pickup_budget")
    staging = int(float(params.get("staging_max_wait_min", 0)) * 60)
    planner = Planner(oracle, book, now, now + horizon,
                      float(params.get("handling_sec_per_bike", DEFAULT_HANDLING_SEC)),
                      None if budget is None else int(budget), staging)
    cursors = [VehicleCursor(v["id"], int(v["capacity"]), v["station_id"],
                             max(now, int(v["available_sec"])), int(v["load"])) for v in fleet]

    search = None
    if method == "none":
        for cursor in cursors:
            planner.unload(cursor)
    elif method in ("nearest_neighbor", "alns"):
        template = Planner(oracle, book.clone(), planner.now, planner.window_end, planner.handling,
                           planner.pickup_budget, staging)
        templates = copy.deepcopy(cursors)
        build_nearest_neighbor(planner, cursors)
        if method == "alns":
            planner, cursors, search = _improve_with_alns(template, templates, planner, cursors,
                                                          params, int(ctx.get("seed", 0)))
    else:
        legs = _pair_legs(method, book, oracle, now, int(params["max_dispatch"]))
        build_pair_routes(planner, cursors, legs)
    book = planner.book
    routes = [planner.to_route(c) for c in cursors]

    stations_out = [{k: rows[sid][k] for k in ("station_id", "supply", "demand", "overflow",
                                               "first_shortage_sec", "first_full_sec")}
                    for sid in sorted(rows)]
    unassigned = ([{"station_id": s, "action": "dropoff", "quantity": q}
                   for s, q in sorted(book.deficit.items()) if q > 0] +
                  [{"station_id": s, "action": "pickup", "quantity": q}
                   for s, q in sorted(book.surplus.items()) if q > 0])
    result = {"estimator_version": params.get("target_method", "fluid-v2"), "method": method, "now_sec": now, "horizon_sec": horizon,
              "stations": stations_out, "routes": routes, "unassigned": unassigned,
              "objective": plan_cost(book, routes)}
    if search is not None:
        result["search"] = search
    return result


def _improve_with_alns(template, templates, nn_planner, nn_cursors, params, seed):
    """以最近邻结果为初始解做 ALNS；若最近邻自身方案目标更低则保留最近邻，保证不劣于基线。"""
    problem = alns.RoutingProblem(template, templates)
    nn_routes = [nn_planner.to_route(c) for c in nn_cursors]
    nn_cost = plan_cost(nn_planner.book, nn_routes)["total"]
    best, stats = alns.solve(problem, alns.solution_from_routes(nn_routes), seed,
                             max_iterations=int(params.get("alns_max_iterations", DEFAULT_ALNS_ITERATIONS)))
    search = {k: v for k, v in stats.items() if k != "history"}
    search["history"] = [round(v, 4) for v in stats["history"]]   # 每轮迭代后的最优目标值，用于收敛曲线
    search["baseline_cost"] = nn_cost
    if best.cost["total"] < nn_cost - 1e-9:
        planner, cursors, _ = problem.realize(best.solution)
        search["used"] = "alns"
        return planner, cursors, search
    search["used"] = "nearest_neighbor"
    return nn_planner, nn_cursors, search


def _pair_legs(method: str, book: StationBook, oracle: RouteOracle, now: int, budget: int):
    """用 v1 的配对算法（贪心 / 最小费用流）得到站间配对，再转成有序的段。"""
    supply = {s: q for s, q in sorted(book.surplus.items()) if q > 0}
    demand = {s: q for s, q in sorted(book.deficit.items()) if q > 0}
    candidates, distance = [], {}
    for s in supply:
        for d in demand:
            dist = oracle.distance(s, d, now)
            if s != d and dist is not None:
                candidates.append(strategies.Candidate(s, d, dist, [[0, 0], [0, 0]]))
                distance[s, d] = dist
    if not candidates or budget <= 0:
        return []
    if method == "pair_greedy":
        allocation = strategies.greedy_allocate(supply, demand, candidates, budget)
    else:
        allocation = strategies.min_cost_flow_allocate(supply, demand, candidates, budget)
    return pair_legs(allocation, distance)
