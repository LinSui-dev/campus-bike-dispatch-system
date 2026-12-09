"""ALNS：可行性、可复现、不劣于初始解、与穷举最优解的差距。

小算例用 test_routing 的直线路网 A—B—C—D（相邻 2 步），step=60，12 km/h，装卸 30 秒/辆。
"""
import pytest

from app.dispatch import alns
from app.dispatch.routing import DROPOFF, PICKUP, build_nearest_neighbor, check_routes, plan_cost

from .test_routing import HANDLING, cursor, make_planner


def problem_of(spec, vehicles, **kw):
    return alns.RoutingProblem(make_planner(spec, **kw), vehicles)


def nn_solution(spec, vehicles, **kw):
    import copy
    p = make_planner(spec, **kw)
    cs = copy.deepcopy(vehicles)
    build_nearest_neighbor(p, cs)
    routes = [p.to_route(c) for c in cs]
    return alns.solution_from_routes(routes), plan_cost(p.book, routes)["total"]


# 截止时刻让“先送近的”不是最优：D 很急，C 不急
URGENT = {"A": {"cap": 20, "stock": 10, "surplus": 6}, "B": {"cap": 20, "stock": 10, "surplus": 4},
          "C": {"cap": 20, "stock": 0, "deficit": 5, "short": 1500},
          "D": {"cap": 20, "stock": 0, "deficit": 5, "short": 400}}


def test_evaluate_hand_calculation():
    """一辆车在 A：A 取 6（0 到，装 180）→ D 送 5（180+360=540 到，晚 140 秒，离 720）→ C 送 1（840 到，离 900）。"""
    prob = problem_of(URGENT, [cursor(cap=20)])
    ev = prob.evaluate(((("A", PICKUP), ("D", DROPOFF), ("C", DROPOFF)),))
    stops = [(s["station_id"], s["quantity"], s["eta_sec"], s["depart_sec"]) for s in ev.routes[0]["stops"]]
    assert stops == [("A", 6, 0, 180), ("D", 5, 540, 720), ("C", 1, 840, 900)]
    # 未满足：C 剩 4；晚到：D 5 辆 × 140 秒；行驶：0+360+120 秒
    assert ev.cost["unmet"] == 4
    assert ev.cost["late_bike_min"] == pytest.approx(5 * 140 / 60)
    assert ev.cost["total"] == pytest.approx(400 + 5 * 140 / 60 + 8)


def test_evaluation_is_feasible_for_any_visit_order():
    """任意访问顺序（包括先送后取、重复站点被跳过）评估出的路线都可行。"""
    prob = problem_of(URGENT, [cursor("v1", cap=8), cursor("v2", at="D", cap=8)])
    sols = [((("D", DROPOFF), ("A", PICKUP)), (("B", PICKUP), ("C", DROPOFF))),
            ((("A", PICKUP), ("B", PICKUP), ("C", DROPOFF), ("D", DROPOFF)), ()),
            ((), (("C", DROPOFF),))]
    for sol in sols:
        ev = prob.evaluate(sol)
        assert check_routes(ev.routes, prob.planner.oracle, {}, HANDLING, {"A": 6, "B": 4},
                            {"C": 5, "D": 5}, {"v1": 8, "v2": 8}) == []
        assert all(r["end_load"] == 0 for r in ev.routes)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_alns_reproducible_and_not_worse_than_initial(seed):
    vehicles = [cursor("v1", cap=8), cursor("v2", at="D", cap=8)]
    init, nn_cost = nn_solution(URGENT, vehicles)
    runs = []
    for _ in range(2):
        best, stats = alns.solve(problem_of(URGENT, vehicles), init, seed, max_iterations=60)
        runs.append((best.solution, best.cost, stats["history"]))
    assert runs[0] == runs[1]
    assert runs[0][1]["total"] <= nn_cost + 1e-9
    assert all(b <= a + 1e-9 for a, b in zip(runs[0][2], runs[0][2][1:]))   # 最优值单调不增


@pytest.mark.parametrize("seed", [7, 11, 42])
def test_alns_matches_exhaustive_optimum_on_small_instance(seed):
    """4 个候选访问、2 辆车：穷举全部有序分配，ALNS 应找到同样的最优目标（差距 0）。"""
    vehicles = [cursor("v1", cap=8), cursor("v2", at="D", cap=8)]
    exact = alns.exhaustive(problem_of(URGENT, vehicles))
    init, _ = nn_solution(URGENT, vehicles)
    best, _ = alns.solve(problem_of(URGENT, vehicles), init, seed, max_iterations=150)
    assert best.cost["total"] == pytest.approx(exact.cost["total"])


def test_alns_improves_on_nearest_neighbor_when_deadline_matters():
    """最近邻只看“数量/时间”，先去近处不急的 C；ALNS 考虑截止时刻，目标严格更低。"""
    vehicles = [cursor("v1", at="B", cap=20)]
    init, nn_cost = nn_solution(URGENT, vehicles)
    best, _ = alns.solve(problem_of(URGENT, vehicles), init, 42, max_iterations=150)
    assert best.cost["total"] < nn_cost - 1e-9


def test_overflow_weight_changes_objective_only_for_overflow():
    """满站权重只影响“满站未腾”的扣分：B 预计溢出 4 辆、没有车去腾，默认权重 20 → 80，改成 100 → 400。"""
    spec = {"A": {"cap": 20, "stock": 0}, "B": {"cap": 20, "stock": 10}, "C": {"cap": 20, "stock": 0},
            "D": {"cap": 20, "stock": 0}}
    p = make_planner(spec)
    p.book.overflow["B"] = 4
    p.book.overflow_weight = 100
    assert plan_cost(p.book, [])["total"] == pytest.approx(400)
    p.book.overflow_weight = 20
    cost = plan_cost(p.book, [])
    assert cost["total"] == pytest.approx(80) and (cost["unmet_shortage"], cost["unmet_overflow"]) == (0, 4)
