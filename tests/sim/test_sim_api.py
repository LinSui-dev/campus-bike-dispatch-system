"""新版 /api/sim 接口：配置校验、全天运行、站点洞察、决策记录、时间序列与算法对比。"""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.sim import config as sim_config


@pytest.fixture()
def client(tmp_path):
    app = create_app(data_profile="campus", database_url="sqlite:///" + (tmp_path / "sim.db").as_posix(),
                     auto_advance=False)
    with TestClient(app) as c:
        c.app_ref = app
        yield c


def test_schema_lists_every_setting_with_defaults(client):
    body = client.get("/api/sim/setup").json()
    paths = {f["path"] for g in body["schema"]["groups"] for f in g["fields"]}
    assert {"demand.scale", "fleet.count", "fleet.capacity", "dispatch.method", "dispatch.target_method",
            "dispatch.check_interval_min", "events.announced", "seed"} <= paths
    scenario = next(f for g in body["schema"]["groups"] for f in g["fields"] if f["path"] == "scenario_id")
    assert [o["value"] for o in scenario["options"][:2]] == ["weekday", "campus-class-day"]
    zones = {s["id"]: s["zone"] for s in body["stations"]}
    assert zones["M06"] == "教学" and zones["M18"] == "宿舍"
    assert len(body["stations"]) == 14 and body["map"]["width"] > 0


def test_invalid_config_rejected_with_field_path():
    with pytest.raises(Exception) as exc:
        sim_config.normalize({"fleet": {"count": 99}})
    assert exc.value.details["errors"][0]["path"] == "fleet.count"
    with pytest.raises(Exception):
        sim_config.normalize({"sim": {"step_sec": 60}, "dispatch": {"check_interval_min": 1.5}})
    assert sim_config.normalize({})["dispatch"]["method"] == "alns"


def advance(client, run_id, until_sec):
    flow = client.app_ref.state.v2
    while flow.state(run_id)["sim_time_sec"] < until_sec and flow.state(run_id)["status"] == "running":
        flow.advance()


def test_full_day_run_with_insight_decisions_and_series(client):
    cfg = {"fleet": {"count": 3, "capacity": 15}, "demand": {"scale": 2.0},
           "dispatch": {"method": "alns", "target_method": "birth-death", "alns_iterations": 30}}
    start = client.post("/api/sim/runs", json={"config": cfg})
    assert start.status_code == 201, start.text
    run = start.json()
    assert len(run["vehicles"]) == 3 and run["vehicles"][0]["capacity"] == 15
    assert run["config"]["dispatch"]["method"] == "alns"
    run_id = run["run_id"]
    advance(client, run_id, 3 * 3600)

    station = client.get(f"/api/sim/runs/{run_id}/stations/M04").json()
    f = station["unsatisfaction"]
    assert len(f) == station["capacity"] + 1
    low, high = station["interval"]
    assert low <= station["optimal"] <= high and f[station["optimal"]] == min(f)
    assert station["forecast_path"][0][0] == station["now_sec"]

    decisions = client.get(f"/api/sim/runs/{run_id}/decisions").json()["items"]
    assert decisions, "三小时内应至少有一次规划"
    with_routes = [d for d in decisions if d["routes"]]
    assert with_routes and all(s["reason"] for d in with_routes for r in d["routes"] for s in r["stops"])
    searched = [d for d in decisions if d["search"]]
    assert searched and len(searched[0]["search"]["history"]) == searched[0]["search"]["iterations"]

    series = client.get(f"/api/sim/runs/{run_id}/series").json()
    assert len(series["time_sec"]) == len(series["stocks"]["M04"]) > 100

    heat = client.get(f"/api/sim/runs/{run_id}/heat").json()
    assert len(heat["time_sec"]) == len(heat["counts"]) == heat["next"] > 100
    last = heat["counts"][-1]
    assert len(last) == len(heat["station_ids"]) and sum(c[0] for c in last) > 50   # 累计借车请求
    assert all(c[1] <= c[0] for c in last)
    assert heat["risks"] and heat["risks"][1]["time_sec"] - heat["risks"][0]["time_sec"] == 300
    assert set(heat["risks"][0]["stations"]) <= set(heat["station_ids"])
    more = client.get(f"/api/sim/runs/{run_id}/heat", params={"since": heat["next"], "risk_since": heat["risk_next"]}).json()
    assert more["since"] == heat["next"] and len(more["risks"]) == more["risk_next"] - heat["risk_next"]
    t_mid = heat["time_sec"][len(heat["time_sec"]) // 2]
    frame = client.get(f"/api/sim/runs/{run_id}/frame", params={"t": t_mid + 30}).json()
    assert frame["sim_time_sec"] == t_mid and frame["stations"]

    paused = client.post(f"/api/sim/runs/{run_id}/control", json={"action": "pause"}).json()
    stepped = client.post(f"/api/sim/runs/{run_id}/step", json={"steps": 5}).json()
    assert stepped["status"] == "paused" and stepped["sim_time_sec"] == paused["sim_time_sec"] + 300
    assert client.post(f"/api/sim/runs/{run_id}/control", json={"action": "reset"}).json() == {"status": "reset"}
    assert client.get(f"/api/sim/runs/{run_id}").status_code == 404


def test_events_can_be_disabled_or_made_sudden(client):
    run = client.post("/api/sim/runs", json={"config": {"events": {"activity": False, "roadwork": True,
                                                                     "announced": False}}}).json()
    engine = client.app_ref.state.v2.engines[run["run_id"]]
    kinds = {e["kind"] for e in engine.timeline.events}
    assert kinds == {"road_closure"} and all(e["announced_sec"] is None for e in engine.timeline.events)


def test_compare_two_methods_paired_over_seeds(client):
    body = {"base": {"scenario_id": "morning", "fleet": {"count": 1}},
            "variants": [{"label": "单段配对", "patch": {"dispatch": {"method": "pair_greedy"}}},
                         {"label": "最近邻", "patch": {"dispatch": {"method": "nearest_neighbor"}}}],
            "seeds": [1, 2, 3]}
    job = client.post("/api/sim/compare", json=body)
    assert job.status_code == 202, job.text
    job_id = job.json()["id"]
    for _ in range(600):
        state = client.get(f"/api/sim/compare/{job_id}").json()
        if state["status"] not in ("preparing", "running"):
            break
        time.sleep(0.1)
    assert state["status"] == "completed" and state["done"] == 6 and state["failed"] == 0
    assert "partial" not in state and state["eta_sec"] == 0
    table = state["summary"]["table"]
    assert [r["label"] for r in table] == ["单段配对", "最近邻"]
    assert table[0]["metrics"]["borrow_success_rate"]["n"] == 3
    rate = next(c for c in state["summary"]["comparisons"] if c["metric"] == "borrow_success_rate")
    assert rate["rows"][0]["n"] == 3 and "t_p_holm" in rate["rows"][0]


def test_compare_single_job_cancel_and_restart(client):
    body = {"base": {}, "variants": [{"label": "不调度", "patch": {"dispatch": {"method": "none"}}},
                                      {"label": "ALNS", "patch": {}}], "seeds": list(range(1, 21))}
    first = client.post("/api/sim/compare", json=body)
    assert first.status_code == 202 and first.json()["status"] == "preparing"   # 立即返回，后台准备
    again = client.post("/api/sim/compare", json=body)
    assert again.status_code == 409 and again.json()["details"]["job_id"] == first.json()["id"]
    job_id = first.json()["id"]
    client.post(f"/api/sim/compare/{job_id}/cancel")
    for _ in range(200):
        state = client.get(f"/api/sim/compare/{job_id}").json()
        if state["status"] not in ("preparing", "running"):
            break
        time.sleep(0.1)
    assert state["status"] == "cancelled" and state["done"] < state["total"]
    small = dict(body, base={"scenario_id": "morning"}, seeds=[1])
    assert client.post("/api/sim/compare", json=small).status_code == 202      # 取消后可以重新开始


def test_station_settings_edit_create_delete_and_busy_guard(client):
    view = client.get("/api/sim/stations").json()
    assert view["summary"]["bikes"] == sum(s["initial_stock"] for s in view["stations"] if s["active"])
    before = view["summary"]["weekday_trips"]
    bigger = client.patch("/api/sim/stations/M06", json={"name": "测试楼", "capacity": 80}).json()
    assert next(s for s in bigger["stations"] if s["id"] == "M06")["name"] == "测试楼"
    assert bigger["summary"]["class_size"] == view["summary"]["class_size"] + 45
    assert bigger["summary"]["weekday_trips"] > before            # 教学楼车位变大，人流随之增加
    assert client.patch("/api/sim/stations/M06", json={"zone": "不存在"}).status_code == 422
    assert client.patch("/api/sim/stations/M06", json={"x": 1}).status_code == 422
    assert client.patch("/api/sim/stations/M11", json={"active": True}).status_code == 200
    m10 = next(s for s in view["stations"] if s["id"] == "M10")
    created = client.post("/api/sim/stations", json={"x": m10["x"] + 3, "y": m10["y"] + 3, "zone": "宿舍"})
    assert created.status_code == 201 and any(s["id"] == "U01" for s in created.json()["stations"])
    assert client.post("/api/sim/stations", json={"x": 1, "y": 1}).status_code == 422
    assert client.delete("/api/sim/stations/M10").status_code == 422     # 原始站点只能停用
    assert client.delete("/api/sim/stations/U01").status_code == 200
    assert client.post("/api/sim/runs", json={"config": {}}).status_code == 201
    assert client.patch("/api/sim/stations/M06", json={"capacity": 60}).status_code == 409


def test_weekday_demand_follows_station_roles_and_capacity():
    from app.sim import weekday
    stations = [
        {"id": "D1", "zone": "宿舍", "campus": "main", "capacity": 100, "active": True},
        {"id": "T1", "zone": "教学", "campus": "main", "capacity": 50, "active": True},
        {"id": "T2", "zone": "教学", "campus": "main", "capacity": 100, "active": True},
        {"id": "C1", "zone": "食堂", "campus": "main", "capacity": 40, "active": True},
        {"id": "X1", "zone": "办公", "campus": "main", "capacity": 40, "active": True},
    ]
    ods = {(o["origin_id"], o["destination_id"]): o for o in weekday.od_demands(stations, background_per_hour=0)}
    assert not any("X1" in pair for pair in ods)                       # 办公楼不参与上下课通勤

    def morning(dest):    # 07:25–08:00 宿舍 → 教学楼
        return sum(p["multiplier"] * (p["end_min"] - p["start_min"]) for p in ods["D1", dest]["periods"]
                   if 25 <= p["start_min"] < 60)
    assert morning("T2") == pytest.approx(2 * morning("T1"), rel=1e-6)   # 到达量与车位成正比
    assert morning("T1") == pytest.approx(0.8 * 50, rel=0.05)
    doubled = [s | {"capacity": s["capacity"] * 2} for s in stations]
    assert weekday.expected_trips(doubled, 0) == pytest.approx(2 * weekday.expected_trips(stations, 0), rel=1e-6)


def test_weekday_background_demand_covers_every_hour():
    from app.sim import weekday
    stations = [
        {"id": "D1", "zone": "宿舍", "campus": "main", "capacity": 100, "active": True},
        {"id": "T1", "zone": "教学", "campus": "main", "capacity": 50, "active": True},
        {"id": "X1", "zone": "办公", "campus": "main", "capacity": 40, "active": True},
    ]
    with_bg = weekday.od_demands(stations, background_per_hour=30)
    per_minute = [0.0] * weekday.DURATION_MIN
    for od in with_bg:
        for p in od["periods"]:
            for m in range(p["start_min"], p["end_min"]):
                per_minute[m] += p["multiplier"]
    hours = [sum(per_minute[h:h + 60]) for h in range(0, weekday.DURATION_MIN - 59, 60)]
    assert min(hours) >= 15 - 1e-6                     # 上课时段减半，仍每小时至少 15 次
    assert any(o["origin_id"] == "X1" for o in with_bg)   # 零散出行包括办公楼
    extra = weekday.expected_trips(stations, 30) - weekday.expected_trips(stations, 0)
    assert 30 * 15.5 * 0.5 < extra < 30 * 15.5            # 全天 15.5 小时，部分时段减半


def test_driver_view_lists_tasks_with_reasons(client):
    assert client.get("/api/sim/driver").json() == {"run": None}
    run = client.post("/api/sim/runs", json={"config": {}}).json()
    f = client.app_ref.state.v2
    engine = f.engines[run["run_id"]]
    found = None
    while engine.now < 4 * 3600 and not found:
        f.advance()
        for vid in ("调度车1", "调度车2"):
            d = client.get("/api/sim/driver", params={"vehicle_id": vid}).json()
            if d["route"] and d["route"]["stops"]:
                found = d
    assert found, "早高峰应有调度任务"
    assert found["vehicle"]["id"] in found["vehicle_ids"] and found["stations"]
    stop = found["route"]["stops"][0]
    assert stop["station_name"] and stop["action"] in ("pickup", "dropoff") and stop["quantity"] > 0
    assert all(s["reason"] for s in found["route"]["stops"])
    assert found["run"]["clock"].count(":") == 1
