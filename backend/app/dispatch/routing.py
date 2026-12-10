"""v2 有限车队多站路线（B 模块内部，接口提案见 docs/integration/requests/B-v2预测与多站派车接口.md）。

组成：
    RouteOracle   按出发时刻查询站间行驶时间（考虑可见封路），带缓存
    StationBook   一次规划中所有车辆共享的盈余 / 缺口余量与预计库存，防止重复占用
    VehicleCursor 单辆车的规划游标：位置、时刻、载量，逐站追加停靠点并计算到达 / 离开
    build_pair_routes        单段基线：贪心 / 最小费用流的站间配对 → “一取一送”路线
    build_nearest_neighbor   多站基线：最近邻贪心构造
    check_routes             独立的可行性检查（测试和其他方法共用）

时间规则（待与 A 确认，见提案第 4 节）：
    行驶 = max(step, ceil(距离/速度/step)·step)；同站为 0
    装卸 = ceil(数量·handling/step)·step，数量 0 为 0
    eta = 上一站 depart + 行驶；depart = eta + 装卸
纯计算，不修改输入，结果只取决于输入（没有随机性）。
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from contracts.python_interfaces import NetworkError, NetworkPort

from .forecast import StationForecast, travel_steps_sec

EPS = 1e-9
PICKUP, DROPOFF = "pickup", "dropoff"
# 停靠原因：surplus 取盈余车，deficit 补缺口，unload 路线末尾卸空（不对应缺口）
SURPLUS, DEFICIT, UNLOAD = "surplus", "deficit", "unload"


def ceil_to_step(seconds: float, step: int) -> int:
    if seconds <= EPS:
        return 0
    return math.ceil(round(seconds / step, 9)) * step


# ---------------------------------------------------------------- 路网


class RouteOracle:
    """站间行驶时间。closures 为可见封路 [(start_sec, end_sec, edge_ids)]，按出发时刻生效。"""

    def __init__(self, network: NetworkPort, step_sec: int, speed_kmh: float,
                 closures: Iterable[tuple[int, int, Iterable[str]]] = (), timed: bool = False):
        """timed=True：network.route(s, d, at_sec=t) 自己按出发时刻处理封路（A 的 v2 路网视图），按 (s, d, t) 缓存。"""
        self.network = network
        self.timed = timed
        self.step = int(step_sec)
        self.speed_kmh = float(speed_kmh)
        self.closures = [(int(a), int(b), frozenset(edges)) for a, b, edges in closures]
        self._cache: dict[tuple[str, str, frozenset[str]], float | None] = {}

    def closed_at(self, t: int) -> frozenset[str]:
        closed: set[str] = set()
        for start, end, edges in self.closures:
            if start <= t < end:
                closed |= edges
        return frozenset(closed)

    def distance(self, source: str, destination: str, depart_sec: int) -> float | None:
        if source == destination:
            return 0.0
        closed = self.closed_at(depart_sec)
        key = (source, destination, depart_sec if self.timed else closed)
        if key not in self._cache:
            try:
                if self.timed:
                    result = self.network.route(source, destination, at_sec=depart_sec)
                elif closed:
                    result = self.network.route(source, destination, closed_edges=closed)
                else:
                    result = self.network.route(source, destination)
                self._cache[key] = float(result["distance_m"])
            except NetworkError as exc:
                if exc.code != "UNREACHABLE":
                    raise
                self._cache[key] = None
        return self._cache[key]

    def travel_sec(self, source: str, destination: str, depart_sec: int) -> int | None:
        """None 表示不可达。"""
        if source == destination:
            return 0
        distance = self.distance(source, destination, depart_sec)
        if distance is None:
            return None
        return travel_steps_sec(distance, self.speed_kmh, self.step)


# ---------------------------------------------------------------- 站点账本


class StationBook:
    """一次规划中所有车辆共享。

    surplus / deficit：还能取 / 还能送的数量（分给一辆车后立刻扣除）
    预计库存来自 fluid 推演轨迹，并叠加本次规划中已承诺的取送（commit）。
    """

    def __init__(self, rows: Mapping[str, Mapping[str, Any]], forecasts: Mapping[str, StationForecast],
                 capacity: Mapping[str, int]):
        self.forecasts = forecasts
        self.capacity = dict(capacity)
        self.surplus = {sid: int(r["surplus"]) for sid, r in rows.items()}
        self.deficit = {sid: int(r["deficit"]) for sid, r in rows.items()}
        self.first_shortage = {sid: r.get("first_shortage_sec") for sid, r in rows.items()}
        self.first_full = {sid: r.get("first_full_sec") for sid, r in rows.items()}
        self.overflow = {sid: int(r.get("overflow", 0)) for sid, r in rows.items()}
        self.overflow_weight = W_OVERFLOW   # 满站未腾每辆扣分，可由 params["overflow_weight"] 覆盖
        self._commits: dict[str, list[tuple[int, int]]] = {sid: [] for sid in rows}
        # 执行方按“当前库存/空位 − 已承诺”校验时的硬上限（None 表示不限）；commit 时同步扣减
        self.hard_pickup: dict[str, int] | None = None
        self.hard_dropoff: dict[str, int] | None = None

    def clone(self) -> "StationBook":
        """复制可变部分（余量与承诺），共享只读的预测轨迹。"""
        other = object.__new__(StationBook)
        other.forecasts = self.forecasts
        other.capacity = self.capacity
        other.surplus, other.deficit = dict(self.surplus), dict(self.deficit)
        other.first_shortage, other.first_full = self.first_shortage, self.first_full
        other.overflow = self.overflow
        other.overflow_weight = self.overflow_weight
        other._commits = {sid: list(c) for sid, c in self._commits.items()}
        other.hard_pickup = None if self.hard_pickup is None else dict(self.hard_pickup)
        other.hard_dropoff = None if self.hard_dropoff is None else dict(self.hard_dropoff)
        other._series_cache = self.__dict__.setdefault("_series_cache", {})
        return other

    def _checkpoints(self, sid: str, t: int) -> list[int]:
        times = {t} | {c for c, _ in self._commits[sid] if c >= t}
        times |= {p[0] for p in self.forecasts[sid].path if p[0] >= t}
        return sorted(times)

    def _delta_until(self, sid: str, t: int) -> int:
        return sum(d for c, d in self._commits[sid] if c <= t)

    def _series(self, sid: str):
        """(轨迹时刻, 预计库存, 预计空位)；只读，按站缓存并在副本间共享。"""
        cache = self.__dict__.setdefault("_series_cache", {})
        hit = cache.get(sid)
        if hit is None:
            path = self.forecasts[sid].path
            cap = self.capacity[sid]
            hit = ([p[0] for p in path], [p[1] for p in path], [cap - p[1] - p[2] for p in path])
            cache[sid] = hit
        return hit

    def _low(self, sid: str, t: int, values: list[float]) -> float:
        """min over c ∈ {t} ∪ 承诺时刻≥t ∪ 轨迹时刻≥t 的 values(c) + 截至 c 的承诺累计。

        与逐点计算（_checkpoints + stock_at + _delta_until）结果相同：按承诺时刻把 [t, ∞) 切成几段，
        段内承诺累计不变，只需对轨迹值切片取最小。路线搜索中每次规划要调用上百万次。"""
        times = self._series(sid)[0]
        commits = self._commits[sid]
        delta = sum(d for c, d in commits if c <= t)
        cuts = sorted({c for c, _ in commits if c > t})
        low = math.inf
        start = t
        n = len(times)
        for k in range(len(cuts) + 1):
            i = max(bisect.bisect_right(times, start) - 1, 0)
            end = bisect.bisect_left(times, cuts[k]) if k < len(cuts) else n
            seg = min(values[i:max(end, i + 1)])
            low = min(low, seg + delta)
            if k < len(cuts):
                start = cuts[k]
                delta += sum(d for c, d in commits if c == start)
        return low

    def pickup_limit(self, sid: str, t: int, hard: bool = True) -> int:
        """t 时刻最多能取几辆：之后任何时刻预计库存都不能被取成负数。
        hard=False 用于候车装车：取的是 t 时刻预计已停进来的车，不受执行方“当前库存”上限约束。"""
        fc = self.forecasts[sid]
        if fc.path:
            low = self._low(sid, t, self._series(sid)[1])
        else:
            low = min(fc.stock_at(c) + self._delta_until(sid, c) for c in self._checkpoints(sid, t))
        limit = max(0, math.floor(low + EPS))
        return limit if self.hard_pickup is None or not hard else min(limit, self.hard_pickup.get(sid, 0))

    def dropoff_limit(self, sid: str, t: int) -> int:
        """t 时刻最多能送几辆：之后任何时刻预计空位都不能被占成负数。"""
        fc = self.forecasts[sid]
        cap = self.capacity[sid]
        if fc.path:
            # 空位 = cap − 库存 − 预留 − 承诺 → 对 −承诺 取同样的分段最小
            low = self._low_free(sid, t)
        else:
            low = min(cap - fc.stock_at(c) - fc.reserved_at(c) - self._delta_until(sid, c)
                      for c in self._checkpoints(sid, t))
        limit = max(0, math.floor(low + EPS))
        return limit if self.hard_dropoff is None else min(limit, self.hard_dropoff.get(sid, 0))

    def _low_free(self, sid: str, t: int) -> float:
        times, _, free = self._series(sid)
        commits = self._commits[sid]
        delta = sum(d for c, d in commits if c <= t)
        cuts = sorted({c for c, _ in commits if c > t})
        low = math.inf
        start = t
        n = len(times)
        for k in range(len(cuts) + 1):
            i = max(bisect.bisect_right(times, start) - 1, 0)
            end = bisect.bisect_left(times, cuts[k]) if k < len(cuts) else n
            low = min(low, min(free[i:max(end, i + 1)]) - delta)
            if k < len(cuts):
                start = cuts[k]
                delta += sum(d for c, d in commits if c == start)
        return low

    def commit(self, sid: str, t: int, delta: int, staged: bool = False) -> None:
        """delta>0 送入，<0 取走。staged：候车取车，不占执行方的当前库存上限。"""
        self._commits[sid].append((t, delta))
        if delta < 0 and self.hard_pickup is not None and not staged:
            self.hard_pickup[sid] = self.hard_pickup.get(sid, 0) + delta
        if delta > 0 and self.hard_dropoff is not None:
            self.hard_dropoff[sid] = self.hard_dropoff.get(sid, 0) - delta

    def deadline(self, sid: str, reason: str) -> int | None:
        if reason == DEFICIT:
            return self.first_shortage.get(sid)
        if reason == SURPLUS:
            return self.first_full.get(sid)
        return None


# ---------------------------------------------------------------- 车辆游标


@dataclass
class VehicleCursor:
    vehicle_id: str
    capacity: int
    station_id: str
    time_sec: int
    load: int
    start_station_id: str = ""
    start_sec: int = 0
    start_load: int = 0
    stops: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False

    def __post_init__(self):
        self.start_station_id = self.station_id
        self.start_sec = self.time_sec
        self.start_load = self.load


def handling_sec(quantity: int, handling_per_bike: float, step: int) -> int:
    return ceil_to_step(quantity * handling_per_bike, step)


class Planner:
    """持有共享状态：oracle、book、时间窗与参数。各构造方法都通过 add_stop 追加停靠点。"""

    def __init__(self, oracle: RouteOracle, book: StationBook, now_sec: int, window_end: int,
                 handling_per_bike: float, pickup_budget: int | None = None,
                 staging_max_wait_sec: int = 0):
        self.staging_max_wait = int(staging_max_wait_sec)   # 候车装车最长等待；0 = 不候车
        self.oracle = oracle
        self.book = book
        self.now = int(now_sec)
        self.window_end = int(window_end)
        self.handling = float(handling_per_bike)
        self.step = oracle.step
        self.pickup_budget = pickup_budget   # 本次规划取车总量上限（执行方的 max_dispatch），None 不限

    def eta(self, cursor: VehicleCursor, sid: str) -> int | None:
        travel = self.oracle.travel_sec(cursor.station_id, sid, cursor.time_sec)
        return None if travel is None else cursor.time_sec + travel

    def _pickup_cap(self, cursor: VehicleCursor, sid: str, want: int, reason: str, t: int, hard: bool) -> int:
        q = min(want, cursor.capacity - cursor.load, self.book.pickup_limit(sid, t, hard=hard))
        if reason == SURPLUS:
            q = min(q, self.book.surplus.get(sid, 0))
        if self.pickup_budget is not None:
            q = min(q, self.pickup_budget)
        return q

    def staging_time(self, cursor: VehicleCursor, sid: str, want: int, eta: int) -> tuple[int, int]:
        """候车装车：车可以提前到满站风险站等着，等上课前的到站高峰把车送进来再装。

        在 [到站时刻, min(预计满站时刻, 到站+最长等待)] 内逐步试探开始装车的时刻 s，
        取可装数量最多的 s（数量相同取最早）。预计满站之前装走，正好给后到的人腾出车位。
        返回 (s, 数量)；不候车时 s = eta。候车取的是届时才停进来的车，不受“当前库存”硬上限约束。
        """
        best = (eta, self._pickup_cap(cursor, sid, want, SURPLUS, eta, hard=True))
        full = self.book.first_full.get(sid)
        if self.staging_max_wait <= 0 or full is None or full <= eta:
            return best
        last = min(full, eta + self.staging_max_wait, self.window_end)
        t = eta + self.step
        while t <= last:
            q = self._pickup_cap(cursor, sid, want, SURPLUS, t, hard=False)
            if q > best[1]:
                best = (t, q)
            t += self.step
        return best

    def add_stop(self, cursor: VehicleCursor, sid: str, action: str, quantity: int, reason: str) -> dict | None:
        """按当前位置计算到达时刻，截断数量后追加；数量截断为 0 或不可达时不追加，返回 None。"""
        eta = self.eta(cursor, sid)
        if eta is None:
            return None
        ready = eta
        if action == PICKUP:
            if reason == SURPLUS:
                ready, quantity = self.staging_time(cursor, sid, quantity, eta)
            else:
                quantity = self._pickup_cap(cursor, sid, quantity, reason, eta, hard=True)
        else:
            quantity = min(quantity, cursor.load, self.book.dropoff_limit(sid, eta))
            if reason == DEFICIT:
                quantity = min(quantity, self.book.deficit.get(sid, 0))
        if quantity <= 0:
            return None
        depart = ready + handling_sec(quantity, self.handling, self.step)
        cursor.load += quantity if action == PICKUP else -quantity
        if action == PICKUP and self.pickup_budget is not None:
            self.pickup_budget -= quantity
        self.book.commit(sid, ready, -quantity if action == PICKUP else quantity, staged=ready > eta)
        if reason == SURPLUS:
            self.book.surplus[sid] -= quantity
        elif reason == DEFICIT:
            self.book.deficit[sid] -= quantity
        deadline = self.book.deadline(sid, reason)
        stop = {"seq": len(cursor.stops) + 1, "station_id": sid, "action": action,
                "quantity": quantity, "reason": reason, "eta_sec": eta, "ready_sec": ready,
                "wait_sec": ready - eta, "depart_sec": depart,
                "load_after": cursor.load, "deadline_sec": deadline,
                "late_sec": max(0, ready - deadline) if deadline is not None else 0}
        cursor.stops.append(stop)
        cursor.station_id, cursor.time_sec = sid, depart
        return stop

    def unload(self, cursor: VehicleCursor) -> None:
        """把车上剩余载量送出：先送缺口站，再送不会满站的站，最后才是任意有空位的站；按 (到达时刻, id) 选最近。"""
        while cursor.load > 0:
            best = None
            # 先送缺口站；再卸到不会满的站；实在没有才卸到预计会满的站（避免把刚腾走的车又卸回去）
            for reason, avoid_full in ((DEFICIT, False), (UNLOAD, True), (UNLOAD, False)):
                options = []
                for sid in sorted(self.book.capacity):
                    if reason == DEFICIT and self.book.deficit.get(sid, 0) <= 0:
                        continue
                    if avoid_full and self.book.overflow.get(sid, 0) > 0:
                        continue
                    eta = self.eta(cursor, sid)
                    if eta is None or self.book.dropoff_limit(sid, eta) <= 0:
                        continue
                    options.append((eta, sid))
                if options:
                    best = (min(options)[1], reason)
                    break
            if best is None or self.add_stop(cursor, best[0], DROPOFF, cursor.load, best[1]) is None:
                break  # 无处可卸：带载结束，由下一次检查处理

    def to_route(self, cursor: VehicleCursor) -> dict[str, Any]:
        return {"vehicle_id": cursor.vehicle_id, "start_station_id": cursor.start_station_id,
                "start_sec": cursor.start_sec, "start_load": cursor.start_load,
                "stops": cursor.stops, "end_load": cursor.load}


# ---------------------------------------------------------------- 单段基线


def build_pair_routes(planner: Planner, cursors: list[VehicleCursor],
                      legs: list[tuple[str, str, int]]) -> None:
    """legs：按顺序的 (源, 目的, 数量)。每段拆成不超过车辆容量的“一取一送”，分给最早空闲的车。"""
    for cursor in cursors:          # 重规划：车上已有载量先送出
        planner.unload(cursor)
    for source, destination, quantity in legs:
        left = quantity
        while left > 0:
            cursor = min(cursors, key=lambda c: (c.time_sec, c.vehicle_id))
            eta = planner.eta(cursor, source)
            if eta is None or eta > planner.window_end:
                # 最早空闲的车也赶不上窗口或到不了：这一段剩余量留作未分配
                break
            pick = planner.add_stop(cursor, source, PICKUP, min(left, cursor.capacity), SURPLUS)
            if pick is None:
                break
            left -= pick["quantity"]
            if planner.add_stop(cursor, destination, DROPOFF, cursor.load, DEFICIT) is None or cursor.load:
                planner.unload(cursor)   # 目的站空位不足或不可达：剩余载量就近卸下


def pair_legs(allocation: Mapping[tuple[str, str], int], distance: Mapping[tuple[str, str], float]
              ) -> list[tuple[str, str, int]]:
    """配对结果 → 有序的段：按 (距离, 源, 目的) 排序，与贪心的分配顺序一致。"""
    return [(s, d, q) for (s, d), q in sorted(allocation.items(),
                                             key=lambda kv: (distance[kv[0]], kv[0][0], kv[0][1]))]


# ---------------------------------------------------------------- 最近邻多站基线


def build_nearest_neighbor(planner: Planner, cursors: list[VehicleCursor]) -> None:
    """每次让最早空闲的车选下一站：在可行的取 / 送停靠点中，选 “数量 / (行驶+装卸+一步)” 最大的。

    取车有两个目的：给缺口站供车（不超过还没送出的缺口），或给预计满站的站腾位（不超过溢出量）；
    开启候车装车时，腾位取车可以提前到站等车停进来（见 Planner.staging_time），等待时间计入代价。
    没有可行停靠点时卸空并结束该车。
    同分按 (到达时刻, 站点 id, 动作) 决定，保证确定性。
    """
    for cursor in cursors:
        if cursor.load > 0:
            planner.unload(cursor)  # 重规划：先送出车上已有载量
    active = list(cursors)
    while active:
        cursor = min(active, key=lambda c: (c.time_sec, c.vehicle_id))
        choice = _next_stop(planner, cursor, cursors)
        if choice is None:
            planner.unload(cursor)
            active.remove(cursor)
            continue
        sid, action, quantity, reason = choice
        if planner.add_stop(cursor, sid, action, quantity, reason) is None:
            active.remove(cursor)


def _next_stop(planner: Planner, cursor: VehicleCursor, fleet: list[VehicleCursor]):
    book = planner.book
    # 还没送出的缺口 = 剩余缺口 - 所有车上已装、准备去送的车；否则多辆车会为同一个缺口重复取车
    onboard_elsewhere = sum(c.load for c in fleet if c is not cursor)
    total_deficit = sum(max(0, v) for v in book.deficit.values()) - onboard_elsewhere
    # 各站在本次规划中已被取走的量：满站腾位只腾“预计溢出”那部分
    picked: dict[str, int] = {}
    for c in fleet:
        for stop in c.stops:
            if stop["action"] == PICKUP:
                picked[stop["station_id"]] = picked.get(stop["station_id"], 0) + stop["quantity"]
    best = None
    for sid in sorted(book.capacity):
        eta = planner.eta(cursor, sid)
        if eta is None or eta > planner.window_end:
            continue
        options = []
        if cursor.load > 0 and book.deficit.get(sid, 0) > 0:
            q = min(book.deficit[sid], cursor.load, book.dropoff_limit(sid, eta))
            options.append((q, DROPOFF, DEFICIT, eta))
        free = cursor.capacity - cursor.load
        if free > 0 and book.surplus.get(sid, 0) > 0:
            # 取车有两个目的：给缺口站供车（不超过还没送出的缺口），或给预计满站的站腾位（不超过溢出量）
            want = max(total_deficit - cursor.load, book.overflow.get(sid, 0) - picked.get(sid, 0))
            if want > 0:
                ready, q = planner.staging_time(cursor, sid, min(want, free), eta)
                options.append((q, PICKUP, SURPLUS, ready))
        for q, action, reason, ready in options:
            if q <= 0:
                continue
            # 候车的等待也占用车辆时间，计入代价
            cost = (ready - cursor.time_sec) + handling_sec(q, planner.handling, planner.step) + planner.step
            key = (-q / cost, eta, sid, action)
            if best is None or key < best[0]:
                best = (key, (sid, action, q, reason))
    return None if best is None else best[1]


# ---------------------------------------------------------------- 目标函数

# 权重：缺口未补每辆 100；满站未腾每辆 W_OVERFLOW（可调）；晚到每辆·分钟 1；行驶每车·分钟 1；末尾带载每辆 100
W_UNMET, W_LATE, W_TRAVEL, W_END_LOAD = 100.0, 1.0, 1.0, 100.0
W_WAIT = 0.5        # 候车每分钟：车被占用但不行驶，按行驶时间的一半计
W_OVERFLOW = 20.0   # 校园满站可在站旁停放，影响小于借不到车（组内判断）；可用 params["overflow_weight"] 调整


def plan_cost(book: StationBook, routes: list[Mapping[str, Any]]) -> dict[str, float]:
    """所有方法共用的评价口径。book 为规划结束后的账本（余量已扣除）。"""
    picked: dict[str, int] = {}
    late = travel = wait = end_load = 0.0
    for route in routes:
        prev = route["start_sec"]
        for stop in route["stops"]:
            travel += stop["eta_sec"] - prev
            wait += stop.get("wait_sec", 0)
            prev = stop["depart_sec"]
            late += stop["quantity"] * stop["late_sec"]
            if stop["action"] == PICKUP:
                picked[stop["station_id"]] = picked.get(stop["station_id"], 0) + stop["quantity"]
        end_load += route["end_load"]
    unmet_deficit = sum(max(0, q) for q in book.deficit.values())
    unmet_overflow = sum(max(0, o - picked.get(sid, 0)) for sid, o in book.overflow.items())
    unmet = unmet_deficit + unmet_overflow
    total = W_UNMET * unmet_deficit + book.overflow_weight * unmet_overflow + W_LATE * late / 60 + W_TRAVEL * travel / 60 + W_WAIT * wait / 60 + W_END_LOAD * end_load
    return {"total": total, "unmet": unmet, "unmet_shortage": unmet_deficit, "unmet_overflow": unmet_overflow, "late_bike_min": late / 60, "travel_min": travel / 60, "wait_min": wait / 60,
            "end_load": end_load}


# ---------------------------------------------------------------- 可行性检查


def check_routes(routes: list[Mapping[str, Any]], oracle: RouteOracle, capacity: Mapping[str, int],
                 handling_per_bike: float, supply: Mapping[str, int] | None = None,
                 demand: Mapping[str, int] | None = None, vehicle_capacity: Mapping[str, int] | None = None
                 ) -> list[str]:
    """返回违反项列表（空列表表示可行）。独立于构造方法重新计算时间与载量。"""
    problems: list[str] = []
    picked: dict[str, int] = {}
    dropped: dict[str, int] = {}
    for route in routes:
        vid = route["vehicle_id"]
        cap = (vehicle_capacity or {}).get(vid, 10**9)
        station, time_sec, load = route["start_station_id"], route["start_sec"], route["start_load"]
        for stop in route["stops"]:
            sid, q = stop["station_id"], stop["quantity"]
            travel = oracle.travel_sec(station, sid, time_sec)
            if travel is None:
                problems.append(f"{vid}: {station}->{sid} 不可达")
                break
            eta = time_sec + travel
            ready = max(eta, stop.get("ready_sec", eta))
            depart = ready + handling_sec(q, handling_per_bike, oracle.step)
            if (stop["eta_sec"], stop["depart_sec"]) != (eta, depart):
                problems.append(f"{vid}#{stop['seq']}: 时刻 {stop['eta_sec']}/{stop['depart_sec']} 应为 {eta}/{depart}")
            if q <= 0:
                problems.append(f"{vid}#{stop['seq']}: 数量必须为正")
            load += q if stop["action"] == PICKUP else -q
            if load < 0 or load > cap:
                problems.append(f"{vid}#{stop['seq']}: 载量 {load} 越界")
            if stop["load_after"] != load:
                problems.append(f"{vid}#{stop['seq']}: load_after 不一致")
            book = picked if stop["action"] == PICKUP else dropped
            if stop.get("reason") != UNLOAD:
                book[sid] = book.get(sid, 0) + q
            station, time_sec = sid, depart
        if route["end_load"] != load:
            problems.append(f"{vid}: end_load 不一致")
    for sid, q in picked.items():
        if supply is not None and q > supply.get(sid, 0):
            problems.append(f"{sid}: 取车合计 {q} 超过盈余 {supply.get(sid, 0)}")
    for sid, q in dropped.items():
        if demand is not None and q > demand.get(sid, 0):
            problems.append(f"{sid}: 送车合计 {q} 超过缺口 {demand.get(sid, 0)}")
    return problems
