"""算法对比：同一组种子下批量运行多个方案（无界面、多进程），输出均值、95% 置信区间与配对检验。

每个方案 = 基础配置 + 覆盖项（如换算法、换车队规模）。同一种子在各方案中使用相同的需求序列
（公共随机数），所以可以做配对比较：差值的配对 t 检验与 Wilcoxon 符号秩检验，Holm 校正多重比较。
"""
from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ProcessPoolExecutor, as_completed
from copy import deepcopy
from typing import Any

from app.engine.errors import DomainError
from app.experiments.inference import holm, mean_ci, paired_t, wilcoxon_signed_rank

from . import config as sim_config

METRICS = {
    "borrow_success_rate": ("借车成功率", "%", True),
    "borrow_failed": ("借车失败", "次", False),
    "shortage_station_min": ("缺车时长", "站·分钟", False),
    "full_station_min": ("满站时长", "站·分钟", False),
    "fleet_km": ("调度车行驶", "km", False),
    "picked": ("调度搬运量", "辆", False),
    "algorithm_ms": ("算法耗时", "ms", False),
}
MAX_RUNS = 400


def _merge(base: dict, patch: dict) -> dict:
    out = deepcopy(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = deepcopy(value)
    return out


def run_headless(job: dict) -> dict:
    """子进程入口：据可序列化的快照与参数重建引擎并跑完整个时长。"""
    from app.dispatch.v2_adapter import V2DispatchService
    from app.engine.campus_flow_v2 import CampusFlowEngine
    from app.network import NetworkService

    snapshot = job["snapshot"]
    network = NetworkService(deepcopy(snapshot["network"]), deepcopy(snapshot["stations"]),
                             snap_tolerance_px=job["snap_tolerance_px"])
    query = lambda s, d, *, closed_edge_ids: network.route_with_closures(s, d, frozenset(closed_edge_ids))
    planner = sim_config.build_planner(job["planner"])
    engine = CampusFlowEngine(job["run_id"], snapshot, query, V2DispatchService(),
                              options=job["options"], planner=planner)
    while engine.status == "running":
        engine.step()
    raw = engine.snapshot()
    m, fm = raw["metrics"], raw["fleet"]["metrics"]
    return {"variant": job["variant"], "seed": job["seed"], "status": raw["status"], "metrics": {
        "borrow_success_rate": m["borrow_success_rate"], "borrow_failed": m["borrow_failed"],
        "shortage_station_min": m["shortage_station_min"], "full_station_min": m["full_station_min"],
        "fleet_km": (fm["empty_distance_m"] + fm["loaded_distance_m"]) / 1000,
        "picked": fm["picked_quantity"], "algorithm_ms": m["algorithm_compute_ms"]}}


def summarize(variants: list[dict], results: list[dict]) -> dict:
    by = {(r["variant"], r["seed"]): r["metrics"] for r in results if r["status"] == "completed"}
    seeds = sorted({r["seed"] for r in results})
    table = []
    for i, v in enumerate(variants):
        row = {"index": i, "label": v["label"], "metrics": {}}
        for key in METRICS:
            values = [by[i, s][key] for s in seeds if (i, s) in by and by[i, s][key] is not None]
            row["metrics"][key] = mean_ci(values)
        table.append(row)
    comparisons = []
    for key, (_, _, higher_better) in METRICS.items():
        if key == "algorithm_ms":
            continue
        rows = []
        for i in range(1, len(variants)):
            common = [s for s in seeds if (i, s) in by and (0, s) in by
                      and by[i, s][key] is not None and by[0, s][key] is not None]
            a, b = [by[i, s][key] for s in common], [by[0, s][key] for s in common]
            if len(common) < 2:
                continue
            t, w = paired_t(a, b), wilcoxon_signed_rank(a, b)
            better = sum((x > y) if higher_better else (x < y) for x, y in zip(a, b))
            worse = sum((x < y) if higher_better else (x > y) for x, y in zip(a, b))
            rows.append({"variant": i, "label": variants[i]["label"], "n": len(common),
                         "diff": {"mean": t["mean"], "low": t["low"], "high": t["high"]},
                         "t_p": t["p"], "wilcoxon_p": w["p"],
                         "better": better, "tie": len(common) - better - worse, "worse": worse})
        if rows:
            for r, p in zip(rows, holm([r["t_p"] if r["t_p"] is not None else 1.0 for r in rows])):
                r["t_p_holm"] = p
            for r, p in zip(rows, holm([r["wilcoxon_p"] for r in rows])):
                r["wilcoxon_p_holm"] = p
        comparisons.append({"metric": key, "baseline": variants[0]["label"], "rows": rows})
    return {"table": table, "comparisons": comparisons,
            "metrics": {k: {"label": l, "unit": u, "higher_better": h} for k, (l, u, h) in METRICS.items()}}


class _Cancelled(Exception):
    pass


class CompareService:
    def __init__(self, workers: int | None = None):
        self.workers = workers or max(1, (os.cpu_count() or 2) - 1)
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.cancel_flags: dict[str, threading.Event] = {}
        self.pools: dict[str, ProcessPoolExecutor] = {}

    def start(self, manager, profile: str, body: dict) -> dict:
        """校验后立即返回；生成运行配置和批量运行都在后台线程中进行。同一时间只允许一个任务。"""
        base = sim_config.normalize(body.get("base"))
        raw_variants = body.get("variants") or []
        seeds = body.get("seeds") or []
        if not isinstance(raw_variants, list) or not 1 <= len(raw_variants) <= 8:
            raise DomainError("VALIDATION_ERROR", "方案数量须为 1–8 个", status=422)
        if (not isinstance(seeds, list) or not 1 <= len(seeds) <= 100 or len(set(seeds)) != len(seeds)
                or any(type(s) is not int or s < 0 for s in seeds)):
            raise DomainError("VALIDATION_ERROR", "种子须为 1–100 个不重复的非负整数", status=422)
        if len(raw_variants) * len(seeds) > MAX_RUNS:
            raise DomainError("VALIDATION_ERROR", f"总运行次数不能超过 {MAX_RUNS}", status=422)
        variants = []
        for i, v in enumerate(raw_variants):
            label = str(v.get("label") or f"方案{i + 1}")[:40]
            variants.append({"label": label, "config": sim_config.normalize(_merge(base, v.get("patch") or {}))})
        job_id = uuid.uuid4().hex[:12]
        record = {"id": job_id, "status": "preparing", "done": 0, "total": len(variants) * len(seeds), "failed": 0,
                  "variants": [{"label": v["label"], "config": v["config"]} for v in variants],
                  "seeds": seeds, "results": [], "summary": None, "error": None,
                  "started_at": time.time(), "run_started_at": None, "eta_sec": None, "workers": None}
        with self.lock:
            running = [j for j in self.jobs.values() if j["status"] in ("preparing", "running")]
            if running:
                raise DomainError("BUSY", "已有对比任务在运行：请等它完成或先取消", status=409,
                                  details={"job_id": running[0]["id"]})
            self.jobs[job_id] = record
            self.cancel_flags[job_id] = threading.Event()
        threading.Thread(target=self._run, args=(job_id, manager, profile, variants, seeds), daemon=True).start()
        return self.get(job_id)

    def cancel(self, job_id: str) -> dict:
        with self.lock:
            if job_id not in self.jobs:
                raise DomainError("NOT_FOUND", "对比任务不存在", status=404)
            flag = self.cancel_flags.get(job_id)
        if flag:
            flag.set()
        pool = self.pools.get(job_id)
        if pool is not None:      # 正在运行的仿真无法中途取消：直接结束工作进程
            for process in list(getattr(pool, "_processes", {}).values()):
                process.terminate()
            pool.shutdown(wait=False, cancel_futures=True)
        return self.get(job_id)

    def _run(self, job_id: str, manager, profile: str, variants: list[dict], seeds: list[int]) -> None:
        record, flag = self.jobs[job_id], self.cancel_flags[job_id]
        try:
            jobs = []
            # 按“种子 → 方案”排列：任何时候已完成的结果都是成对的，可以先看部分结论
            for seed in seeds:
                for i, v in enumerate(variants):
                    if flag.is_set():
                        raise _Cancelled()
                    run_cfg = deepcopy(v["config"])
                    run_cfg["seed"] = seed
                    with manager.lock:
                        snapshot, options = sim_config.build(manager, profile, run_cfg)
                    jobs.append({"run_id": f"cmp-{i}-{seed}", "variant": i, "seed": seed, "snapshot": snapshot,
                                 "options": options, "planner": sim_config.planner_spec(run_cfg),
                                 "snap_tolerance_px": manager.store.metadata["snap_tolerance_px"]})
            workers = min(self.workers, len(jobs))
            with self.lock:
                record.update(status="running", run_started_at=time.time(), workers=workers)
            with ProcessPoolExecutor(max_workers=workers) as pool:
                self.pools[job_id] = pool
                futures = [pool.submit(run_headless, job) for job in jobs]
                for future in as_completed(futures):
                    if flag.is_set():
                        raise _Cancelled()
                    try:
                        result = future.result()
                    except Exception as exc:          # 单次失败记录后继续
                        if flag.is_set():
                            raise _Cancelled() from exc
                        result = {"variant": None, "seed": None, "status": "failed", "error": str(exc)}
                    with self.lock:
                        record["results"].append(result)
                        record["done"] += 1
                        record["failed"] += result["status"] != "completed"
                        elapsed = time.time() - record["run_started_at"]
                        record["eta_sec"] = elapsed / record["done"] * (record["total"] - record["done"])
            summary = summarize(variants, [r for r in record["results"] if r["variant"] is not None])
            with self.lock:
                record.update(summary=summary, status="completed", eta_sec=0)
        except _Cancelled:
            with self.lock:
                record.update(status="cancelled", eta_sec=None)
        except Exception as exc:
            with self.lock:
                record.update(status="cancelled" if flag.is_set() else "failed", error=None if flag.is_set() else str(exc))
        finally:
            self.pools.pop(job_id, None)

    def get(self, job_id: str) -> dict:
        with self.lock:
            if job_id not in self.jobs:
                raise DomainError("NOT_FOUND", "对比任务不存在", status=404)
            record = deepcopy(self.jobs[job_id])
        if record["summary"] is None and record["results"]:
            # 运行中先给出已完成部分的统计（按种子成对完成，可直接比较）
            variants = [{"label": v["label"]} for v in record["variants"]]
            record["summary"] = summarize(variants, [r for r in record["results"] if r["variant"] is not None])
            record["partial"] = True
        record["results"] = sorted(record["results"], key=lambda r: (r["variant"] is None, r["variant"] or 0,
                                                                     r["seed"] or 0))
        return record

    def list(self) -> list[dict]:
        with self.lock:
            return [{k: j[k] for k in ("id", "status", "done", "total", "eta_sec")} | {"labels": [v["label"] for v in j["variants"]]}
                    for j in self.jobs.values()]
