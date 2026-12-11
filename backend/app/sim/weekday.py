"""按课表生成的“工作日”需求场景（合成数据，规则透明，便于在论文中说明）。

需求完全由“站点属性”推出，不写死任何站点：在系统里改站点的属性、车位数或启用新站点，需求随之变化。

1. 站点按属性分组：宿舍、教学、图书馆（自习）、食堂、体育；办公、活动等不参与日常通勤。
2. 课表与三餐（北京交通大学大节：08:00 / 10:10 / 14:00 / 16:10 / 19:00 上课）写成若干“流”：
   某时段从哪类站骑到哪类站，人数 = 系数 × 全部教学楼车位数之和（C）。
   例如上课前“宿舍 → 教学楼”系数 0.8，表示每栋教学楼这一节课到达约 0.8 × 自己的车位数。
3. 每条流有一端是“锚点”（与教学楼相关的一端）：锚点侧每个站按车位数分得人数，
   另一侧按车位数 × 校区亲和度分配（同校区 1，跨校区 0.05）。某站只能跨校区去时，人数也只按 5% 计。
4. 时段内用三角形到达曲线（上课前约 10 分钟最高），离散成 5 分钟一段的需求率。
5. 除了上下课和饭点的潮汐，全天还有零散出行（去图书馆、取快递、办事、运动……）：
   每小时 B 次（默认 60），任意两站之间按“属性活跃度 × 车位数”双向分配，同样有校区亲和度，
   上课时段（学生在教室）减半。保证任何时段都有人在骑车。
"""
from __future__ import annotations

from collections import defaultdict

SCENARIO_ID = "weekday"
START_MINUTE = 7 * 60
DURATION_MIN = 15 * 60 + 30          # 07:00–22:30
SLICE_MIN = 5
CROSS_CAMPUS = 0.05                  # 跨校区出行的相对意愿

DORM, TEACH, STUDY, CANTEEN, SPORTS = "dorm", "teach", "study", "canteen", "sports"
ROLE_OF_ZONE = {"宿舍": DORM, "教学": TEACH, "图书馆": STUDY, "食堂": CANTEEN, "体育": SPORTS}
ZONES = ("宿舍", "教学", "图书馆", "食堂", "体育", "活动", "办公")
DEFAULT_BACKGROUND_PER_HOUR = 60
# 零散出行中各类站点的相对活跃度（再乘车位数）
BACKGROUND_ACTIVITY = {"宿舍": 1.0, "教学": 0.8, "图书馆": 1.0, "食堂": 0.6, "体育": 0.6, "活动": 0.6, "办公": 0.5}
# 上课时段（分钟，相对 07:00）：零散出行减半
IN_CLASS = [(60, 170), (190, 300), (420, 530), (550, 660), (720, 830)]

# (开始, 结束, 起点类, 终点类, 系数 × C, 峰值位置, 锚点端)
FLOWS = [
    # 早餐与第一大节（08:00）
    ("07:00", "07:30", DORM, CANTEEN, 0.10, 0.6, "from"),
    ("07:25", "08:00", DORM, TEACH, 0.80, 0.7, "to"),
    ("07:30", "08:00", CANTEEN, TEACH, 0.10, 0.6, "to"),
    # 第二大节（10:10）换教室
    ("09:50", "10:10", TEACH, TEACH, 0.20, 0.4, "from"),
    ("09:50", "10:10", TEACH, DORM, 0.08, 0.3, "from"),
    ("09:50", "10:10", DORM, TEACH, 0.08, 0.7, "to"),
    # 午饭
    ("12:00", "12:25", TEACH, CANTEEN, 0.45, 0.3, "from"),
    ("12:00", "12:25", TEACH, DORM, 0.30, 0.3, "from"),
    ("12:20", "13:10", CANTEEN, DORM, 0.30, 0.4, "from"),
    ("12:20", "13:10", CANTEEN, STUDY, 0.12, 0.5, "to"),
    # 第三大节（14:00）
    ("13:30", "14:00", DORM, TEACH, 0.60, 0.7, "to"),
    ("13:30", "14:00", CANTEEN, TEACH, 0.05, 0.6, "to"),
    # 第四大节（16:10）换教室、去运动
    ("15:50", "16:10", TEACH, TEACH, 0.15, 0.4, "from"),
    ("15:50", "16:10", TEACH, SPORTS, 0.12, 0.4, "from"),
    ("15:50", "16:10", TEACH, DORM, 0.08, 0.3, "from"),
    # 晚饭
    ("18:00", "18:25", TEACH, CANTEEN, 0.45, 0.3, "from"),
    ("18:00", "18:25", TEACH, DORM, 0.25, 0.3, "from"),
    ("18:00", "18:25", SPORTS, CANTEEN, 0.08, 0.4, "from"),
    # 晚课/晚自习（19:00）
    ("18:25", "19:00", CANTEEN, STUDY, 0.25, 0.6, "to"),
    ("18:25", "19:00", CANTEEN, DORM, 0.25, 0.4, "from"),
    ("18:25", "19:00", DORM, TEACH, 0.20, 0.7, "to"),
    # 晚课下课与自习结束
    ("20:50", "21:05", TEACH, DORM, 0.12, 0.3, "from"),
    ("21:45", "22:20", STUDY, DORM, 0.25, 0.4, "from"),
    ("21:45", "22:20", TEACH, DORM, 0.30, 0.4, "from"),
]


def _minute(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m) - START_MINUTE


def _profile(start: int, end: int, peak: float) -> list[tuple[int, int, float]]:
    """把 [start, end) 切成 5 分钟一段，按三角形曲线给出每段占总量的比例。"""
    cuts = list(range(start, end, SLICE_MIN)) + [end]
    apex = start + peak * (end - start)
    weights = []
    for a, b in zip(cuts, cuts[1:]):
        mid = (a + b) / 2
        side = (mid - start) / max(apex - start, 1e-9) if mid <= apex else (end - mid) / max(end - apex, 1e-9)
        weights.append(max(side, 0.05) * (b - a))
    total = sum(weights)
    return [(a, b, w / total) for (a, b), w in zip(zip(cuts, cuts[1:]), weights)]


def groups(stations: list[dict]) -> dict[str, list[dict]]:
    """按属性分组（只含启用站点）。没有图书馆时，自习去处为教学楼。"""
    out: dict[str, list[dict]] = defaultdict(list)
    for s in stations:
        role = ROLE_OF_ZONE.get(s.get("zone"))
        if role and s.get("active", True):
            out[role].append(s)
    if not out[STUDY]:
        out[STUDY] = list(out[TEACH])
    return out


def class_size(stations: list[dict]) -> int:
    """C = 全部启用教学楼的车位数之和。"""
    return sum(int(s["capacity"]) for s in groups(stations)[TEACH])


def _pairs(anchors: list[dict], others: list[dict], total: float, anchor_is_origin: bool):
    """锚点按车位数分得人数；每个锚点再按“车位数 × 校区亲和度”分给另一侧。"""
    cap = sum(int(a["capacity"]) for a in anchors)
    for a in anchors:
        share = total * int(a["capacity"]) / cap
        options = [(o, int(o["capacity"]) * (1.0 if o["campus"] == a["campus"] else CROSS_CAMPUS))
                   for o in others if o["id"] != a["id"]]
        same = sum(int(o["capacity"]) for o, _ in options if o["campus"] == a["campus"])
        norm = same or sum(int(o["capacity"]) for o, _ in options)
        for o, w in options:
            if w > 0 and norm:
                yield ((a["id"], o["id"]) if anchor_is_origin else (o["id"], a["id"])), share * w / norm


def _background(stations: list[dict], per_hour: float, rates) -> None:
    """全天零散出行：总量每小时 per_hour 次，按 活跃度×车位 × 活跃度×车位 × 校区亲和度 分给各起终点。"""
    active = [s for s in stations if s.get("active", True) and s.get("zone") in BACKGROUND_ACTIVITY]
    weights = {}
    for o in active:
        for d in active:
            if o["id"] == d["id"]:
                continue
            w = (BACKGROUND_ACTIVITY[o["zone"]] * int(o["capacity"]) * BACKGROUND_ACTIVITY[d["zone"]] * int(d["capacity"])
                 * (1.0 if o["campus"] == d["campus"] else CROSS_CAMPUS))
            weights[o["id"], d["id"]] = w
    total = sum(weights.values())
    if per_hour <= 0 or total <= 0:
        return
    for minute in range(DURATION_MIN):
        level = 0.5 if any(a <= minute < b for a, b in IN_CLASS) else 1.0
        for pair, w in weights.items():
            rates[pair][minute] += per_hour / 60 * level * w / total


def od_demands(stations: list[dict], background_per_hour: float = DEFAULT_BACKGROUND_PER_HOUR) -> list[dict]:
    """生成引擎使用的 od_demands：每个起终点一条，periods 覆盖整天（无需求时段倍率为 0）。"""
    g = groups(stations)
    c = class_size(stations)
    rates: dict[tuple[str, str], dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for start, end, src, dst, factor, peak, anchor in FLOWS:
        if not g[src] or not g[dst] or c <= 0:
            continue
        a, b = _minute(start), _minute(end)
        anchors, others = (g[src], g[dst]) if anchor == "from" else (g[dst], g[src])
        for pair, trips in _pairs(anchors, others, factor * c, anchor == "from"):
            for s0, s1, part in _profile(a, b, peak):
                for minute in range(s0, s1):
                    rates[pair][minute] += trips * part / (s1 - s0)
    _background(stations, background_per_hour, rates)
    out = []
    for (o, d), per_minute in sorted(rates.items()):
        periods, minute = [], 0
        while minute < DURATION_MIN:
            value = round(per_minute.get(minute, 0.0), 6)
            end = minute + 1
            while end < DURATION_MIN and round(per_minute.get(end, 0.0), 6) == value:
                end += 1
            periods.append({"start_min": minute, "end_min": end, "multiplier": value})
            minute = end
        out.append({"origin_id": o, "destination_id": d, "rate_per_min": 1.0, "periods": periods})
    return out


def stub() -> dict:
    """存入库中的占位场景（无 OD）：让 v1 的快照校验不依赖任何具体站点。"""
    return {"id": SCENARIO_ID, "name": "工作日（按课表）", "start_minute": START_MINUTE,
            "duration_min": DURATION_MIN, "is_preset": True,
            "description": "按课表与三餐、由站点属性生成的潮汐需求", "od_demands": []}


def scenario(stations: list[dict], background_per_hour: float = DEFAULT_BACKGROUND_PER_HOUR) -> dict:
    return stub() | {"od_demands": od_demands(stations, background_per_hour)}


def expected_trips(stations: list[dict], background_per_hour: float = DEFAULT_BACKGROUND_PER_HOUR) -> float:
    return sum(p["multiplier"] * (p["end_min"] - p["start_min"])
               for od in od_demands(stations, background_per_hour) for p in od["periods"])
