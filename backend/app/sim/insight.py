"""把引擎与算法的内部状态整理成前端可直接画的数据：精简状态、站点洞察、决策记录、时间序列。"""
from __future__ import annotations

from typing import Any

from app.dispatch.birth_death import optimal_interval, unsatisfaction
from app.dispatch.forecast import forecast

ACTIVE_ROUTE = ("active", "queued")


def public_state(raw: dict, *, cfg: dict | None = None) -> dict:
    """前端用的精简状态：不含逐条骑行记录，路线只保留进行中和排队的。"""
    fleet = raw.get("fleet") or {}
    stations = {s["id"]: s for s in raw["stations"]}
    routes = []
    for r in fleet.get("routes", []):
        if r["status"] not in ACTIVE_ROUTE:
            continue
        routes.append({"id": r["id"], "vehicle_id": r["vehicle_id"], "status": r["status"],
                       "stops": [{"station_id": s["station_id"], "action": s["action"], "quantity": s["quantity"],
                                  "actual_quantity": s["actual_quantity"], "status": s["status"],
                                  "estimated_arrival_sec": s["estimated_arrival_sec"],
                                  "not_before_sec": s.get("not_before_sec")} for s in r["stops"]]})
    vehicles = []
    now = raw.get("sim_time_sec", 0)
    f = (cfg or {}).get("fleet") or {}
    for v in fleet.get("vehicles", []):
        leg = v.get("leg")
        # 装卸进度：执行方在整批装卸完成时才更新车上数量，这里按每辆耗时给出已装/已卸几辆，便于看出车在干活
        service = None
        if v["status"] in ("loading", "unloading") and v.get("due_sec") is not None:
            per = f.get("load_sec_per_bike" if v["status"] == "loading" else "unload_sec_per_bike", 6) or 6
            target = int(v.get("service_target") or 0)
            started = v["due_sec"] - target * per
            service = {"done": max(0, min(target, int((now - started) // per))), "total": target}
        vehicles.append({"id": v["id"], "status": v["status"], "cargo": v["cargo"], "capacity": v["capacity"],
                         "service": service,
                         "station_id": v["station_id"], "position": v["position"], "route_id": v["route_id"],
                         "stop_index": v.get("stop_index", 0), "blocked_reason": v.get("blocked_reason"),
                         "leg": None if not leg else {"to_id": leg["to_id"], "polyline": leg["polyline"]}})
    m = raw["metrics"]
    fm = fleet.get("metrics") or {}
    return {
        "run_id": raw["run_id"], "seq": raw["seq"], "status": raw["status"],
        "sim_time_sec": raw["sim_time_sec"], "duration_sec": raw["duration_sec"],
        "start_minute": raw["context"]["start_minute"], "scenario_name": raw["context"]["scenario_name"],
        "current_speed": raw["context"]["current_speed"], "config": cfg,
        "stations": [{"id": s["id"], "name": s["name"], "campus": s.get("campus"), "x": s["x"], "y": s["y"],
                      "capacity": s["capacity"], "stock": s["stock"]} for s in stations.values()],
        "vehicles": vehicles, "routes": routes, "queue": len(fleet.get("queue", [])),
        "events": raw.get("events", []),
        "station_metrics": raw.get("station_metrics", {}),
        "bikes": raw["vehicles"],
        "metrics": {
            "requests": m["request_count"], "borrow_success": m["borrow_success"],
            "borrow_failed": m["borrow_failed"], "borrow_success_rate": m["borrow_success_rate"],
            "shortage_station_min": m["shortage_station_min"], "full_station_min": m["full_station_min"],
            "picked": fm.get("picked_quantity", 0), "delivered": fm.get("delivered_quantity", 0),
            "fleet_km": (fm.get("empty_distance_m", 0) + fm.get("loaded_distance_m", 0)) / 1000,
            "fleet_utilization": fm.get("fleet_utilization"), "routes_completed": fm.get("completed_routes", 0),
            "queue_wait_min": fm.get("total_queue_wait_sec", 0) / 60,
            "algorithm_ms": m.get("algorithm_compute_ms", 0),
        },
        "auto_checks": len(raw.get("auto_checks", [])),
    }


def station_insight(engine, station_id: str, cfg: dict) -> dict:
    """当前时刻某站的预测与最优库存：预测库存轨迹、不满意度曲线 F(x)、最优库存与可接受区间。"""
    view = engine.planner_input()
    state = view["state"]
    station = next(s for s in state["stations"] if s["id"] == station_id)
    params = dict(view["params"], unreachable_od="skip")
    predicted, horizon = forecast(state, view["scenario"], params, view["network"])
    fc = predicted[station_id]
    capacity, stock = int(station["capacity"]), int(station["stock"])
    curve = unsatisfaction(capacity, fc.flows)
    star, low, high = optimal_interval(curve, stock, float(cfg["dispatch"]["bd_tolerance"]))
    now = int(state["sim_time_sec"])
    metrics = state.get("station_metrics", {}).get(station_id, {})
    return {
        "station_id": station_id, "name": station["name"], "now_sec": now, "horizon_sec": horizon,
        "capacity": capacity, "stock": stock,
        "expected_borrow": fc.borrow, "expected_return": fc.returned, "expected_served": fc.served,
        "first_shortage_sec": fc.first_shortage_sec, "first_full_sec": fc.first_full_sec,
        "forecast_path": [[t, round(level, 3)] for t, level, _ in fc.path],
        "unsatisfaction": [round(v, 5) for v in curve],
        "optimal": star, "interval": [low, high], "tolerance": cfg["dispatch"]["bd_tolerance"],
        "unsatisfaction_now": curve[min(stock, capacity)], "unsatisfaction_best": curve[star],
        "borrow_failed": metrics.get("borrow_failed", 0), "shortage_min": metrics.get("shortage_sec", 0) / 60,
    }


def series(samples: list[dict]) -> dict:
    """逐步时间序列：整体指标与每站库存（用于时间轴图表和站点库存曲线）。"""
    times, rate, failed, shortage, busy, cargo = [], [], [], [], [], []
    stocks: dict[str, list[int]] = {}
    for snap in samples:
        times.append(snap["sim_time_sec"])
        m = snap["metrics"]
        rate.append(m["borrow_success_rate"])
        failed.append(m["borrow_failed"])
        shortage.append(sum(1 for s in snap["stations"] if s["stock"] == 0))
        vehicles = (snap.get("fleet") or {}).get("vehicles", [])
        busy.append(sum(1 for v in vehicles if v["status"] != "idle"))
        cargo.append(sum(v["cargo"] for v in vehicles))
        for s in snap["stations"]:
            stocks.setdefault(s["id"], []).append(s["stock"])
    return {"time_sec": times, "borrow_success_rate": rate, "borrow_failed": failed,
            "empty_stations": shortage, "busy_vehicles": busy, "fleet_cargo": cargo, "stocks": stocks}


def decision_log(log: list[dict], auto_checks: list[dict]) -> list[dict[str, Any]]:
    """每次规划的决策记录，附上执行方是否接受。"""
    results = {c["sim_time_sec"]: c for c in auto_checks}
    out = []
    for entry in log:
        check = results.get(entry["now_sec"], {})
        out.append(entry | {"accepted": "error" not in check, "error": (check.get("error") or {}).get("message")})
    return out


def risk_observer(store: list):
    """每 5 分钟记录一次规划器视角的预测风险：未来窗口内预计借不到车 / 还不进车的数量。"""
    def observe(view: dict) -> None:
        state = view["state"]
        params = dict(view["params"], unreachable_od="skip")
        predicted, horizon = forecast(state, view["scenario"], params, view["network"])
        caps = {s["id"]: int(s["capacity"]) for s in state["stations"]}
        store.append({"time_sec": int(state["sim_time_sec"]), "horizon_sec": horizon, "stations": {
            sid: {"shortage": round(max(0.0, fc.borrow - fc.served), 2),
                  "overflow": round(max(0.0, fc.max_level - caps[sid]), 2),
                  "first_shortage_sec": fc.first_shortage_sec, "first_full_sec": fc.first_full_sec}
            for sid, fc in predicted.items()}})
    return observe


def heat(engine, risks: list, since: int = 0, risk_since: int = 0) -> dict:
    """热力图数据（增量）：从第 since 步起逐步累计的逐站 [借车, 借车失败, 到站还车, 还不进]，
    以及从第 risk_since 条起的预测风险记录。"""
    rows = engine.heat_log[since:]
    return {"station_ids": engine.heat_ids, "since": since, "next": since + len(rows),
            "time_sec": [t for t, _ in rows], "counts": [c for _, c in rows],
            "risk_since": risk_since, "risk_next": len(risks), "risks": risks[risk_since:]}


EVENT_NAMES = {"event-activity-in": "体育馆活动 · 入场", "event-activity-out": "体育馆活动 · 散场",
               "event-exam-week": "考试周 · 晚间自习", "event-roadwork": "教学区道路施工"}


def _clock(start_minute: int, sec: float) -> str:
    total = int(start_minute * 60 + sec)
    return f"{total // 3600 % 24:02d}:{total // 60 % 60:02d}"


def driver_view(raw: dict, log: list[dict], cfg: dict | None, vehicle_id: str | None) -> dict:
    """调度员手机端：某辆调度车当前该做什么（去哪站、取送几辆、几点前到、为什么），以及全队概况。"""
    state = public_state(raw, cfg=cfg)
    start = state["start_minute"]
    names = {s["id"]: s["name"] for s in state["stations"]}
    vehicles = state["vehicles"]
    ids = [v["id"] for v in vehicles]
    vehicle = next((v for v in vehicles if v["id"] == vehicle_id), vehicles[0] if vehicles else None)
    # 规划记录：按提交的路线 ID 找到对应的停靠原因与截止时刻
    planned: dict[str, tuple[dict, dict]] = {}
    for entry in log:
        by_vehicle = {r["vehicle_id"]: r for r in entry["routes"]}
        for rid in entry.get("submitted_route_ids", []):
            route = by_vehicle.get(rid.rsplit("-", 1)[-1]) or next(
                (r for v, r in by_vehicle.items() if rid.endswith("-" + v)), None)
            if route:
                planned[rid] = (entry, route)

    def reason(entry: dict, stop: dict) -> str:
        st = next((s for s in entry["stations"] if s["station_id"] == stop["station_id"]), {})
        if stop["reason"] == "surplus" and st.get("overflow", 0) > 0:
            return (f"腾位：预计 {_clock(start, st['first_full_sec'])} 停满" if st.get("first_full_sec") is not None
                    else "腾位：预计停满")
        if stop["reason"] == "surplus":
            return "取车：车多，供给缺车站"
        if stop["reason"] == "deficit" and st.get("first_shortage_sec") is not None:
            return f"补车：预计 {_clock(start, st['first_shortage_sec'])} 缺车"
        return {"deficit": "补车：预计缺车", "unload": "卸空车上余车"}.get(stop["reason"], stop["reason"])

    def tasks(route: dict) -> list[dict]:
        entry, plan = planned.get(route["id"], (None, None))
        out = []
        for i, s in enumerate(route["stops"]):
            p = plan["stops"][i] if plan and i < len(plan["stops"]) else None
            out.append({"index": i, "station_id": s["station_id"], "station_name": names.get(s["station_id"], s["station_id"]),
                        "action": s["action"], "quantity": s["quantity"], "actual_quantity": s["actual_quantity"],
                        "status": s["status"], "eta_sec": s["estimated_arrival_sec"], "not_before_sec": s["not_before_sec"],
                        "deadline_sec": p.get("deadline_sec") if p else None,
                        "reason": reason(entry, p) if p else ""})
        return out

    mine = [r for r in state["routes"] if vehicle and r["vehicle_id"] == vehicle["id"]]
    active = next((r for r in mine if r["status"] == "active"), None)
    queued = [r for r in mine if r["status"] == "queued"]
    current = None
    if active and vehicle:
        current = {"id": active["id"], "stop_index": vehicle["stop_index"], "stops": tasks(active)}
    elif queued:
        current = {"id": queued[0]["id"], "stop_index": 0, "stops": tasks(queued[0]), "queued": True}
    return {
        "run": {"run_id": state["run_id"], "status": state["status"], "sim_time_sec": state["sim_time_sec"],
                "clock": _clock(start, state["sim_time_sec"]), "start_minute": start,
                "scenario_name": state["scenario_name"], "speed": state["current_speed"]},
        "vehicle_ids": ids,
        "vehicle": vehicle and (vehicle | {"station_name": names.get(vehicle["station_id"], vehicle["station_id"])}),
        "route": current,
        "queued_routes": max(0, len(queued) - (0 if active else 1)),
        "fleet": [{"id": v["id"], "status": v["status"], "cargo": v["cargo"], "capacity": v["capacity"],
                   "station_name": names.get(v["station_id"], v["station_id"])} for v in vehicles],
        "stations": [{"id": s["id"], "name": s["name"], "x": s["x"], "y": s["y"], "stock": s.get("stock", 0),
                      "capacity": s["capacity"]} for s in state["stations"] if s.get("active", True)],
        "closed_edge_ids": sorted({e for ev in state["events"] if ev["status"] == "active" for e in ev["closed_edge_ids"]}),
        "notices": [{"id": ev["id"], "name": EVENT_NAMES.get(ev["id"], ev["id"]), "status": ev["status"],
                     "time": f"{_clock(start, ev['start_sec'])}–{_clock(start, ev['end_sec'])}"}
                    for ev in state["events"] if ev["status"] != "ended"],
        "metrics": {k: state["metrics"][k] for k in ("borrow_success_rate", "borrow_failed", "picked")},
    }
