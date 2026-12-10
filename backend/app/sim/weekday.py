"""按课表生成的“工作日”需求场景（合成数据，规则透明，便于在论文中说明）。

建模思路：校园骑行几乎全部由作息驱动。把站点按功能分为宿舍、教学楼、食堂、运动场，
按北京交通大学的大节课表（08:00 / 10:10 / 14:00 / 16:10 / 19:00 上课）
和三餐时间，写出每个时段“从哪类站骑到哪类站、大约多少人”。
同一类站之间按吸引权重（教学楼按教室规模、食堂按座位规模）分配；时段内用三角形
到达曲线（上课前 10 分钟左右最高）离散成 5 分钟一段的需求率。

这样得到的潮汐特征与真实校园一致：
- 上课前宿舍集中借车、教学楼集中还车：宿舍缺车、教学楼可能满站；
- 饭点教学楼 → 食堂、饭后食堂 → 宿舍/自习：食堂先满后空；
- 晚自习结束教学楼 → 宿舍。
初始库存也按“早上 7 点”的真实状态给出：车大多在宿舍，教学楼和食堂较空。
"""
from __future__ import annotations

from collections import defaultdict

SCENARIO_ID = "weekday"
START_MINUTE = 7 * 60
DURATION_MIN = 15 * 60 + 30          # 07:00–22:30
SLICE_MIN = 5

# 同类站点之间的吸引权重
DORM_MAIN = {"M04": 1.0}
DORM_EAST = {"E01": 0.5, "E03": 0.5}
TEACH_MAIN = {"M13": 0.26, "M16": 0.26, "M08": 0.17, "M10": 0.17, "M18": 0.14}
TEACH_EAST = {"E04": 1.0}
STUDY = {"M13": 0.5, "M16": 0.5}     # 思源楼：自习/图书馆
CANTEEN = {"M02": 0.6, "M21": 0.4}
SPORTS = {"M06": 0.6, "M01": 0.4}

# (开始, 结束, 起点类, 终点类, 人次, 峰值位置)；峰值位置为时段内的比例，0.5 为居中
FLOWS = [
    # 早餐与第一大节（08:00）
    ("07:00", "07:30", DORM_MAIN, CANTEEN, 15, 0.6),
    ("07:25", "08:00", DORM_MAIN, TEACH_MAIN, 60, 0.7),
    ("07:30", "08:00", CANTEEN, TEACH_MAIN, 15, 0.6),
    ("07:25", "08:00", DORM_EAST, TEACH_EAST, 65, 0.7),
    ("07:20", "07:50", DORM_EAST, TEACH_MAIN, 8, 0.6),
    # 第二大节（10:10）换教室
    ("09:50", "10:10", TEACH_MAIN, TEACH_MAIN, 30, 0.4),
    ("09:50", "10:10", TEACH_MAIN, DORM_MAIN, 12, 0.3),
    ("09:50", "10:10", DORM_MAIN, TEACH_MAIN, 12, 0.7),
    # 午饭
    ("12:00", "12:25", TEACH_MAIN, CANTEEN, 70, 0.3),
    ("12:00", "12:25", TEACH_MAIN, DORM_MAIN, 25, 0.3),
    ("12:00", "12:25", TEACH_EAST, DORM_EAST, 40, 0.3),
    ("12:20", "13:10", CANTEEN, DORM_MAIN, 45, 0.4),
    ("12:20", "13:10", CANTEEN, STUDY, 20, 0.5),
    # 第三大节（14:00）
    ("13:30", "14:00", DORM_MAIN, TEACH_MAIN, 55, 0.7),
    ("13:30", "14:00", CANTEEN, TEACH_MAIN, 8, 0.6),
    ("13:30", "14:00", DORM_EAST, TEACH_EAST, 50, 0.7),
    # 第四大节（16:10）换教室、去运动
    ("15:50", "16:10", TEACH_MAIN, TEACH_MAIN, 25, 0.4),
    ("15:50", "16:10", TEACH_MAIN, SPORTS, 20, 0.4),
    ("15:50", "16:10", TEACH_MAIN, DORM_MAIN, 12, 0.3),
    # 晚饭
    ("18:00", "18:25", TEACH_MAIN, CANTEEN, 65, 0.3),
    ("18:00", "18:25", TEACH_MAIN, DORM_MAIN, 30, 0.3),
    ("18:00", "18:25", SPORTS, CANTEEN, 15, 0.4),
    ("18:00", "18:25", TEACH_EAST, DORM_EAST, 40, 0.3),
    # 晚课/晚自习（19:00）
    ("18:25", "19:00", CANTEEN, STUDY, 35, 0.6),
    ("18:25", "19:00", CANTEEN, DORM_MAIN, 40, 0.4),
    ("18:25", "19:00", DORM_MAIN, TEACH_MAIN, 25, 0.7),
    ("18:25", "19:00", DORM_EAST, TEACH_EAST, 20, 0.7),
    # 晚课下课与自习结束
    ("20:50", "21:05", TEACH_MAIN, DORM_MAIN, 20, 0.3),
    ("21:45", "22:20", STUDY, DORM_MAIN, 50, 0.4),
    ("21:45", "22:20", TEACH_MAIN, DORM_MAIN, 35, 0.4),
    ("21:45", "22:20", TEACH_EAST, DORM_EAST, 35, 0.4),
]

# 早上 7 点的库存：宿舍接近满（前一晚骑回），教学楼、食堂偏空，思源楼有通宵自习留下的车
INITIAL_STOCK = {
    "M04": 48, "E01": 38, "E03": 38,
    "M08": 6, "M10": 6, "M13": 30, "M16": 30, "M18": 16, "E04": 8,
    "M02": 10, "M21": 8,
    "M01": 12, "M06": 20, "M20": 20,
}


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


def od_demands(stations: set[str] | None = None) -> list[dict]:
    """生成引擎使用的 od_demands：每个起终点一条，periods 覆盖整天（无需求的时段倍率为 0）。"""
    rates: dict[tuple[str, str], dict[int, float]] = defaultdict(lambda: defaultdict(float))
    for start, end, origins, destinations, trips, peak in FLOWS:
        a, b = _minute(start), _minute(end)
        pairs = [(o, d, wo * wd) for o, wo in origins.items() for d, wd in destinations.items() if o != d]
        norm = sum(w for *_, w in pairs)
        for o, d, w in pairs:
            if stations is not None and (o not in stations or d not in stations):
                continue
            for s0, s1, share in _profile(a, b, peak):
                for minute in range(s0, s1):
                    rates[o, d][minute] += trips * (w / norm) * share / (s1 - s0)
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


def scenario(stations: set[str] | None = None) -> dict:
    return {"id": SCENARIO_ID, "name": "工作日（按课表）", "start_minute": START_MINUTE,
            "duration_min": DURATION_MIN, "is_preset": True,
            "description": "按课表与三餐生成的潮汐需求；早 7 点宿舍满、教学楼空",
            "od_demands": od_demands(stations)}


def expected_trips() -> float:
    return float(sum(f[4] for f in FLOWS))
