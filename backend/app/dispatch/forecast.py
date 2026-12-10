"""库存约束的流体期望预测（fluid-v2）。

从当前快照出发，按引擎的 step 逐步向后推演 horizon 窗口：
    每个边界 t 的处理顺序与引擎一致（docs/05）：
    运输到达 -> 骑行到达 -> 此前等待重试 -> 本步借车

对每个站累计：
    B      expected_borrow         OD 率积分得到的潜在借车量，不管有没有车
    served expected_served_borrow  受库存限制的预计实际借出量，只有它产生新骑行
    R      expected_return         窗口内实际归还到该站的骑行/等待车辆
    min_level                      需求水位曲线在窗口内的最低点（fluid-v2 新增）

需求水位曲线（不调度时该站“欠不欠车”的走势）：
    起点 = stock + reserved_inbound + 正在该站等待还车的车辆
    每步 + 计划到达该站的骑行（已知在途、新骑行的首次到达；不含改道转来的车）
          - 该站的潜在借车量 B（不受库存限制，所以可以为负）
    最低点为负，说明窗口内某一时刻会缺车，缺口就是 |最低点|。
    供需计算用最低点而不是窗口总量 B-R，避免“先借后还”的站被误判为不缺车。

这是确定性的期望近似：车辆数是小数，不做随机抽样，不读未来真实请求，
不预测之后会发生的调度。
"""
from __future__ import annotations

import bisect
import copy
import functools
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Mapping

from contracts.python_interfaces import NetworkError, NetworkPort

EPS = 1e-9


@dataclass(frozen=True)
class StationForecast:
    borrow: float      # B
    served: float      # 预计实际借出
    returned: float    # R
    min_level: float   # 需求水位曲线最低点
    # ---- v2：给多站派车用的时刻与轨迹（v1 调用方可忽略） ----
    first_shortage_sec: int | None = None   # 水位首次 < 0：预计开始借不到车（送车截止）
    first_full_sec: int | None = None       # 水位首次 > 容量：预计开始还不进车（取车截止）
    max_level: float = 0.0                  # 水位最高点
    # 逐步轨迹：(时刻, 预计实际库存, 预计在途预留)，时刻含 now，step 对齐
    path: tuple[tuple[int, float, float], ...] = ()
    # 逐步流量：((本步潜在借车, 本步计划还车), ...)，每项对应 [now+k·step, now+(k+1)·step)，供生灭过程用
    flows: tuple[tuple[float, float], ...] = ()

    @functools.cached_property
    def _times(self) -> list[int]:
        return [p[0] for p in self.path]      # 轨迹时刻单调递增

    def _at(self, t: int, index: int) -> float:
        # 与 _path_value 相同的取值规则，用二分查找（路线搜索中每次规划要调用上百万次）
        if not self.path:
            return 0.0
        i = bisect.bisect_right(self._times, t) - 1
        return self.path[max(i, 0)][index]

    def stock_at(self, t: int) -> float:
        """t 时刻（取不晚于 t 的最近一步）预计实际库存；早于起点用起点，晚于窗口用末值。"""
        return self._at(t, 1)

    def reserved_at(self, t: int) -> float:
        return self._at(t, 2)


def _path_value(path, t, index):
    if not path:
        return 0.0
    value = path[0][index]
    for time_sec, *values in path:
        if time_sec > t:
            break
        value = (time_sec, *values)[index]
    return value


def multiplier_integral(periods: list[Mapping[str, Any]], start_sec: float, end_sec: float) -> float:
    """倍率对时间的积分（单位：秒）。时段为相对场景起点的分钟半开区间，未覆盖处倍率为 1。"""
    if end_sec <= start_sec:
        return 0.0
    total = end_sec - start_sec
    for period in periods:
        lo = max(start_sec, period["start_min"] * 60)
        hi = min(end_sec, period["end_min"] * 60)
        if hi > lo:
            total += (hi - lo) * (period["multiplier"] - 1)
    return total


class PeriodIntegral:
    """multiplier_integral 的快速版：时段排序后做前缀和，积分用二分查找，结果与逐段累加相同。

    工作日场景每个起终点有上百个时段，预测每步都要对每个 OD 积分，逐段扫描是主要耗时。
    """

    def __init__(self, periods: list[Mapping[str, Any]]):
        # 把“未覆盖处倍率为 1”的规则展开成连续分段：边界 xs，各段倍率 ms
        xs, ms = [0.0], []
        for p in sorted(periods, key=lambda p: p["start_min"]):
            start, end = p["start_min"] * 60.0, p["end_min"] * 60.0
            if start > xs[-1]:
                ms.append(1.0); xs.append(start)
            ms.append(float(p["multiplier"])); xs.append(end)
        self.xs, self.ms = xs, ms
        self.prefix = [0.0]
        for i, m in enumerate(ms):
            self.prefix.append(self.prefix[-1] + (xs[i + 1] - xs[i]) * m)

    def _cumulative(self, t: float) -> float:
        xs = self.xs
        if t <= 0:
            return t          # 起点之前倍率为 1
        if t >= xs[-1]:
            return self.prefix[-1] + (t - xs[-1])
        i = bisect.bisect_right(xs, t) - 1
        return self.prefix[i] + (t - xs[i]) * self.ms[i]

    def __call__(self, start_sec: float, end_sec: float) -> float:
        if end_sec <= start_sec:
            return 0.0
        return self._cumulative(end_sec) - self._cumulative(start_sec)


def travel_steps_sec(distance_m: float, speed_kmh: float, step_sec: int) -> int:
    """引擎的到达规则：max(step, ceil(距离/速度/step) * step)，零距离也至少一步。"""
    seconds = distance_m / (speed_kmh / 3.6)
    steps = math.ceil(round(seconds / step_sec, 9))  # round 消除浮点误差，如 4.9999999999 -> 5
    return max(step_sec, steps * step_sec)


class FluidForecaster:
    def __init__(self, snapshot: Mapping[str, Any], scenario: Mapping[str, Any],
                 params: Mapping[str, Any], network: NetworkPort):
        self.network = network
        self.step = int(params["step_sec"])
        self.speed_kmh = float(params["ride_speed_kmh"])
        # v1 约定：OD 不可达即报错；v2（修路可能断开）传 unreachable_od="skip"，跳过不可达 OD
        self.skip_unreachable = params.get("unreachable_od") == "skip"
        self.now = int(snapshot["sim_time_sec"])
        self.window_end = min(self.now + int(params["horizon_min"]) * 60, int(snapshot["duration_sec"]))

        stations = [s for s in snapshot["stations"] if s.get("active", True)]
        self.ids = sorted(s["id"] for s in stations)
        self.capacity = {s["id"]: int(s["capacity"]) for s in stations}
        self.stock = {s["id"]: float(s["stock"]) for s in stations}
        self.reserved = {s["id"]: float(s["reserved_inbound"]) for s in stations}

        self.borrow = dict.fromkeys(self.ids, 0.0)     # B
        self.served = dict.fromkeys(self.ids, 0.0)     # served
        self.returned = dict.fromkeys(self.ids, 0.0)   # R

        # 到达队列：时刻 -> [(目的站, 数量, 是否计划到达)]
        # “计划到达”指骑行第一次到达它原本要去的站；改道转来的车为 False
        self.ride_arrivals: dict[int, list[tuple[str, float, bool]]] = defaultdict(list)
        self.transport_arrivals: dict[int, list[tuple[str, float, bool]]] = defaultdict(list)
        self.waiting: dict[str, float] = defaultdict(float)
        self._routes: dict[tuple[str, str], float | None] = {}

        # 已知在途骑行：各入队一次
        for ride in snapshot["rides"]:
            self._schedule(self.ride_arrivals, int(ride["arrival_sec"]), ride["destination_id"], 1.0)
        # 已在运输中的调度：到达后入库并释放预留（不计入 R）
        for task in snapshot["tasks"]:
            if task["status"] == "transporting":
                self._schedule(self.transport_arrivals, int(task["arrival_sec"]),
                               task["destination_id"], float(task["quantity"]))
        # 已在等待的车辆：下一步起重试
        for item in snapshot["waiting"]:
            if item["station_id"] in self.capacity:
                self.waiting[item["station_id"]] += 1.0

        # 需求水位：预留的运输车视为已在站内（与 E=stock+reserved 一致），等待车辆也算该站的车
        self.level = {sid: self.stock[sid] + self.reserved[sid] + self.waiting.get(sid, 0.0)
                      for sid in self.ids}
        self.min_level = dict(self.level)
        self.max_level = dict(self.level)
        self.first_shortage: dict[str, int | None] = dict.fromkeys(self.ids)
        self.first_full: dict[str, int | None] = dict.fromkeys(self.ids)
        self.paths: dict[str, list[tuple[int, float, float]]] = {sid: [] for sid in self.ids}
        self.flows: dict[str, list[tuple[float, float]]] = {sid: [] for sid in self.ids}
        self._step_borrow: dict[str, float] = defaultdict(float)
        self._step_return: dict[str, float] = defaultdict(float)
        self._record_levels(self.now)

        # 只保留起终点都有效的 OD，按 (起点, 终点) 排序
        self.ods = sorted(
            (od for od in scenario["od_demands"]
             if od["origin_id"] in self.capacity and od["destination_id"] in self.capacity
             and od["origin_id"] != od["destination_id"]),
            key=lambda od: (od["origin_id"], od["destination_id"]))
        self._integrals = [PeriodIntegral(od["periods"]) for od in self.ods]

    # ---------- 工具 ----------

    def _schedule(self, queue, time_sec: int, station_id: str, amount: float, planned: bool = True) -> None:
        """登记到达；窗口结束后才到的不计入，已过去的时刻按下一边界处理。"""
        if amount <= EPS or station_id not in self.capacity:
            return
        time_sec = max(time_sec, self.now + self.step)
        if time_sec <= self.window_end:
            queue[time_sec].append((station_id, amount, planned))

    def _distance(self, source: str, destination: str) -> float | None:
        """道路距离，带缓存；不可达返回 None。"""
        key = (source, destination)
        if key not in self._routes:
            try:
                self._routes[key] = float(self.network.route(source, destination)["distance_m"])
            except NetworkError as exc:
                if exc.code != "UNREACHABLE":
                    raise
                self._routes[key] = None
        return self._routes[key]

    def _free(self, station_id: str) -> float:
        return self.capacity[station_id] - self.stock[station_id] - self.reserved[station_id]

    # ---------- 每步四个阶段 ----------

    def _arrive_transports(self, t: int) -> None:
        for station_id, amount, _ in self.transport_arrivals.pop(t, []):
            self.stock[station_id] += amount
            self.reserved[station_id] = max(0.0, self.reserved[station_id] - amount)

    def _try_return(self, station_id: str, amount: float, t: int, redirected: dict[str, float]) -> None:
        """在 station_id 归还 amount 辆：有空位就还；满了按 (距离, id) 改道到有空位的站；
        都没有空位则在原站等待。"""
        accepted = min(amount, max(0.0, self._free(station_id)))
        if accepted > EPS:
            self.stock[station_id] += accepted
            self.returned[station_id] += accepted
        rest = amount - accepted
        if rest <= EPS:
            return

        candidates = []
        for other in self.ids:
            if other == station_id:
                continue
            distance = self._distance(station_id, other)
            if distance is not None:
                candidates.append((distance, other))
        for distance, other in sorted(candidates):
            # 改道不预留车位；本步已改道去该站的量先扣掉，避免同一空位被重复使用
            space = self._free(other) - redirected[other]
            if space <= EPS:
                continue
            moved = min(rest, space)
            redirected[other] += moved
            self._schedule(self.ride_arrivals, t + travel_steps_sec(distance, self.speed_kmh, self.step),
                           other, moved, planned=False)
            rest -= moved
            if rest <= EPS:
                return
        self.waiting[station_id] += rest

    def _arrive_rides_and_waiting(self, t: int) -> None:
        redirected: dict[str, float] = defaultdict(float)
        previous_waiting = self.waiting
        self.waiting = defaultdict(float)  # 本步新产生的等待不在本步重试
        for station_id, amount, planned in sorted(self.ride_arrivals.pop(t, [])):
            if planned:
                self.level[station_id] += amount
                self._step_return[station_id] += amount
            self._try_return(station_id, amount, t, redirected)
        for station_id in sorted(previous_waiting):
            self._try_return(station_id, previous_waiting[station_id], t, redirected)

    def _borrow(self, t: int) -> None:
        """借车桶 [t, t+step) 与窗口的交集；同一起点多条 OD 按潜在需求比例分配库存。"""
        bucket_end = min(t + self.step, self.window_end)
        potentials: dict[str, list[tuple[Mapping[str, Any], float]]] = defaultdict(list)
        for od, integral in zip(self.ods, self._integrals):
            amount = od["rate_per_min"] * integral(t, bucket_end) / 60.0
            # 不可达 OD（如修路断开）：执行方记为借车失败且不取走车辆，补车也无济于事，预测中跳过
            if amount > EPS and not (self.skip_unreachable and
                                     self._distance(od["origin_id"], od["destination_id"]) is None):
                potentials[od["origin_id"]].append((od, amount))

        for origin in sorted(potentials):
            wanted = sum(amount for _, amount in potentials[origin])
            self.borrow[origin] += wanted
            self._step_borrow[origin] += wanted
            self.level[origin] -= wanted
            available = max(0.0, self.stock[origin])
            served_total = min(available, wanted)
            if served_total <= EPS:
                continue
            self.stock[origin] -= served_total
            self.served[origin] += served_total
            for od, amount in potentials[origin]:
                share = served_total * amount / wanted
                distance = self._distance(origin, od["destination_id"])
                if distance is None:
                    raise NetworkError("UNREACHABLE",
                                       f"OD {origin}->{od['destination_id']} 不可达")
                arrival = t + travel_steps_sec(distance, self.speed_kmh, self.step)
                self._schedule(self.ride_arrivals, arrival, od["destination_id"], share)

    def _record_levels(self, t: int) -> None:
        for sid in self.ids:
            level = self.level[sid]
            self.min_level[sid] = min(self.min_level[sid], level)
            self.max_level[sid] = max(self.max_level[sid], level)
            if self.first_shortage[sid] is None and level < -EPS:
                self.first_shortage[sid] = t
            if self.first_full[sid] is None and level > self.capacity[sid] + EPS:
                self.first_full[sid] = t
            self.paths[sid].append((t, max(0.0, self.stock[sid]), self.reserved[sid]))

    # ---------- 主循环 ----------

    def run(self) -> dict[str, StationForecast]:
        t = self.now + self.step
        while t <= self.window_end:
            self._arrive_transports(t)
            self._arrive_rides_and_waiting(t)
            if t < self.window_end:
                self._borrow(t)
            self._record_levels(t)
            for sid in self.ids:
                self.flows[sid].append((self._step_borrow.pop(sid, 0.0), self._step_return.pop(sid, 0.0)))
            t += self.step
        return {sid: StationForecast(self.borrow[sid], min(self.served[sid], self.borrow[sid]),
                                     self.returned[sid], self.min_level[sid],
                                     first_shortage_sec=self.first_shortage[sid],
                                     first_full_sec=self.first_full[sid],
                                     max_level=self.max_level[sid],
                                     path=tuple(self.paths[sid]), flows=tuple(self.flows[sid]))
                for sid in self.ids}

    @property
    def horizon_sec(self) -> int:
        return max(0, self.window_end - self.now)


def forecast(snapshot: Mapping[str, Any], scenario: Mapping[str, Any],
             params: Mapping[str, Any], network: NetworkPort) -> tuple[dict[str, StationForecast], int]:
    """对输入做深拷贝后推演，返回 (每站预测, 实际窗口秒数)。"""
    forecaster = FluidForecaster(copy.deepcopy(snapshot), copy.deepcopy(scenario),
                                 copy.deepcopy(params), network)
    return forecaster.run(), forecaster.horizon_sec
