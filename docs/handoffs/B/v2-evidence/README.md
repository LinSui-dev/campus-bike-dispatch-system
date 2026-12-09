# B v2 正式统计实验证据（2026-12-09）

- 组合环境：A `origin/feat/a-v2`（8aede32）+ D `origin/feat/d-v2` 的 `backend/app/network`、`data/campus` + B 当前分支的 `backend/app/dispatch`。
  组合只在临时 worktree 中进行，未合入本分支。
- 运行：`python e2e_day.py <worktree> <method> <seed> <plain|events> 30 mult=<k> base=0.1 trucks=<n>`；任务清单 `formal-jobs.txt`（420 次）。
- 需求加压只在实验脚本中进行，未修改 D 的数据：`mult` 放大所有 OD 速率；`base=0.1` 把倍率为 0 的课间时段补为该 OD 高峰倍率的 10%。
  事件（体育场入场/散场提前 1 小时预告、16:00–16:30 突发修路）来自 D 的 `event-examples-draft.json`，额外需求未随 `mult` 放大。
- 统计：`analyze.py` 使用 `backend/app/experiments/inference.py`（95% t 置信区间、配对 t、Wilcoxon 符号秩、Holm 校正）。
  同一种子下各方法面对完全相同的借车请求（A 按种子预生成），因此按种子配对比较。
- 原始结果 `formal-30seeds.jsonl`，汇总 `formal-30seeds-report.md`。ALNS 每次规划 30 轮迭代、满站权重 20。
- ALNS 最优性差距：`gap_benchmark.py`（仓库根目录运行，约 1 秒），输出 `gap-benchmark.txt`。`analyze.py` 用相对路径定位仓库。
- 目标库存对比：`birth-death-jobs.txt`（360 次，参数加 `target=birth-death`，容许度 0.3），原始结果 `birth-death-30seeds.jsonl`；
  与 `formal-30seeds.jsonl` 中同场景、同车数、同派车方法、同种子的 fluid-v2 结果配对：`compare_targets.py` → `birth-death-vs-fluid-report.md`。
