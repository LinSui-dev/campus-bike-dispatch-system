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
        if state["status"] != "running":
            break
        time.sleep(0.1)
    assert state["status"] == "completed" and state["done"] == 6 and state["failed"] == 0
    table = state["summary"]["table"]
    assert [r["label"] for r in table] == ["单段配对", "最近邻"]
    assert table[0]["metrics"]["borrow_success_rate"]["n"] == 3
    rate = next(c for c in state["summary"]["comparisons"] if c["metric"] == "borrow_success_rate")
    assert rate["rows"][0]["n"] == 3 and "t_p_holm" in rate["rows"][0]
