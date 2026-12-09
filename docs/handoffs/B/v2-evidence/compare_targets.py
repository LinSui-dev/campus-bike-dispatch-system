"""fluid-v2 与生灭过程目标库存的配对比较（同场景、同车数、同派车方法、同种子）。

用法（仓库根目录）：python docs/handoffs/B/v2-evidence/compare_targets.py <fluid结果.jsonl> <生灭结果.jsonl>
"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
from app.experiments.inference import holm, mean_ci, paired_t, wilcoxon_signed_rank

def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.startswith("{")]
fluid, bd = load(sys.argv[1]), load(sys.argv[2])
NAME = {"pair_min_cost_flow": "单段配对", "nearest_neighbor": "最近邻", "alns": "ALNS"}
key = lambda r: (r["events"], r["trucks"], r["method"], r["seed"])
F = {key(r): r for r in fluid if r["method"] in NAME}
B = {key(r): r for r in bd}
print(f"fluid {len(F)} 次，生灭 {len(B)} 次，生灭检查报错 {sum(bool(r['check_errors']) for r in bd)}")
for ev, label in ((True, "场景①：加压+活动+修路"), (False, "场景②：高峰加压 ×3")):
    for tr in (1, 2):
        print(f"\n### {label}，{tr} 辆调度车")
        print("| 派车方法 | fluid-v2 成功率 | 生灭过程 成功率 | 差（百分点）[95% CI] | t 检验 p（Holm） | Wilcoxon p（Holm） | 生灭更好/持平/更差 | 满站 站·分 fluid→生灭 | 调车 车·km fluid→生灭 |")
        print("|---|---|---|---|---|---|---|---|---|")
        res = []
        for m in NAME:
            seeds = sorted(s for (e, t, mm, s) in B if (e, t, mm) == (ev, tr, m) and (ev, tr, m, s) in F)
            if not seeds:
                continue
            xf = [F[(ev, tr, m, s)]["success_rate"] * 100 for s in seeds]
            xb = [B[(ev, tr, m, s)]["success_rate"] * 100 for s in seeds]
            res.append((m, seeds, xf, xb, paired_t(xb, xf), wilcoxon_signed_rank(xb, xf)))
        pt = holm([r[4]["p"] for r in res]); pw = holm([r[5]["p"] for r in res])
        for (m, seeds, xf, xb, t, w), a, b in zip(res, pt, pw):
            cf, cb = mean_ci(xf), mean_ci(xb)
            wins = sum(y > x for x, y in zip(xf, xb)); ties = sum(y == x for x, y in zip(xf, xb))
            avg = lambda d, k: sum(d[(ev, tr, m, s)][k] for s in seeds) / len(seeds)
            print(f"| {NAME[m]} | {cf['mean']:.2f}% [{cf['low']:.2f}, {cf['high']:.2f}] | {cb['mean']:.2f}% [{cb['low']:.2f}, {cb['high']:.2f}] "
                  f"| {t['mean']:+.2f} [{t['low']:+.2f}, {t['high']:+.2f}] | {a:.3g} | {b:.3g} | {wins}/{ties}/{len(seeds)-wins-ties} "
                  f"| {avg(F,'full_station_min'):.0f}→{avg(B,'full_station_min'):.0f} | {avg(F,'bike_km'):.0f}→{avg(B,'bike_km'):.0f} |")
