"""生灭过程最优库存：退化情形解析解、随机模拟对照、区间规则、供需与派车接入。"""
import math
import random

import pytest

from app.dispatch.birth_death import optimal_interval, unsatisfaction
from app.dispatch.forecast import StationForecast
from app.dispatch.supply_demand import build_supply_demand, station_supply_demand_bd

from .graph_network import GraphNetwork
from .test_route_planner import EDGES, base_stations, context, dispersal_event, service


def poisson_excess(mean, x):
    """E[max(0, N − x)]，N ~ Poisson(mean)。"""
    total, p = 0.0, math.exp(-mean)
    for n in range(200):
        if n:
            p *= mean / n
        total += max(0, n - x) * p
    return total


def test_only_borrows_matches_poisson_excess():
    """μ=0：借车失败 = 窗口借车数超过库存的部分。30 段 × 0.2 → Λ=6。"""
    f = unsatisfaction(10, [(0.2, 0.0)] * 30)
    assert f == pytest.approx([poisson_excess(6, x) for x in range(11)], abs=1e-9)
    assert f[0] == pytest.approx(6)          # 空站：所有借车都失败


def test_only_returns_matches_poisson_excess():
    """λ=0：还车失败 = 还车数超过空位 C−x 的部分。"""
    f = unsatisfaction(10, [(0.0, 0.1)] * 30)
    assert f == pytest.approx([poisson_excess(3, 10 - x) for x in range(11)], abs=1e-9)


def test_varying_rates_only_total_matters_without_interaction():
    """只有借车时结果只取决于总量：前松后紧与均匀分布的 F 相同。"""
    a = unsatisfaction(8, [(0.0, 0.0)] * 10 + [(0.5, 0.0)] * 10)
    b = unsatisfaction(8, [(0.25, 0.0)] * 20)
    assert a == pytest.approx(b, abs=1e-9)


def test_no_flow_no_unsatisfaction_and_input_checks():
    assert unsatisfaction(5, []) == [0.0] * 6
    assert unsatisfaction(5, [(0, 0)] * 3) == [0.0] * 6
    with pytest.raises(ValueError):
        unsatisfaction(5, [(-1, 0)])


def test_matches_monte_carlo_simulation():
    """借 0.2、还 0.1 每段，30 段，容量 10：与 4000 次随机模拟平均失败数相差 < 0.1。"""
    flows = [(0.2, 0.1)] * 30
    f = unsatisfaction(10, flows)
    rng = random.Random(7)

    def simulate(x):
        lost = 0
        for lam, mu in flows:
            t = rng.expovariate(lam + mu)
            while t <= 1:
                if rng.random() < lam / (lam + mu):
                    lost += x == 0
                    x = max(0, x - 1)
                else:
                    lost += x == 10
                    x = min(10, x + 1)
                t += rng.expovariate(lam + mu)
        return lost
    for x in (0, 3, 7, 10):
        assert sum(simulate(x) for _ in range(4000)) / 4000 == pytest.approx(f[x], abs=0.1)


def test_optimal_interval_rules():
    f = [3.79, 2.87, 2.06, 1.4, 0.9, 0.54, 0.32, 0.21, 0.21, 0.37, 0.81]
    assert optimal_interval(f, 9, 0.0) == (8, 7, 8)       # 并列最小取最接近当前库存者
    assert optimal_interval(f, 2, 0.0) == (7, 7, 8)
    assert optimal_interval(f, 5, 0.2) == (7, 6, 9)


def test_supply_demand_rows_use_interval():
    """借多还少的站：最优在高位，库存低于下限 → 缺口；高于上限 → 溢出；可给出量降到 max(下限, 安全库存)。"""
    fc = StationForecast(6, 6, 3, 0, flows=((0.2, 0.1),) * 30)
    low = station_supply_demand_bd({"id": "s", "capacity": 10, "stock": 1, "reserved_inbound": 0}, fc, 0.3, 5)
    assert low["target"] == 7 and low["demand"] == low["target_low"] - 1 and low["supply"] == 0
    full = station_supply_demand_bd({"id": "s", "capacity": 10, "stock": 10, "reserved_inbound": 0}, fc, 0.3, 5)
    assert full["excess"] == 10 - full["target_high"] > 0 and full["demand"] == 0
    assert full["supply"] == 10 - max(full["target_low"], 5)
    sd = build_supply_demand([{"id": "s", "capacity": 10, "stock": 1, "reserved_inbound": 0, "active": True}],
                             {"s": fc}, 5, 0, 1800, "birth-death")
    assert sd["estimator_version"] == "birth-death-v1"
    with pytest.raises(ValueError):
        build_supply_demand([], {}, 5, 0, 1800, "magic")


def test_idle_station_keeps_safety_stock():
    """窗口内无借还：F 处处为 0，区间是整个 0..C；可给出量只到安全库存为止，不会被搬空。"""
    idle = station_supply_demand_bd({"id": "s", "capacity": 40, "stock": 30, "reserved_inbound": 0},
                                    StationForecast(0, 0, 0, 30, flows=((0.0, 0.0),) * 30), 0.3, 5)
    assert (idle["target_low"], idle["target_high"], idle["demand"], idle["excess"]) == (0, 40, 0, 0)
    assert idle["supply"] == 25


@pytest.mark.parametrize("method", ["pair_min_cost_flow", "nearest_neighbor", "alns"])
def test_plan_routes_with_birth_death_targets(method):
    """散场场景用生灭过程目标：V 仍有缺口并被及时补上，路线可行、结果确定。"""
    ctx = context(base_stations(), [dispersal_event()], method=method)
    ctx["params"]["target_method"] = "birth-death"
    plan = service.plan_routes(ctx, GraphNetwork(EDGES))
    v = next(s for s in plan["stations"] if s["station_id"] == "V")
    assert v["demand"] > 0 and plan["estimator_version"] == "birth-death"
    drops = [s for r in plan["routes"] for s in r["stops"] if s["station_id"] == "V" and s["action"] == "dropoff"]
    assert sum(s["quantity"] for s in drops) == v["demand"]
    if method != "pair_min_cost_flow":   # 单段基线按段排队，第二段可能晚到；多站方法应及时
        assert all(s["late_sec"] == 0 for s in drops)
    assert all(r["end_load"] == 0 for r in plan["routes"])
    assert service.plan_routes(ctx, GraphNetwork(EDGES)) == plan
