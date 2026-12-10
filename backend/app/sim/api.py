"""新版仿真接口（/api/sim）：一个配置结构启动全天仿真，读取精简状态、站点洞察、决策记录、时间序列，以及算法对比。

交互运行复用 A 的 V2RunService（运行槽、推进线程、暂停/倍速/停止、保存），按运行注入 B 的规划器。
"""
from __future__ import annotations

import bisect
import asyncio
import time
import uuid

from fastapi import Body, Request, WebSocket, WebSocketDisconnect

from app.engine.errors import DomainError
from app.models import tables as t

from . import config as sim_config
from . import insight
from .compare import CompareService

PREFIX = "/api/sim"


class SimRuns:
    """每个交互运行的配置与决策记录（引擎本身由 V2RunService 持有）。"""

    def __init__(self):
        self.configs: dict[str, dict] = {}
        self.logs: dict[str, list] = {}
        self.risks: dict[str, list] = {}


def register(application, profile: str) -> None:
    runs = SimRuns()
    compare = CompareService()
    application.state.sim_runs, application.state.sim_compare = runs, compare

    def flow(request):
        return request.app.state.v2

    def manager(request):
        return request.app.state.manager

    def engine_of(request, run_id):
        f = flow(request)
        with f.lock:
            if run_id not in f.engines:
                raise DomainError("NOT_FOUND", "运行不存在或已重置", status=404)
            return f.engines[run_id]

    @application.get(PREFIX + "/setup")
    def setup(request: Request):
        m = manager(request)
        with m.lock:
            scenarios = [m.store.scenario(s["id"]) for s in m.store.all(t.scenarios)]
            stations = [s for s in m.store.all(t.stations) if s["active"]]
        meta = m.store.metadata
        scenarios.sort(key=lambda s: (s["id"] != "campus-class-day", s["start_minute"]))
        scenarios = sim_config.scenarios_with_weekday(scenarios)
        return {"schema": sim_config.schema(scenarios),
                "map": {k: meta[k] for k in ("width", "height", "network_version")} | {
                    "image_url": f"/assets/{profile if profile == 'campus' else 'fixtures'}/" + meta["image_file"],
                    "profile": profile},
                "roads": m.store.network,
                "stations": [{k: s[k] for k in ("id", "name", "campus", "zone", "x", "y", "capacity", "initial_stock")}
                             for s in stations],
                "current": {"run_id": flow(request).run_id}}

    # ---------------- 站点设置 ----------------

    EDITABLE = {"name", "zone", "capacity", "initial_stock", "active"}

    def stations_view(m):
        from . import weekday
        all_stations = m.store.all(t.stations)
        active = [s for s in all_stations if s["active"]]
        return {"zones": list(weekday.ZONES), "stations": all_stations,
                "summary": {"active": len(active), "bikes": sum(s["initial_stock"] for s in active),
                            "docks": sum(s["capacity"] for s in active),
                            "class_size": weekday.class_size(active),
                            "weekday_trips": round(weekday.expected_trips(active))}}

    def editable(request):
        """站点改动会影响路网与需求：仿真运行中（含已结束未重置）不允许修改。"""
        f = flow(request)
        if f.mode != "idle":
            raise DomainError("BUSY", "仿真占用中：请先在仿真页点「重置」，再修改站点", status=409)

    def checked(value: dict, allowed: set) -> dict:
        unknown = set(value) - allowed
        if unknown:
            raise DomainError("VALIDATION_ERROR", f"不能修改字段：{', '.join(sorted(unknown))}", status=422)
        from . import weekday
        if "zone" in value and value["zone"] not in weekday.ZONES:
            raise DomainError("VALIDATION_ERROR", "站点属性非法", status=422)
        return value

    @application.get(PREFIX + "/stations")
    def list_stations(request: Request):
        m = manager(request)
        with m.lock:
            return stations_view(m)

    @application.patch(PREFIX + "/stations/{station_id}")
    def patch_station(station_id: str, request: Request, value: dict = Body(...)):
        m = manager(request)
        with m.lock:
            editable(request)
            m.station_write(checked(value, EDITABLE), station_id, allow_related=True)
            return stations_view(m)

    @application.post(PREFIX + "/stations", status_code=201)
    def create_station(request: Request, value: dict = Body(...)):
        """在地图上点选位置新建站点：自动吸附到最近的道路，校区取最近已有站点的校区。"""
        m = manager(request)
        with m.lock:
            editable(request)
            body = checked(dict(value), EDITABLE | {"x", "y"})
            existing = m.store.all(t.stations)
            nearest = min(existing, key=lambda s: (s["x"] - body["x"]) ** 2 + (s["y"] - body["y"]) ** 2)
            used = {s["id"] for s in existing}
            new_id = next(f"U{i:02d}" for i in range(1, 1000) if f"U{i:02d}" not in used)
            station = {"id": new_id, "name": body.get("name") or f"新站点{new_id}", "campus": nearest["campus"],
                       "zone": body.get("zone", "教学"), "x": float(body["x"]), "y": float(body["y"]),
                       "capacity": int(body.get("capacity", 40)), "initial_stock": int(body.get("initial_stock", 0)),
                       "active": bool(body.get("active", True))}
            try:
                m.station_write(station, allow_related=True)
            except Exception as exc:
                if getattr(exc, "code", "") in ("INVALID_STATION", "UNREACHABLE"):
                    raise DomainError("INVALID_STATION", "该位置离道路太远或不连通，请点在道路上", status=422) from exc
                raise
            return stations_view(m)

    @application.delete(PREFIX + "/stations/{station_id}")
    def delete_station(station_id: str, request: Request):
        """只能删除在系统里新建的站点；原始站点请停用。"""
        m = manager(request)
        with m.lock:
            editable(request)
            if not station_id.startswith("U"):
                raise DomainError("VALIDATION_ERROR", "原始站点不能删除，可以停用", status=422)
            remaining = [s for s in m.store.all(t.stations) if s["id"] != station_id]
            m.network(remaining)
            m.store.delete_station(station_id, True)
            return stations_view(m)

    @application.post(PREFIX + "/runs", status_code=201)
    def start(request: Request, value: dict = Body(default={})):
        cfg = sim_config.normalize(value.get("config"))
        m, f = manager(request), flow(request)
        log: list = []
        with m.lock:
            m.idle()
            with f.lock:          # 只保留当前运行在内存中：旧运行的引擎与逐步快照占用较大
                f.idle()
                for old in list(f.engines):
                    f.engines.pop(old, None)
                    f.states.pop(old, None)
                    runs.configs.pop(old, None)
                    runs.logs.pop(old, None)
                    runs.risks.pop(old, None)
            snapshot, options = sim_config.build(m, profile, cfg)
            planner = sim_config.build_planner(sim_config.planner_spec(cfg), log)
            risks: list = []
            raw = f.start(uuid.uuid4().hex, snapshot, options=options, planner=planner,
                          observer=insight.risk_observer(risks))
        runs.configs[raw["run_id"]], runs.logs[raw["run_id"]], runs.risks[raw["run_id"]] = cfg, log, risks
        return insight.public_state(raw, cfg=cfg)

    @application.get(PREFIX + "/runs/{run_id}")
    def state(run_id: str, request: Request):
        if run_id not in flow(request).engines:     # 不取引擎锁：规划进行中也要立即返回
            raise DomainError("NOT_FOUND", "运行不存在或已重置", status=404)
        # 画面当前时刻的状态（计算可能略微领先，见 V2RunService.view）
        return insight.public_state(flow(request).view(run_id), cfg=runs.configs.get(run_id))

    @application.post(PREFIX + "/runs/{run_id}/control")
    def control(run_id: str, request: Request, value: dict = Body(...)):
        action = value.get("action")
        command = {"action": action}
        if action == "speed":
            command["value"] = value.get("value")
        elif action == "reset":
            command["save"] = False
        elif action not in ("pause", "resume", "stop"):
            raise DomainError("VALIDATION_ERROR", "未知控制命令", status=422)
        f = flow(request)
        f.control(run_id, command)
        if action == "reset":
            runs.configs.pop(run_id, None)
            runs.logs.pop(run_id, None)
            return {"status": "reset"}
        return insight.public_state(f.view(run_id), cfg=runs.configs.get(run_id))

    @application.post(PREFIX + "/runs/{run_id}/step")
    def step(run_id: str, request: Request, value: dict = Body(default={})):
        """暂停时手动推进若干步（逐步观察调度决策）。"""
        steps = value.get("steps", 1)
        if type(steps) is not int or not 1 <= steps <= 600:
            raise DomainError("VALIDATION_ERROR", "步数须为 1–600", status=422)
        f = flow(request)
        engine = engine_of(request, run_id)
        with f.lock:
            if engine.status != "paused":
                raise DomainError("INVALID_STATE", "只能在暂停时单步推进", status=409)
            shown = f.display.get(run_id)
            # 有显示缓冲时，计算可能已领先画面几步：先播放已算好的帧，不够再让引擎推进
            target = (engine.now if shown is None else shown) + steps * engine.step_sec
            engine.status = "running"
            try:
                while engine.now < target and engine.status == "running":
                    f.advance()
            finally:
                if engine.status == "running":
                    engine.status = "paused"
            if shown is not None:
                f.display[run_id] = float(min(target, engine.now))
        return insight.public_state(f.view(run_id), cfg=runs.configs.get(run_id))

    @application.post(PREFIX + "/runs/{run_id}/dispatch")
    def dispatch_now(run_id: str, request: Request):
        """立即执行一次规划（不等下一个检查时刻）。"""
        f = flow(request)
        f.dispatch(run_id, "manual-" + uuid.uuid4().hex[:8])
        return state(run_id, request)

    @application.get(PREFIX + "/runs/{run_id}/stations/{station_id}")
    def station(run_id: str, station_id: str, request: Request):
        engine = engine_of(request, run_id)
        if station_id not in engine.stations:
            raise DomainError("NOT_FOUND", "站点不存在", status=404)
        with flow(request).lock:
            return insight.station_insight(engine, station_id, runs.configs[run_id])

    @application.get(PREFIX + "/runs/{run_id}/decisions")
    def decisions(run_id: str, request: Request):
        engine = engine_of(request, run_id)
        with flow(request).lock:
            checks = list(engine.auto_checks)
            log = list(runs.logs.get(run_id, []))
        return {"items": insight.decision_log(log, checks)}

    @application.get(PREFIX + "/runs/{run_id}/series")
    def series(run_id: str, request: Request):
        f = flow(request)
        with f.lock:
            if run_id not in f.states:
                raise DomainError("NOT_FOUND", "运行不存在", status=404)
            samples = list(f.states[run_id])
        return insight.series(samples)

    @application.get(PREFIX + "/driver")
    def driver(request: Request, vehicle_id: str | None = None):
        """调度员手机端：当前运行中某辆调度车的任务（不取引擎锁，规划进行中也立即返回）。"""
        f = flow(request)
        run_id = f.run_id or next(iter(f.engines), None)
        if run_id is None or run_id not in f.engines:
            return {"run": None}
        return insight.driver_view(f.view(run_id), list(runs.logs.get(run_id, [])),
                                   runs.configs.get(run_id), vehicle_id)

    @application.get(PREFIX + "/runs/{run_id}/heat")
    def heat(run_id: str, request: Request, since: int = 0, risk_since: int = 0):
        engine = engine_of(request, run_id)
        with flow(request).lock:
            return insight.heat(engine, list(runs.risks.get(run_id, [])), max(0, since), max(0, risk_since))

    @application.get(PREFIX + "/runs/{run_id}/frame")
    def frame(run_id: str, request: Request, t: int = 0):
        """时间轴回放：返回不晚于 t 的那一步的地图状态（库存、调度车位置、路线）。"""
        f = flow(request)
        with f.lock:
            if run_id not in f.states:
                raise DomainError("NOT_FOUND", "运行不存在", status=404)
            samples = f.states[run_id]
            times = [s["sim_time_sec"] for s in samples]
            i = max(0, bisect.bisect_right(times, t) - 1)
            raw = samples[i]
        return insight.public_state(raw, cfg=runs.configs.get(run_id))

    @application.post(PREFIX + "/compare", status_code=202)
    def compare_start(request: Request, value: dict = Body(...)):
        return compare.start(manager(request), profile, value)

    @application.get(PREFIX + "/compare")
    def compare_list(request: Request):
        return {"items": compare.list()}

    @application.post(PREFIX + "/compare/{job_id}/cancel")
    def compare_cancel(job_id: str, request: Request):
        return compare.cancel(job_id)

    @application.get(PREFIX + "/compare/{job_id}")
    def compare_get(job_id: str, request: Request):
        return compare.get(job_id)

    @application.websocket("/ws/sim/{run_id}")
    async def stream(run_id: str, socket: WebSocket):
        f = socket.app.state.v2
        await socket.accept()

        def read():
            if run_id not in f.engines:
                return None
            try:
                return insight.public_state(f.view(run_id), cfg=runs.configs.get(run_id))
            except DomainError:       # 运行刚被重置
                return None

        try:
            current = await asyncio.to_thread(read)
            if current is None:
                await socket.close(code=1008)
                return
            await socket.send_json(current)
            seq, last = current["seq"], time.monotonic()
            while True:
                try:
                    event = await asyncio.wait_for(socket.receive(), timeout=0.05)
                    if event["type"] == "websocket.disconnect":
                        return
                except asyncio.TimeoutError:
                    pass
                current = await asyncio.to_thread(read)
                if current is None:
                    await socket.close(code=1000)
                    return
                # 约每 0.1 秒推送一次，状态结束时立即推送
                if current["seq"] != seq and (current["status"] != "running" or time.monotonic() - last >= 0.1):
                    await socket.send_json(current)
                    seq, last = current["seq"], time.monotonic()
        except (WebSocketDisconnect, RuntimeError):
            return
