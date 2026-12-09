import json, sys
sys.path[:0] = ["/Users/jarrite/school/smartTransport-class/campus-bike-dispatch-system", "/Users/jarrite/school/smartTransport-class/campus-bike-dispatch-system/backend"]
from app.experiments.inference import mean_ci, paired_t, wilcoxon_signed_rank, holm
rows = [json.loads(l) for l in open(sys.argv[1]) if l.startswith("{")]
bad = [l for l in open(sys.argv[1]) if not l.startswith("{")]
print(f"{len(rows)} 次成功，{len(bad)} 次异常，检查报错 {sum(bool(r['check_errors']) for r in rows)}")
NAME = {"none": "不调度", "pair_min_cost_flow": "单段配对", "nearest_neighbor": "最近邻", "alns": "ALNS"}
def series(ev, tr, m, key="success_rate"):
    g = {r["seed"]: r for r in rows if r["events"] == ev and r["method"] == m and (m == "none" or r["trucks"] == tr)}
    return g
for ev, label in ((True, "场景①：加压+活动+修路（需求×2，≈2000 次/天）"), (False, "场景②：高峰加压（需求×3，≈2900 次/天）")):
    for tr in (1, 2):
        print(f"\n### {label}，{tr} 辆调度车")
        data = {m: series(ev, tr, m) for m in NAME}
        seeds = sorted(set.intersection(*(set(d) for d in data.values())))
        print(f"配对种子数 {len(seeds)}")
        print("| 方法 | 借车成功率 均值 [95% 置信区间] | 满站时长 站·分 | 调度车 车·km |")
        print("|---|---|---|---|")
        for m, d in data.items():
            ci = mean_ci([d[s]["success_rate"] * 100 for s in seeds])
            fm = mean_ci([d[s]["full_station_min"] for s in seeds])["mean"]
            km = mean_ci([d[s]["bike_km"] for s in seeds])["mean"]
            print(f"| {NAME[m]} | {ci['mean']:.2f}% [{ci['low']:.2f}, {ci['high']:.2f}] | {fm:.0f} | {km:.0f} |")
        pairs = [("alns", "nearest_neighbor"), ("alns", "pair_min_cost_flow"), ("nearest_neighbor", "pair_min_cost_flow"),
                 ("pair_min_cost_flow", "none")]
        res = []
        for a, b in pairs:
            xa = [data[a][s]["success_rate"] * 100 for s in seeds]; xb = [data[b][s]["success_rate"] * 100 for s in seeds]
            t = paired_t(xa, xb); w = wilcoxon_signed_rank(xa, xb)
            wins = sum(x > y for x, y in zip(xa, xb)); ties = sum(x == y for x, y in zip(xa, xb))
            res.append((a, b, t, w, wins, ties))
        adj_t = holm([r[2]["p"] for r in res]); adj_w = holm([r[3]["p"] for r in res])
        print("\n| 比较 | 成功率差（百分点）[95% CI] | 配对 t 检验 p（Holm） | Wilcoxon p（Holm） | 前者更好/持平/更差（种子数） |")
        print("|---|---|---|---|---|")
        for (a, b, t, w, wins, ties), pt, pw in zip(res, adj_t, adj_w):
            print(f"| {NAME[a]} − {NAME[b]} | {t['mean']:+.2f} [{t['low']:+.2f}, {t['high']:+.2f}] | {pt:.3g} | {pw:.3g} | {wins}/{ties}/{len(seeds)-wins-ties} |")
