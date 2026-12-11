"""有限车队取送货路线的自适应大邻域搜索（ALNS），参考 Ropke & Pisinger (2006)。

解的表示：每辆车一个有序访问列表，每项是 (站点, 取或送)，同一 (站点, 动作) 在全体路线中至多出现一次。
取送数量不由解决定，而由 evaluate 按车辆载量、站点余量和预计库存逐站截断（与最近邻、单段基线共用
Planner.add_stop），因此任何解评估出的路线都满足可行性约束。路线末尾仍有载量时自动卸空。

目标：routing.plan_cost —— 未满足缺口/溢出 ×100 + 晚到辆·分钟 + 行驶车·分钟 + 末尾带载 ×100。

算子：
    破坏：随机移除、最差移除（移除后目标增幅最小者优先）、相关性移除（行驶时间与截止时刻相近）
    修复：贪心插入、后悔值插入（regret-2）
    自适应权重：每 SEGMENT 次迭代按得分更新；接受准则：模拟退火
可复现：只使用传入种子构造的 random.Random；验收调用只用迭代上限，时间上限只用于实验。
"""
from __future__ import annotations

import copy
import itertools
import math
import random
import time
from dataclasses import dataclass
from typing import Any, Callable

from .routing import (DEFICIT, DROPOFF, PICKUP, SURPLUS, Planner, VehicleCursor, plan_cost)

Visit = tuple[str, str]              # (站点, 动作)
Solution = tuple[tuple[Visit, ...], ...]

SEGMENT = 20
SCORE_BEST, SCORE_BETTER, SCORE_ACCEPTED = 33.0, 9.0, 13.0
REACTION = 0.2
COOLING = 0.995
MEMO_LIMIT = 20000


@dataclass
class Evaluation:
    solution: Solution          # 规范化后的解：只保留实际产生停靠的访问
    cost: dict[str, float]
    routes: list[dict[str, Any]]


class RoutingProblem:
    """持有规划起点（模板），evaluate 每次在副本上重新构造路线。"""

    def __init__(self, planner: Planner, cursors: list[VehicleCursor]):
        self.planner = planner
        self.vehicles = [copy.deepcopy(c) for c in cursors]
        self._memo: dict[Solution, Evaluation] = {}
        self.evaluations = 0
        book = planner.book
        self.candidates: list[Visit] = sorted(
            [(s, PICKUP) for s, q in book.surplus.items() if q > 0] +
            [(s, DROPOFF) for s, q in book.deficit.items() if q > 0])

    def _fresh(self) -> tuple[Planner, list[VehicleCursor]]:
        p = self.planner
        planner = Planner(p.oracle, p.book.clone(), p.now, p.window_end, p.handling, p.pickup_budget,
                          p.staging_max_wait)
        return planner, [copy.deepcopy(v) for v in self.vehicles]

    def evaluate(self, solution: Solution) -> Evaluation:
        if solution in self._memo:
            return self._memo[solution]
        self.evaluations += 1
        planner, cursors, result = self.realize(solution)
        if len(self._memo) < MEMO_LIMIT:
            self._memo[solution] = result
        return result

    def realize(self, solution: Solution) -> tuple[Planner, list[VehicleCursor], Evaluation]:
        """按访问列表构造路线，返回规划结束后的 planner（含账本）、各车游标与评估结果。"""
        planner, cursors = self._fresh()
        pointers = [0] * len(cursors)
        realized: list[list[Visit]] = [[] for _ in cursors]
        picked: dict[str, int] = {}
        while True:
            pending = [i for i, c in enumerate(cursors) if pointers[i] < len(solution[i])]
            if not pending:
                break
            i = min(pending, key=lambda k: (cursors[k].time_sec, cursors[k].vehicle_id))
            sid, action = solution[i][pointers[i]]
            pointers[i] += 1
            cursor = cursors[i]
            eta = planner.eta(cursor, sid)
            if eta is None or eta > planner.window_end:
                continue
            if action == PICKUP:
                # 与最近邻一致：只取“剩余缺口 − 各车已装”的量，取多了只会在末尾卸到别处
                open_deficit = (sum(max(0, q) for q in planner.book.deficit.values())
                                - sum(c.load for c in cursors))
                overflow_left = planner.book.overflow.get(sid, 0) - picked.get(sid, 0)
                want = min(cursor.capacity - cursor.load, max(open_deficit, overflow_left))
                if want <= 0:
                    continue
                stop = planner.add_stop(cursor, sid, PICKUP, want, SURPLUS)
                if stop is not None:
                    picked[sid] = picked.get(sid, 0) + stop["quantity"]
            else:
                if planner.book.deficit.get(sid, 0) <= 0:
                    continue
                stop = planner.add_stop(cursor, sid, DROPOFF, cursor.load, DEFICIT)
            if stop is not None:
                realized[i].append((sid, action))
        for cursor in sorted(cursors, key=lambda c: (c.time_sec, c.vehicle_id)):
            planner.unload(cursor)
        routes = [planner.to_route(c) for c in cursors]
        return planner, cursors, Evaluation(tuple(tuple(r) for r in realized), plan_cost(planner.book, routes),
                                            routes)

    def cost(self, solution: Solution) -> float:
        return self.evaluate(solution).cost["total"]

    def travel(self, a: str, b: str) -> int:
        t = self.planner.oracle.travel_sec(a, b, self.planner.now)
        return 10**7 if t is None else t

    def deadline(self, visit: Visit) -> int:
        sid, action = visit
        book = self.planner.book
        d = book.first_shortage.get(sid) if action == DROPOFF else book.first_full.get(sid)
        return self.planner.window_end if d is None else d


def solution_from_routes(routes: list[dict[str, Any]]) -> Solution:
    """把已有路线（如最近邻结果）转成访问列表，unload 停靠不计入。"""
    out = []
    for route in routes:
        seen, visits = set(), []
        for stop in route["stops"]:
            v = (stop["station_id"], stop["action"])
            if stop.get("reason") != "unload" and v not in seen:
                seen.add(v)
                visits.append(v)
        out.append(tuple(visits))
    return tuple(out)


# ---------------------------------------------------------------- 破坏算子

def _positions(solution: Solution) -> list[tuple[int, int]]:
    return [(i, j) for i, route in enumerate(solution) for j in range(len(route))]


def _remove(solution: Solution, picked: list[tuple[int, int]]) -> tuple[Solution, list[Visit]]:
    drop = set(picked)
    removed = [solution[i][j] for i, j in sorted(picked)]
    kept = tuple(tuple(v for j, v in enumerate(route) if (i, j) not in drop) for i, route in enumerate(solution))
    return kept, removed


def random_removal(problem, solution, q, rng):
    pos = _positions(solution)
    return _remove(solution, rng.sample(pos, min(q, len(pos))))


def worst_removal(problem, solution, q, rng, power=3):
    """按“移除后目标增幅”从小到大排序，用 y^power 偏向最差的访问（Ropke & Pisinger 的随机化）。"""
    picked = []
    current = solution
    for _ in range(min(q, len(_positions(solution)))):
        base = problem.cost(current)
        pos = _positions(current)
        ranked = sorted(pos, key=lambda p: (problem.cost(_remove(current, [p])[0]) - base, p))
        choice = ranked[int(rng.random() ** power * len(ranked))]
        picked.append(current[choice[0]][choice[1]])
        current = _remove(current, [choice])[0]
    return current, picked


def related_removal(problem, solution, q, rng):
    """以随机访问为种子，按 行驶时间 + |截止时刻差| 移除最相近的若干访问。"""
    pos = _positions(solution)
    if not pos:
        return solution, []
    seed = rng.choice(pos)
    sv = solution[seed[0]][seed[1]]

    def relatedness(p):
        v = solution[p[0]][p[1]]
        return (problem.travel(sv[0], v[0]) + abs(problem.deadline(sv) - problem.deadline(v)), p)
    picked = sorted(pos, key=relatedness)[:min(q, len(pos))]
    return _remove(solution, picked)


# ---------------------------------------------------------------- 修复算子

def _insert(solution: Solution, i: int, j: int, visit: Visit) -> Solution:
    route = list(solution[i])
    route.insert(j, visit)
    return tuple(tuple(route) if k == i else r for k, r in enumerate(solution))


def _pool(problem: RoutingProblem, solution: Solution, removed: list[Visit], rng, extra: int = 2) -> list[Visit]:
    """待插入：被移除的访问 + 少量尚未出现在解中的候选访问（随机抽取）。"""
    used = {v for route in solution for v in route}
    items = [v for v in removed if v not in used]
    unused = [v for v in problem.candidates if v not in used and v not in items]
    items += rng.sample(unused, min(extra, len(unused)))
    return items


def _best_insertions(problem, solution, visit):
    """返回每辆车的最佳插入 (cost, i, j)。"""
    best = []
    for i, route in enumerate(solution):
        best.append(min((problem.cost(_insert(solution, i, j, visit)), i, j) for j in range(len(route) + 1)))
    return sorted(best)


def greedy_insertion(problem, solution, removed, rng):
    items = _pool(problem, solution, removed, rng)
    while items:
        base = problem.cost(solution)
        options = [(_best_insertions(problem, solution, v)[0], k) for k, v in enumerate(items)]
        (cost, i, j), k = min(options)
        visit = items.pop(k)
        if cost < base - 1e-9:
            solution = _insert(solution, i, j, visit)
    return solution


def regret_insertion(problem, solution, removed, rng):
    items = _pool(problem, solution, removed, rng)
    while items:
        base = problem.cost(solution)
        scored = []
        for k, v in enumerate(items):
            ins = _best_insertions(problem, solution, v)
            regret = (ins[1][0] - ins[0][0]) if len(ins) > 1 else 0.0
            scored.append((-regret, ins[0][0], k, ins[0]))
        _, cost, k, (_, i, j) = min(scored)
        visit = items.pop(k)
        if cost < base - 1e-9:
            solution = _insert(solution, i, j, visit)
    return solution


DESTROY: list[tuple[str, Callable]] = [("random", random_removal), ("worst", worst_removal),
                                       ("related", related_removal)]
REPAIR: list[tuple[str, Callable]] = [("greedy", greedy_insertion), ("regret2", regret_insertion)]


# ---------------------------------------------------------------- 主循环

def _roulette(weights: list[float], rng: random.Random) -> int:
    r = rng.random() * sum(weights)
    for k, w in enumerate(weights):
        r -= w
        if r <= 0:
            return k
    return len(weights) - 1


def solve(problem: RoutingProblem, initial: Solution, seed: int, max_iterations: int = 100,
          time_limit_ms: float | None = None, max_remove: int = 3, remove_fraction: float = 0.4) -> tuple[Evaluation, dict[str, Any]]:
    rng = random.Random(seed)
    current = best = problem.evaluate(initial)
    initial_cost = current.cost["total"]
    # 初温：使目标差 5% 的劣解以 0.5 的概率被接受
    temperature = max(1e-6, 0.05 * initial_cost / math.log(2)) if initial_cost > 0 else 1.0
    w_destroy, w_repair = [1.0] * len(DESTROY), [1.0] * len(REPAIR)
    s_destroy, s_repair = [0.0] * len(DESTROY), [0.0] * len(REPAIR)
    n_destroy, n_repair = [0] * len(DESTROY), [0] * len(REPAIR)
    history = []
    start = time.perf_counter()
    iterations = 0
    for it in range(max_iterations):
        if time_limit_ms is not None and (time.perf_counter() - start) * 1000 > time_limit_ms:
            break
        iterations = it + 1
        d, r = _roulette(w_destroy, rng), _roulette(w_repair, rng)
        # 移除个数：1..max(max_remove, 当前访问数×remove_fraction)，大邻域才能跳出“一车多站 vs 两车各一站”的局部最优
        size = len(_positions(current.solution)) + 1
        q = rng.randint(1, max(max_remove, math.ceil(size * remove_fraction)))
        partial, removed = DESTROY[d][1](problem, current.solution, q, rng)
        candidate = problem.evaluate(REPAIR[r][1](problem, partial, removed, rng))
        c_new, c_cur = candidate.cost["total"], current.cost["total"]
        score = 0.0
        if c_new < best.cost["total"] - 1e-9:
            best, current, score = candidate, candidate, SCORE_BEST
        elif c_new < c_cur - 1e-9:
            current, score = candidate, SCORE_BETTER
        elif c_new > c_cur + 1e-9 and rng.random() < math.exp(-(c_new - c_cur) / temperature):
            current, score = candidate, SCORE_ACCEPTED
        s_destroy[d] += score
        s_repair[r] += score
        n_destroy[d] += 1
        n_repair[r] += 1
        temperature *= COOLING
        history.append(best.cost["total"])
        if (it + 1) % SEGMENT == 0:
            for w, s, n in ((w_destroy, s_destroy, n_destroy), (w_repair, s_repair, n_repair)):
                for k in range(len(w)):
                    if n[k]:
                        w[k] = (1 - REACTION) * w[k] + REACTION * s[k] / n[k]
                    s[k], n[k] = 0.0, 0
    stats = {"iterations": iterations, "evaluations": problem.evaluations,
             "initial_cost": initial_cost, "best_cost": best.cost["total"],
             "destroy_weights": dict(zip([n for n, _ in DESTROY], w_destroy)),
             "repair_weights": dict(zip([n for n, _ in REPAIR], w_repair)),
             "history": history}
    return best, stats


# ---------------------------------------------------------------- 精确标尺（小规模）

def exhaustive(problem: RoutingProblem, max_visits: int | None = None) -> Evaluation:
    """枚举所有解（同一访问至多出现一次），返回目标最小者。只用于小规模算例计算最优性差距。

    规模：k 个候选访问分给 m 辆车的有序方案数约为 Σ (k!/(k-n)!) · C(n+m-1, m-1)，k≤6、m≤2 时可在秒级完成。
    """
    cands = problem.candidates
    m = len(problem.vehicles)
    limit = len(cands) if max_visits is None else min(max_visits, len(cands))
    best: Evaluation | None = None
    for n in range(limit + 1):
        for seq in itertools.permutations(cands, n):
            # 把有序序列切成 m 段（每辆车一段，可为空）
            for cuts in itertools.combinations_with_replacement(range(n + 1), m - 1):
                bounds = (0, *cuts, n)
                sol = tuple(tuple(seq[bounds[k]:bounds[k + 1]]) for k in range(m))
                ev = problem.evaluate(sol)
                if best is None or (ev.cost["total"], ev.solution) < (best.cost["total"], best.solution):
                    best = ev
    return best
