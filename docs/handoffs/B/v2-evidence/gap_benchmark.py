"""ALNS 最优性差距：随机小算例（4 站、2 车、车容量 8），穷举求精确最优，对比最近邻与 ALNS（100 轮）。

用法（仓库根目录）：python docs/handoffs/B/v2-evidence/gap_benchmark.py
"""
import copy, random, statistics, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.dispatch import alns
from app.dispatch.routing import build_nearest_neighbor, plan_cost
from backend.tests.owner_b.test_routing import cursor, make_planner

for seed in (42, 7):
    gaps, nn_gaps, miss, t_ex, t_al = [], [], [], [], []
    for k in range(60):
        rng = random.Random(k)
        spec = {}
        for sid in "ABCD":
            if rng.random() < 0.5:
                spec[sid] = {"cap": 20, "stock": 10, "surplus": rng.randint(2, 8)}
            else:
                spec[sid] = {"cap": 20, "stock": 0, "deficit": rng.randint(2, 8),
                             "short": rng.choice([300, 600, 900, 1500])}
        vs = [cursor("v1", at=rng.choice("ABCD"), cap=8), cursor("v2", at=rng.choice("ABCD"), cap=8)]
        t = time.perf_counter(); ex = alns.exhaustive(alns.RoutingProblem(make_planner(spec), vs)); t_ex.append(time.perf_counter() - t)
        opt = ex.cost["total"]
        p = make_planner(spec); cs = copy.deepcopy(vs); build_nearest_neighbor(p, cs)
        routes = [p.to_route(c) for c in cs]; nn = plan_cost(p.book, routes)["total"]
        t = time.perf_counter()
        best, _ = alns.solve(alns.RoutingProblem(make_planner(spec), vs), alns.solution_from_routes(routes), seed, 100)
        t_al.append(time.perf_counter() - t)
        gap = (best.cost["total"] - opt) / opt * 100 if opt else 0.0
        gaps.append(gap); nn_gaps.append((nn - opt) / opt * 100 if opt else 0.0)
        if gap > 1e-6:
            miss.append((k, opt, best.cost["total"]))
    print(f"ALNS 种子 {seed}：60 个算例达最优 {sum(g < 1e-6 for g in gaps)}/60，平均差距 {statistics.mean(gaps):.2f}%，"
          f"最大 {max(gaps):.1f}%；最近邻达最优 {sum(g < 1e-6 for g in nn_gaps)}/60，平均差距 {statistics.mean(nn_gaps):.1f}%；"
          f"穷举 {1000*statistics.mean(t_ex):.0f}ms，ALNS {1000*statistics.mean(t_al):.0f}ms；未达最优 (算例, 最优, ALNS) {miss}")
