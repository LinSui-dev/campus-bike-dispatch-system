"""统一运行配置：一个结构描述全部可调参数（分组、范围、默认值），前端按它生成配置面板。

把用户配置翻译成引擎需要的三样东西：
    snapshot  —— 冻结的运行快照（站点、路网、场景需求、参数、种子），沿用 A 的 ConfigSnapshot；
    options   —— 车队、事件、自动调度检查间隔、装卸耗时；
    planner   —— B 的多站路线规划器（按所选算法和目标库存方法构造），带决策记录。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from app.dispatch.route_planner import ROUTE_METHODS
from app.dispatch.supply_demand import TARGET_METHODS
from app.dispatch.v2_adapter import make_engine_planner
from app.engine.errors import DomainError
from app.services.v2_events import build_day_events

from . import weekday

METHOD_NAMES = {
    "none": "不调度",
    "pair_greedy": "单段配对 · 贪心",
    "pair_min_cost_flow": "单段配对 · 最小费用流",
    "nearest_neighbor": "多站路线 · 最近邻",
    "alns": "多站路线 · ALNS",
}
TARGET_NAMES = {"fluid-v2": "流体预测 + 泊松余量", "birth-death": "生灭过程最优库存"}
DEFAULT_DEPOTS = ("M01", "E01")
STEP_OPTIONS = (15, 30, 60)          # 事件按整分钟定义，步长须整除 60 秒


def _num(path, label, unit, default, lo, hi, step=1, *, integer=True, help=""):
    return {"path": path, "label": label, "unit": unit, "type": "int" if integer else "float",
            "default": default, "min": lo, "max": hi, "step": step, "help": help}


def _choice(path, label, default, options, help=""):
    return {"path": path, "label": label, "type": "choice", "default": default,
            "options": [{"value": v, "label": n} for v, n in options], "help": help}


def _bool(path, label, default, help=""):
    return {"path": path, "label": label, "type": "bool", "default": default, "help": help}


# 分组顺序即面板顺序；scenario_id 的选项在运行时按库中场景填充。
GROUPS: list[dict[str, Any]] = [
    {"id": "demand", "label": "需求", "fields": [
        _choice("scenario_id", "场景", weekday.SCENARIO_ID, [],
                "工作日（按课表）：按上下课和三餐生成潮汐需求，早 7 点车大多在宿舍；其余为原始数据"),
        _num("demand.scale", "需求强度", "×", 1.0, 0.2, 4.0, 0.1, integer=False,
             help="所有起终点的骑行需求率统一乘以该倍数"),
        _num("demand.background_per_hour", "平时零散出行", "次/小时", weekday.DEFAULT_BACKGROUND_PER_HOUR, 0, 300, 5,
             help="工作日场景：上下课和饭点之外全校每小时的零散骑行（上课时段减半），也受需求强度影响"),
        _bool("events.activity", "体育馆大型活动", True, "活动开始前大量到场、结束后集中散场"),
        _bool("events.exam_week", "考试周", False, "晚间自习需求上升（仅全天上课日）"),
        _bool("events.roadwork", "教学区道路施工", True,
              "13:00–17:00 封闭 9 号教学楼与 5 号教学楼之间的道路，骑行和调度车需绕行（跨校区道路不会封）"),
        _bool("events.announced", "事件提前公告", True,
              "开启：提前 30 分钟公告，调度可预先布局；关闭：事件发生时才可见"),
    ]},
    {"id": "fleet", "label": "调度车队", "fields": [
        _num("fleet.count", "调度车数量", "辆", 2, 1, 6),
        _num("fleet.capacity", "每车容量", "辆单车", 20, 1, 60),
        _num("fleet.speed_kmh", "行驶速度", "km/h", 10, 1, 40, 0.5, integer=False),
        _num("fleet.load_sec_per_bike", "装车耗时", "秒/辆", 6, 1, 120),
        _num("fleet.unload_sec_per_bike", "卸车耗时", "秒/辆", 6, 1, 120),
    ]},
    {"id": "dispatch", "label": "调度策略", "fields": [
        _choice("dispatch.method", "调度算法", "alns", list(METHOD_NAMES.items()),
                "单段配对：一趟一取一送；多站路线：一趟连续访问多个站"),
        _choice("dispatch.target_method", "目标库存方法", "fluid-v2", list(TARGET_NAMES.items()),
                "决定每个站“应该有几辆车”"),
        _bool("dispatch.auto", "自动调度", True, "按检查间隔自动预测并派车"),
        _num("dispatch.check_interval_min", "检查间隔", "分钟", 15, 1, 120),
        _num("dispatch.horizon_min", "预测窗口", "分钟", 30, 5, 180),
        _num("dispatch.safety_stock", "安全库存", "辆", 5, 0, 30),
        _num("dispatch.max_dispatch", "单次取车上限", "辆", 40, 1, 200,
             help="一次检查内所有调度车合计最多取多少辆"),
        _num("dispatch.staging_wait_min", "候车装车最长等待", "分钟", 15, 0, 60,
             help="预计要满的站（如上课前的教学楼），调度车可提前到站等候，等车停进来再装走；0 = 不候车"),
        _num("dispatch.alns_iterations", "ALNS 迭代次数", "次", 100, 10, 2000, 10),
        _num("dispatch.bd_tolerance", "最优区间容差", "次失败", 0.3, 0.01, 5.0, 0.05, integer=False,
             help="生灭过程：不满意度不超过最小值 + 容差的库存都算可接受"),
    ]},
    {"id": "sim", "label": "仿真", "fields": [
        _num("seed", "随机种子", "", 42, 0, 2**31 - 1),
        _choice("sim.step_sec", "仿真步长", 60, [(s, f"{s} 秒") for s in STEP_OPTIONS]),
        _num("sim.ride_speed_kmh", "骑行速度", "km/h", 12, 3, 30, 0.5, integer=False),
        _num("sim.speed", "播放倍速", "×", 60, 1, 600),
    ]},
]
FIELDS = {f["path"]: f for g in GROUPS for f in g["fields"]}


def _get(cfg: dict, path: str):
    node = cfg
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _set(cfg: dict, path: str, value) -> None:
    keys = path.split(".")
    node = cfg
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    node[keys[-1]] = value


def defaults() -> dict:
    cfg: dict = {}
    for path, field in FIELDS.items():
        _set(cfg, path, deepcopy(field["default"]))
    return cfg


def ensure_weekday(store) -> None:
    """工作日场景的 OD 运行时按站点属性生成；库里只放一个无 OD 的占位，供 v1 快照校验使用。"""
    from app.models import tables as t
    if any(s["id"] == weekday.SCENARIO_ID for s in store.all(t.scenarios)):
        return
    with store.engine.begin() as db:
        store._put_scenario(db, weekday.stub())


def scenarios_with_weekday(stored: list[dict]) -> list[dict]:
    """工作日场景排在最前，其余为库中原有场景。"""
    return [weekday.stub()] + [s for s in stored if s["id"] != weekday.SCENARIO_ID]


def schema(scenarios: list[dict]) -> dict:
    groups = deepcopy(GROUPS)
    for group in groups:
        for field in group["fields"]:
            if field["path"] == "scenario_id":
                field["options"] = [{"value": s["id"], "label": s["name"],
                                     "start_minute": s["start_minute"], "duration_min": s["duration_min"],
}
                                    for s in scenarios]
    return {"groups": groups, "defaults": defaults()}


def normalize(raw: dict | None) -> dict:
    """补全默认值并逐项校验；返回完整配置。错误统一为 422 VALIDATION_ERROR。"""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise DomainError("VALIDATION_ERROR", "配置必须为对象", status=422)
    cfg = defaults()
    errors = []
    for path, field in FIELDS.items():
        value = _get(raw, path)
        if value is None:
            continue
        kind = field["type"]
        if kind == "bool":
            ok = type(value) is bool
        elif kind == "choice":
            ok = path == "scenario_id" and isinstance(value, str) or \
                any(o["value"] == value for o in field["options"])
        else:
            ok = type(value) in (int, float) and type(value) is not bool and \
                (kind == "float" or float(value).is_integer()) and field["min"] <= value <= field["max"]
            if ok and kind == "int":
                value = int(value)
        if not ok:
            errors.append({"path": path, "message": f"{field['label']}取值非法"})
            continue
        _set(cfg, path, value)
    if (cfg["dispatch"]["check_interval_min"] * 60) % cfg["sim"]["step_sec"]:
        errors.append({"path": "dispatch.check_interval_min", "message": "检查间隔须为仿真步长的整数倍"})
    if errors:
        raise DomainError("VALIDATION_ERROR", errors[0]["message"], status=422, details={"errors": errors})
    return cfg


def vehicles(cfg: dict, station_ids: list[str]) -> list[dict]:
    depots = [s for s in DEFAULT_DEPOTS if s in station_ids] or sorted(station_ids)[:1]
    return [{"id": f"调度车{i + 1}", "capacity": cfg["fleet"]["capacity"], "station_id": depots[i % len(depots)]}
            for i in range(cfg["fleet"]["count"])]


def planner_spec(cfg: dict) -> dict:
    """可序列化的规划器参数（批量对比在子进程里据此重建规划器）。"""
    d, f = cfg["dispatch"], cfg["fleet"]
    return {"method": d["method"], "seed": cfg["seed"],
            "handling_sec_per_bike": (f["load_sec_per_bike"] + f["unload_sec_per_bike"]) / 2,
            "alns_max_iterations": d["alns_iterations"], "target_method": d["target_method"],
            "bd_tolerance": d["bd_tolerance"], "staging_wait_min": d["staging_wait_min"]}


def build_planner(spec: dict, log: list | None = None):
    if spec["method"] not in ROUTE_METHODS or spec["target_method"] not in TARGET_METHODS:
        raise DomainError("VALIDATION_ERROR", "调度算法或目标库存方法非法", status=422)
    return make_engine_planner(spec["method"], seed=spec["seed"],
                               handling_sec_per_bike=spec["handling_sec_per_bike"],
                               alns_max_iterations=spec["alns_max_iterations"],
                               target_method=spec["target_method"], bd_tolerance=spec["bd_tolerance"],
                               staging_max_wait_min=spec.get("staging_wait_min", 0), log=log)


def build(manager, profile: str, cfg: dict) -> tuple[dict, dict]:
    """返回 (snapshot, options)。manager 为 v1 RunManager（复用其站点/路网/场景快照与校验）。"""
    store = manager.store
    generated = cfg["scenario_id"] == weekday.SCENARIO_ID
    if generated:
        ensure_weekday(store)
    stored_id = cfg["scenario_id"]
    scenario = store.scenario(stored_id)
    d, s, f = cfg["dispatch"], cfg["sim"], cfg["fleet"]
    request = {"scenario_id": stored_id, "seed": cfg["seed"],
               "algorithm": "none" if d["method"] == "none" else "greedy",
               "params": {"duration_min": scenario["duration_min"], "step_sec": s["step_sec"],
                          "ride_speed_kmh": float(s["ride_speed_kmh"]), "dispatch_speed_kmh": float(f["speed_kmh"]),
                          "speed": float(s["speed"]), "horizon_min": d["horizon_min"],
                          "safety_stock": d["safety_stock"], "max_dispatch": d["max_dispatch"]}}
    snapshot, _ = manager.snapshot_config(request)
    if generated:      # 按当前启用站点的属性与车位生成需求；初始库存即站点设置里的“早 7 点库存”
        snapshot["scenario"] = weekday.scenario(snapshot["stations"], cfg["demand"]["background_per_hour"])
    scale = float(cfg["demand"]["scale"])
    for od in snapshot["scenario"]["od_demands"]:
        od["rate_per_min"] = od["rate_per_min"] * scale
    events, _ = build_day_events(store, snapshot["scenario"], profile, s["step_sec"])
    kinds = {"activity": cfg["events"]["activity"], "exam_week": cfg["events"]["exam_week"],
             "road_closure": cfg["events"]["roadwork"]}
    events = [e for e in events if kinds.get(e["kind"], False)]
    active = {st["id"] for st in snapshot["stations"]}
    for e in events:     # 停用的站点不再出现在事件需求里
        e["demand_adjustments"] = [a for a in e["demand_adjustments"]
                                   if a["origin_id"] in active and a["destination_id"] in active]
    if not cfg["events"]["announced"]:
        for e in events:
            e["announced_sec"] = None
    options = {"auto_dispatch": bool(d["auto"]) and d["method"] != "none",
               "check_interval_sec": d["check_interval_min"] * 60,
               "load_sec_per_bike": f["load_sec_per_bike"], "unload_sec_per_bike": f["unload_sec_per_bike"],
               "vehicles": vehicles(cfg, [st["id"] for st in snapshot["stations"]]),
               # 旧指标 target_deviation 每 15 分钟（一个检查间隔）算一次即可（每步都算会让整天仿真慢一倍）
               "deviation_interval_sec": 900}
    if events:
        options["events"] = events
    return snapshot, options
