"""新版仿真接口（/api/sim）：一个配置结构启动全天仿真，读取精简状态、站点洞察、决策记录、时间序列，以及算法对比。

交互运行复用 A 的 V2RunService（运行槽、推进线程、暂停/倍速/停止、保存），按运行注入 B 的规划器。
"""
from __future__ import annotations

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
                "stations": [{k: s[k] for k in ("id", "name", "campus", "x", "y", "capacity", "initial_stock")}
                             for s in stations],
                "current": {"run_id": flow(request).run_id}}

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
            snapshot, options = sim_config.build(m, profile, cfg)
            planner = sim_config.build_planner(sim_config.planner_spec(cfg), log)
            raw = f.start(uuid.uuid4().hex, snapshot, options=options, planner=planner)
        runs.configs[raw["run_id"]], runs.logs[raw["run_id"]] = cfg, log
        return insight.public_state(raw, cfg=cfg)

    @application.get(PREFIX + "/runs/{run_id}")
    def state(run_id: str, request: Request):
        engine = engine_of(request, run_id)
        with flow(request).lock:
            raw = engine.snapshot()
        return insight.public_state(raw, cfg=runs.configs.get(run_id))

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
        result = f.control(run_id, command)
        if action == "reset":
            runs.configs.pop(run_id, None)
            runs.logs.pop(run_id, None)
            return {"status": "reset"}
        return insight.public_state(result, cfg=runs.configs.get(run_id))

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
            engine.status = "running"
            try:
                for _ in range(steps):
                    f.advance()
                    if engine.status != "running":
                        break
            finally:
                if engine.status == "running":
                    engine.status = "paused"
            raw = engine.snapshot()
        return insight.public_state(raw, cfg=runs.configs.get(run_id))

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

    @application.post(PREFIX + "/compare", status_code=202)
    def compare_start(request: Request, value: dict = Body(...)):
        return compare.start(manager(request), profile, value)

    @application.get(PREFIX + "/compare")
    def compare_list(request: Request):
        return {"items": compare.list()}

    @application.get(PREFIX + "/compare/{job_id}")
    def compare_get(job_id: str, request: Request):
        return compare.get(job_id)

    @application.websocket("/ws/sim/{run_id}")
    async def stream(run_id: str, socket: WebSocket):
        f = socket.app.state.v2
        await socket.accept()

        def read():
            with f.lock:
                if run_id not in f.engines:
                    return None
                return insight.public_state(f.engines[run_id].snapshot(), cfg=runs.configs.get(run_id))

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
