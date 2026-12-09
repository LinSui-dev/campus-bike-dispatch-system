"""全天端到端：A 的 v2 执行器 + B 的路线规划 + D 的校园路网/全天场景。用法: python e2e_day.py <worktree> <method> <seed> [events]"""
import json, sys, time, copy
W = sys.argv[1]; sys.path[:0] = [W, W + "/backend"]
from app.engine.campus_flow_v2 import CampusFlowEngine
from app.network import NetworkService
from app.dispatch.v2_adapter import V2DispatchService as DispatchService
from app.dispatch.v2_adapter import make_engine_planner

method, seed = sys.argv[2], int(sys.argv[3]); with_events = len(sys.argv) > 4 and sys.argv[4] == "events"
alns_it = int(sys.argv[5]) if len(sys.argv) > 5 else 30
kw = dict(a.split("=") for a in sys.argv[6:])
MULT, BASE = float(kw.get("mult", 1)), float(kw.get("base", 0))
TRUCKS, INTERVAL = int(kw.get("trucks", 2)), int(kw.get("interval", 900))
WEIGHT = float(kw["w"]) if "w" in kw else None
TARGET = kw.get("target", "fluid-v2")
P = W + "/data/campus/"
load = lambda n: json.load(open(P + n, encoding="utf-8"))
stations = load("default_stations.json"); net = load("road_network.json")
scenario = next(s for s in load("scenarios.json") if s["id"] == "campus-class-day")
params = load("default_config.json")["params"] | {"duration_min": 930}
for o in scenario["od_demands"]:
    peak = max([p["multiplier"] for p in o["periods"]] + [0])
    if BASE:   # 课间基础需求：倍率为 0 的时段补为该 OD 高峰倍率 × BASE
        for p in o["periods"]:
            if p["multiplier"] == 0:
                p["multiplier"] = peak * BASE
    o["rate_per_min"] *= MULT
config = {"versions": {"contract": "1.1.0", "engine": "x", "generator": "poisson-exp-v1", "network": "campus",
                       "python": "x", "networkx": "x"},
          "network": net, "stations": stations, "scenario": scenario, "params": params, "seed": seed,
          "algorithm": "none" if method == "none" else "greedy", "dispatch_times_sec": [], "commands": [],
          "batch_request": None}
ns = NetworkService(net, stations, snap_tolerance_px=load("metadata.json").get("snap_tolerance_px", 40))
def query(a, b, *, closed_edge_ids):
    return ns.route_with_closures(a, b, frozenset(closed_edge_ids)) if closed_edge_ids else ns.route(a, b)
events = []
if with_events:
    ev = load("event-examples-draft.json")
    sec = lambda m: (m - 420) * 60
    act = ev["activity"]
    for part, ann in (("incoming", 60), ("outgoing", 60)):
        w = act[part]["window"]
        events.append({"id": f"stadium-{part}", "kind": "activity", "start_sec": sec(w[0]), "end_sec": sec(w[1]),
                       "announced_sec": max(0, sec(w[0] - ann)), "closed_edge_ids": [],
                       "demand_adjustments": [{"origin_id": o, "destination_id": d, "multiplier": 1,
                                               "add_rate_per_min": r} for o, d, r in act[part]["od"]]})
    rw = ev["roadwork"]
    events.append({"id": "roadwork", "kind": "road_closure", "start_sec": sec(rw["window"][0]),
                   "end_sec": sec(rw["window"][1]), "announced_sec": None, "demand_adjustments": [],
                   "closed_edge_ids": rw["closed_edge_ids"]})
log = []
planner = None if method == "none" else make_engine_planner(method, seed=seed, alns_max_iterations=alns_it, overflow_weight=WEIGHT, target_method=TARGET, log=log)
depots = ["M04", "E01", "M10", "E04"]
options = {"auto_dispatch": True, "check_interval_sec": INTERVAL, "events": events,
           "vehicles": [{"id": f"truck-{i+1}", "capacity": 20, "station_id": depots[i]} for i in range(TRUCKS)]}
eng = CampusFlowEngine("e2e", config, query, DispatchService(), options=options, planner=planner)
t0 = time.perf_counter(); state = eng.snapshot()
while state["status"] in ("running", "paused", "created", "ready"):
    state = eng.step()
    if state["sim_time_sec"] >= 930 * 60 and state["status"] == "running":
        break
m = state["metrics"]; f = state["fleet"]["metrics"]
errors = [c for c in state["auto_checks"] if "error" in c]
print(json.dumps({"method": method, "seed": seed, "events": with_events, "mult": MULT, "base": BASE,
                  "trucks": TRUCKS, "interval": INTERVAL, "w": WEIGHT, "target": TARGET, "status": state["status"],
                  "requests": m["request_count"], "success": m["borrow_success"], "failed": m["borrow_failed"],
                  "success_rate": round(m["borrow_success"] / max(1, m["request_count"]), 4),
                  "shortage_station_min": round(m["shortage_station_min"], 1),
                  "full_station_min": round(m["full_station_min"], 1),
                  "moved": f["delivered_quantity"], "bike_km": round(f["bike_m"] / 1000, 1),
                  "routes": f["completed_routes"], "util": round(state["fleet"]["metrics"]["fleet_utilization"] or 0, 3),
                  "checks": len(state["auto_checks"]), "unreachable": sum(v["unreachable_requests"] for v in state["station_metrics"].values()), "fail_by_station": {k: v["borrow_failed"] for k, v in state["station_metrics"].items() if v["borrow_failed"]}, "check_errors": errors[:2],
                  "wall_s": round(time.perf_counter() - t0, 1)}, ensure_ascii=False))
