# 成员B v2 预测、多站派车与实验模块交接报告

## 1 身份与范围

- 成员、模块：B，预测（fluid-v2 扩展）、有限车队多站派车、ALNS、统计实验。
- 状态：**ready（v2 任务书第 2 节必做部分 + 3.1 + 3.2 + 3.3 的推断与正式实验）**；accepted 由 E 确认。
- 分支：`feat/b-dispatch`。公共基线：`main` f2ef64e（先快进合入 main，无冲突）。
  被测代码提交：`96d0ad7` 之后的本报告所在提交（报告与证据同提交，最终 HEAD 见推送消息）。
- 远程：https://github.com/LinSui-dev/campus-bike-dispatch-system/tree/feat/b-dispatch
- 依据：`docs/handoffs/B/v2-B任务书.md`、AGENTS.md、docs/06、docs/09、A 的 `feat/a-v2` 交接与契约草案。
- **本次范围**：任务书 2.1（两份提案）、2.2、2.3、2.4 全部用例、2.5、2.6；3.0、3.1（ALNS + 穷举精确解）；
  3.2 生灭过程最优库存（可选目标库存方法）；3.3 的置信区间、配对检验和 30 种子正式实验；与 A v2 执行器的适配层。
- **明确未包含**：`runner.py` 的 v2 维度（正式实验用证据脚本在组合环境中运行，见第 4 节）；
  3.3 中的车容量 10/30、去预测/去截止时刻消融（未执行）；公共 v2 契约冻结（E）。

## 2 成果与入口

### 2.1 修改文件（全部在 B 写入范围内）

| 文件 | 内容 |
|---|---|
| `backend/app/dispatch/forecast.py` | `StationForecast` 新增 `first_shortage_sec`、`first_full_sec`、`max_level`、逐步库存轨迹 `path`；`unreachable_od="skip"` 时跳过不可达 OD（默认仍按 v1 报错） |
| `backend/app/dispatch/routing.py`（新） | 路网时间查询 `RouteOracle`（缓存、可见封路、按出发时刻的 A 路网视图）；站点账本 `StationBook`（共享余量、预计库存、硬上限）；`Planner.add_stop`（时间、截断、扣减）；单段基线 `build_pair_routes`；最近邻 `build_nearest_neighbor`；目标函数 `plan_cost`；独立可行性检查 `check_routes` |
| `backend/app/dispatch/alns.py`（新） | ALNS：3 种破坏、2 种修复、自适应权重、模拟退火；小规模穷举 `exhaustive` |
| `backend/app/dispatch/route_planner.py`（新） | `plan_routes(context, network) -> RoutePlan`：事件可见性、活动 OD 窗口、封路、锁定停靠点、方法分派 |
| `backend/app/dispatch/birth_death.py`（新） | 生灭过程不满意度 F(x)（均匀化 + 逆向价值迭代）、最优库存与可接受区间 |
| `backend/app/dispatch/supply_demand.py` | `target_method="birth-death"`：`station_supply_demand_bd`（缺口 / 溢出 / 可给出量）；默认仍为 fluid-v2 |
| `backend/app/dispatch/v2_adapter.py`（新） | 接 A 的 `CampusFlowEngine(planner=...)`：`make_engine_planner`、`V2DispatchService` |
| `backend/app/dispatch/service.py` | 新增 `DispatchService.plan_routes`；v1 `estimate`、`plan` 不变 |
| `backend/app/experiments/inference.py`（新） | 95% t 置信区间、配对 t、Wilcoxon 符号秩、Holm 校正（仅标准库） |
| `backend/tests/owner_b/` | `graph_network.py`（可封路小图替身）、`test_routing.py`、`test_route_planner.py`、`test_alns.py`、`test_v2_adapter.py`、`test_inference.py`；`test_forecast.py` 新增 1 项 |
| `docs/integration/requests/B-v2预测与多站派车接口.md`、`B-v2算法补充.md` | 契约提案与算法补充告知 |
| `docs/handoffs/B/v2-evidence/` | 正式实验原始数据、汇总、脚本、最优性差距输出 |

### 2.2 入口

```python
from app.dispatch import DispatchService
plan = DispatchService().plan_routes(context, network)   # 提案中的 DispatchContext -> RoutePlan
# context = {state, scenario, params, fleet[{id,capacity,station_id,available_sec,load,locked_stop}],
#            events[...], method: none|pair_greedy|pair_min_cost_flow|nearest_neighbor|alns, seed}
# plan = {estimator_version, method, now_sec, horizon_sec, stations[{station_id,supply,demand,overflow,
#         first_shortage_sec,first_full_sec}], routes[{vehicle_id,start_*,stops[{seq,station_id,action,quantity,
#         reason,eta_sec,depart_sec,load_after,deadline_sec,late_sec}],end_load}], unassigned, objective, search?}

# 接 A 的 v2 执行器（A 内部草案，未冻结）
from app.dispatch.v2_adapter import make_engine_planner, V2DispatchService
engine = CampusFlowEngine(run_id, config, query, V2DispatchService(),
                          options={"auto_dispatch": True, "vehicles": [...]},
                          planner=make_engine_planner("alns", seed=42))
```

新增参数（均有默认值，提案待 E 冻结）：`handling_sec_per_bike`（plan_routes 默认 30，适配层默认 6 与 A 一致）、
`route_method`、`alns_max_iterations`（100）、`overflow_weight`（20）、`unreachable_od`（v2 内部用）、
`target_method`（`fluid-v2` 默认 / `birth-death`）、`bd_tolerance`（0.3）。`birth-death` 时 SupplyDemand 行多出
`target_low`、`target_high`、`excess`、`unsatisfaction_now`、`unsatisfaction_best`，`estimator_version="birth-death-v1"`（v1 默认路径不变）。
contracts/ 未修改，仍为 1.1.0。

### 2.3 关键规则（可手算）

- 行驶：`max(step, ceil(距离/速度/step)·step)`；装卸：`ceil(数量×每辆秒数/step)·step`；`eta = 上站离开 + 行驶`，`离开 = eta + 装卸`。
- 截断：取车 ≤ min(车上空间, 剩余盈余, 到站后任何时刻的预计库存)；送车 ≤ min(车上载量, 剩余缺口, 到站后任何时刻的预计空位)；
  接 A 时再叠加“当前库存/空位 − 已承诺”的硬上限和每批 `max_dispatch` 取车预算。
- 截止：送车 = 首次缺车时刻（需求水位首次 < 0），取车 = 首次满站时刻（水位首次 > 容量）；`late_sec = max(0, eta − 截止)`。
- 目标：缺口未补每辆 100 + 满站未腾每辆 20 + 晚到每辆·分钟 1 + 行驶每车·分钟 1 + 末尾带载每辆 100。
- 生灭过程：第 k 步借车 λ_k、还车 μ_k 取 fluid 推演的本步潜在借车与计划还车；F(x) = 从库存 x 出发窗口内期望借车失败 + 还车失败；
  x* = argmin F，区间 [low, high] = {F ≤ F* + 0.3}；缺口 = low − 当前，溢出 = 当前 − high，可给出量 = 当前 − max(low, 安全库存)。
- 确定性：所有排序带站点/车辆 id；ALNS 只用 `random.Random(seed)`，验收调用只用迭代上限。

### 2.4 与任务书 / docs/06 的差异（需 E、F 知悉）

1. 首次缺车定义为水位 **< 0**（真正开始借不到车），不是任务书写的“低于安全线”：安全线是保守余量，用它当截止时刻会把大量站点误判为晚到。
2. 满站扣分默认 20（缺车 100）：组内判断校园满站时车可在站旁停放，影响小于借不到车但仍需控制。权重对比见第 4 节。
3. 精确解用穷举而非 MIP：不新增 OR-Tools/PuLP 依赖；规模限于 4 站 2 车（任务书建议 5～8 站），已如实标注。
4. 最近邻只在存在缺口时取车，不处理纯满站；单段基线受 `max_dispatch` 约束，最近邻/ALNS 在独立调用时不受（接 A 时三者都受）。

### 2.5 忙碌车辆排队（回应 E 审计偏差 1：“车辆全忙时不会自动排入后续路线”）

原适配层只给空闲车规划，车辆全忙时返回空列表，A 的队列始终为 0，不满足 docs/14 第 33 行“车辆全忙时新需求排入后续路线”。

**新规则（只改 `v2_adapter.py`，A 的代码和契约不变）**：每次检查规划两类车：

1. 空闲、无路线、无载货、没有排队路线的车：从当前站、当前时刻出发（原行为）；
2. 正在执行路线（空驶、载货、装车、卸车）、没有排队路线、未受阻，且预计在下一次检查之前跑完的车：
   从当前路线最后一站、预计结束时刻出发，空车起步。路线指定 `vehicle_id` 提交，进入 A 的队列，由 A 的 `_assign` 在该车跑完当前路线后接上。

- 预计结束时刻 = 最后一站计划到站 + 最后一站数量 × 每辆装卸秒数 + 当前停靠点已产生的延误（行驶中按本段 `due_sec`，装卸中按实际 `arrival_sec`，与计划到站比较）。没有计划到站时刻的路线（如手动提交）不估计，该车本轮不规划。
- 检查间隔取 A 快照 `state.context.check_interval_sec`，缺省 900。预计晚于下一次检查才结束的车不规划，留给下一次检查用更新的状态安排，减少排队路线过时（A 没有取消排队路线的接口）。
- A 的提交校验按“当前库存/空位 − 已承诺”计算，排队路线同样受适配层的硬上限约束，不会被整批拒收；代价是排队路线不会计划去取“将来才还到该站的车”。
- `make_engine_planner(..., queue_busy=False)` 保留旧行为，供对照。

**真实执行器验证**（集成分支 `origin/test/e-integration` 7624de0 的临时 worktree，只替换本文件；原始输出与脚本见 `v2-evidence/queue-busy-compare.txt`、`queue_busy_compare.py`）。下表 greedy 对应适配层的 `nearest_neighbor`，min_cost_flow 对应 `pair_min_cost_flow`：

| 条件 | 策略 | 借车失败（旧 → 新） | 缺车站·分钟（旧 → 新） | 排队路线 |
|---|---|---|---|---|
| 1 倍需求，max_dispatch=20，种子 42 | 两种 | 41 → 41；28 → 28 | 53.75 → 53.75；16.55 → 16.55 | 0 |
| 3 倍需求，max_dispatch=60，种子 42–46 均值 | greedy | 36.8 → 28.2 | 25.6 → 14.3 | 每次 1～7 条 |
| 同上 | min_cost_flow | 66.8 → 51.8 | 85.8 → 54.6 | 每次 8～10 条 |

- 基线全天结果完全不变：全天 62 次检查中只有 4 次遇到忙碌车，且另一辆都空闲，可由空闲车承担；两车空闲时间占 87%～88%，车队不是瓶颈。所以 E 观察到的“queue 始终为 0”在基线参数下本身合理，新规则只在车队成为瓶颈时生效。
- 高需求下 10 组中 8 组改善、1 组持平（greedy 种子 43）、1 组借车失败变多（min_cost_flow 种子 42：70 → 80，缺车分钟基本不变 99.32 → 99.2）。只有 5 个种子，未做显著性检验。
- 所有运行均 completed，取车量 = 送车量。

## 3 安装与复现

```powershell
# 工作目录：干净 clone 的仓库根目录；Python 3.12
git clone --branch feat/b-dispatch https://github.com/LinSui-dev/campus-bike-dispatch-system.git campus-B
cd campus-B
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-lock.txt
$env:PYTHONPATH='.;backend'
.\.venv\Scripts\python.exe -m pytest backend/tests/owner_b -q
.\.venv\Scripts\python.exe -m pytest backend/tests tests/integration -q
# ALNS 最优性差距（约 1 秒）
.\.venv\Scripts\python.exe docs/handoffs/B/v2-evidence/gap_benchmark.py
# 由原始数据重算正式实验汇总（应与 formal-30seeds-report.md 一致）
.\.venv\Scripts\python.exe docs/handoffs/B/v2-evidence/analyze.py docs/handoffs/B/v2-evidence/formal-30seeds.jsonl
```

重跑正式实验需要 A/D 的 v2 代码（尚未合入 main），在独立 worktree 中组合，不影响本分支：

```powershell
git fetch origin
git worktree add ..\bike-e2e origin/feat/a-v2
cd ..\bike-e2e
git checkout origin/feat/d-v2 -- backend/app/network data/campus
git checkout origin/feat/b-dispatch -- backend/app/dispatch
# 单次：方法 种子 plain|events ALNS迭代 mult= base= trucks=
..\campus-B\.venv\Scripts\python.exe ..\campus-B\docs\handoffs\B\v2-evidence\e2e_day.py . alns 1 events 30 mult=2 base=0.1 trucks=1
# 全部 420 次见 formal-jobs.txt（每行一组参数；6 进程并行约 45 分钟）
cd ..\campus-B; git worktree remove ..\bike-e2e
```

## 4 验收证据

### 4.1 任务书 2.4 用例（全部为 3～5 站、1～2 车的手算例）

| 用例 | 测试 | 预期 | 实际 |
|---|---|---|---|
| 车队空闲 | `test_routing::test_idle_fleet_arrives_before_shortage`、`test_route_planner::test_announced_dispersal_triggers_restock_before_shortage` | 送车 eta 540 < 首次缺车 720 | 通过 |
| 车队全忙 | `test_routing::test_busy_fleet_is_late` | t=900 才空闲，eta 1320，晚到 720 秒 | 通过 |
| 多站载量 | `test_multi_stop_load_never_exceeds_capacity`、`test_route_time_hand_calculation` | 载量全程 0..10，先取后送，时刻 120/240/360/480 | 通过 |
| 数量截断 | `test_quantities_truncated_by_stock_and_free_docks` | 名义盈余 8 只取 2；空位剩 1 只送 1 | 通过 |
| 不可达/修路 | `test_unreachable_station_is_skipped_not_error`、`test_closure_forces_detour_while_active` | 跳过断开站；封路期绕行 5 步，解封后 2 步；断开返回不可达 | 通过 |
| 重规划 | `test_replanning_keeps_locked_stop_and_unloads_carried_bikes`、`test_loaded_vehicle_unloads_first` | 锁定停靠点不输出且从余量扣除；车上 6 辆先送出 | 通过 |
| 预告活动 | `test_announced_dispersal_triggers_restock_before_shortage`、`test_announced_arrival_triggers_clearing_before_full` | 散场前补 13 辆；入场前腾位，取车不晚于首次满站 | 通过 |
| 突发事件 | `test_sudden_event_invisible_until_it_starts`、`test_visibility_rules`、`test_closures_only_when_visible` | 生效前缺口 3、无截止；生效后缺口增大 | 通过 |
| 不重复占用 | `test_no_double_occupancy_across_vehicles`、`test_every_method_feasible` | 两车合计取车 ≤ 盈余 5；无重复取车再卸回 | 通过 |
| 确定性 | `test_nearest_neighbor_deterministic`、`test_deterministic_and_input_unchanged_and_fleet_order_irrelevant`、`test_alns_reproducible_and_not_worse_than_initial` | 多次调用、车辆顺序颠倒结果相同，输入不变 | 通过 |
| 2.2 窗口跨时段 | `test_full_day_window_crosses_period_boundary` | 跨 08:00 边界借车 79 | 通过 |
| 2.2 截止时刻 | `test_first_shortage_and_full_hand_calculation` | 首次缺车 720，首次满站 780 | 通过 |
| A 适配 | `test_v2_adapter.py` 11 项 | A 草案格式、承诺扣除、硬上限与预算、修路 OD 跳过；忙碌车辆排队（见 2.5） | 通过 |
| 忙碌车辆排队 | `test_route_end_hand_calculation`、`test_busy_vehicle_finishing_before_next_check_gets_queued_route`、`test_busy_vehicle_not_queued_when_finishing_after_next_check_or_blocked`、`test_idle_and_busy_vehicles_planned_together_without_double_claims`、`test_old_behaviour_available_for_comparison` | 按时 240+5×6=270；晚到 100 秒顺延到 370；270 < 900 时从 A、270 秒出发规划指定 t1 的路线；晚于下次检查、受阻、已有排队时不规划 | 通过 |

### 4.2 ALNS 与精确解（`v2-evidence/gap-benchmark.txt`）

60 个随机算例（4 站、2 车）：ALNS 57/60（种子 42）和 58/60（种子 7）达到穷举最优，平均差距 0.85% / 0.82%；
未达最优的算例绝对差 1～2（约 1～2 分钟行驶），其中一例最优值仅 4，相对差显示为 50%。最近邻 40/60 达最优，平均差距 11.1%。
`test_alns_matches_exhaustive_optimum_on_small_instance` 对固定算例断言差距为 0。

### 4.3 正式实验（`v2-evidence/formal-30seeds-report.md`）

组合环境：A `feat/a-v2`（8aede32）执行器 + D `feat/d-v2` 路网和全天场景 + B。全天 930 分钟，每 15 分钟自动检查（62 次），
调度车容量 20。需求加压只在脚本中（`mult` 放大 OD 速率，`base=0.1` 把课间零需求补为高峰倍率 10%），未改 D 数据。
每组 30 个种子，同种子请求相同，配对比较；420 次全部完成，A 未拒收任何一批路线。

借车成功率（均值 [95% 置信区间]）：

| 方法 | ①加压+活动+修路，1 车 | ①，2 车 | ②高峰 ×3，1 车 | ②，2 车 |
|---|---|---|---|---|
| 不调度 | 84.27% [83.70, 84.83] | 同左 | 84.22% [83.52, 84.92] | 同左 |
| 单段配对（最小费用流） | 96.08% [95.74, 96.43] | 98.04% [97.83, 98.25] | 96.35% [96.06, 96.65] | 98.77% [98.62, 98.91] |
| 最近邻 | 97.64% [97.39, 97.90] | 98.40% [98.22, 98.58] | 97.56% [97.25, 97.86] | 99.38% [99.24, 99.53] |
| ALNS（满站权重 20） | 97.20% [96.92, 97.47] | 98.47% [98.30, 98.64] | 97.74% [97.52, 97.96] | 99.43% [99.33, 99.54] |

配对检验（Holm 校正后，t 与 Wilcoxon 结论一致）：调度 vs 不调度 +11.8～+14.5 个百分点（30/30 种子）；
最近邻、ALNS 均显著优于单段配对（+0.4～+1.6）；**ALNS vs 最近邻在 3 组不显著，场景①1 车时显著低 0.44**。
满站时长（站·分钟）ALNS 268～541，最近邻 1282～1518，约为后者的 1/3～1/5；代价是调度车行驶更多。
此前 3 种子的满站权重对比（100/50/20/0）：权重越低借车失败越少、满站时长越高，0 时满站时长回到基线水平。

### 4.4 生灭过程最优库存（`v2-evidence/birth-death-vs-fluid-report.md`）

- 正确性：只有借车 / 只有还车时 F(x) 与泊松解析解 E[max(0, N−x)] 一致到 1e-9；借还都有时与 4000 次随机模拟相差 < 0.1
  （`test_birth_death.py`；单独试算 2 万次时相差 < 0.02）。容量 60、30 段计算约 9 毫秒。
- 正式对比：同上两个场景 × 1～2 车 × 3 种派车方法 × 30 种子，与 fluid-v2 按种子配对（360 + 360 次）。
  **借车成功率生灭过程没有更好**：12 组差值 −0.11～−0.44 个百分点，Holm 校正后 9 组不显著；
  场景②1 车的最近邻（−0.44）、ALNS（−0.40）显著更低，场景①2 车单段配对仅 Wilcoxon 显著（−0.17）。
  **配合 ALNS 时满站时长下降 21%～52%**（541→428、268→181、505→363、268→128 站·分），调度车行驶略增；
  单段配对与最近邻不处理溢出，满站时长基本不变、行驶略减。
- 解读（供论文，未做额外验证）：生灭模型只看 30 分钟窗口且容许区间较宽，提前补车少于 fluid-v2 的“水位最低点 + 安全余量”；
  它对溢出的显式建模与 ALNS 的满站目标叠加，满站改善明显。容许度只用了 0.3 一档，未调参。

### 4.5 测试统计

- owner_b：561 通过（supply_demand 33、strategies 417、forecast 22、runner 23、routing 13、route_planner 16、alns 10、v2_adapter 6、inference 10、birth_death 11）。
- 全仓 `backend/tests` + `tests/integration`：681 通过，0 失败（1 条既有 TestClient 弃用警告）。
- 替身：`graph_network.py`（小图，可封边）与 `test_v2_adapter.py` 中的 A 草案格式视图；生产代码不导入测试代码，不导入 A、D 代码。
- 未接入：A/D v2 未合入 main，正式实验只在临时组合环境中完成，不等于 E 的系统验收。

## 5 依赖与集成

- 需要 A：`feat/a-v2` 的 `CampusFlowEngine(planner=...)`；需要 D：`route_with_closures` 及全天场景/事件样例。
- 契约提案：`B-v2预测与多站派车接口.md`（第 8 节为与 A 草案的对接方式）、`B-v2算法补充.md`，状态 proposed，待 E 冻结。
- 待确认：装卸秒数放进 planner 可见的 params；忙碌车辆是否通过 A 的 `replan` 重规划（B 的 `plan_routes` 已支持锁定停靠点，适配层目前只给空闲车规划）。
- E 复验顺序：owner_b 测试 → `gap_benchmark.py` → `analyze.py` 重算汇总 → 组合环境抽样重跑若干行 `formal-jobs.txt`，比对 JSON 行。
- DB/数据：无变化。

## 6 限制与未完成项

| 问题 | 复现 | 影响 | 责任人 | 下一步 |
|---|---|---|---|---|
| 生灭过程目标在成功率上未优于 fluid-v2 | 4.4 | 默认保持 fluid-v2；生灭过程作为对照与满站改进方法 | B | 可做容许度敏感性（0.1/0.3/1.0） |
| 生灭过程把已知在途骑行也当作泊松到达，速率取自 fluid 推演 | 2.3 | 近似；窗口外需求不计 | B/F | 论文注明 |
| ALNS 在成功率上未胜过最近邻 | 4.3 表 | 论文需如实表述：ALNS 的优势在满站时长 | B/F | 可试更多迭代或按场景调权重 |
| ALNS 耗时：全天仿真 40～100 秒（30 轮/次） | `e2e_day.py ... alns` | 实验成本；实时界面无影响 | B | 必要时降迭代或并行 |
| 需求加压是实验假设 | README | 结论依赖合成需求强度 | B/D/F | 论文写明；可请 D 评估默认需求 |
| 引擎满站时还车改道/等待，未模拟“站旁停放” | A 引擎 | 满站影响可能被高估 | A/E | 如需要由 A 评估 |
| 计划 ETA 用步长取整，A 用整数秒 | 2.3 | ETA 偏保守，仅作参考 | A/B/E | 契约冻结时统一 |
| runner.py 未接 v2 维度 | — | 正式实验靠证据脚本 | B | A/D v2 合入后迁入 runner |
| 车容量 10/30、消融实验未做 | — | 第 5 章实验维度不全 | B | 按需补跑 |

## 7 给F的文档素材

- 问题模型：K 辆容量 Q 的调度车，站点有盈余（取车，截止 = 首次满站）或缺口（送车，截止 = 首次缺车），
  决策为每车有序停靠点及取送量；约束为载量 0..Q、取送不超过到站后的预计库存/空位、末尾卸空、不可达段不入路线；
  目标见 2.3。属于带容量、时间窗的取送货车辆路径问题（单车再平衡问题，NP 难）。
- 预测：fluid-v2 是确定性流体近似，不是随机过程精确期望；首次缺车/满站时刻来自需求水位曲线。
- ALNS：解表示为每车访问列表，取送量由评估器截断（任何解都可行）；随机/最差/相关性移除，贪心/后悔值插入，
  每 20 轮按得分更新权重（33/9/13，反应因子 0.2），模拟退火（初温使差 5% 的劣解以 0.5 概率接受，冷却 0.995），
  移除个数 1..max(3, 40% 访问数)；以最近邻为初始解，不劣于最近邻。
- 生灭过程：状态 0..C 的连续时间马尔可夫链，借车速率 λ_k 使状态 −1、还车速率 μ_k 使 +1，边界处请求失败；
  F(x) 用均匀化（q = λ+μ）后的逆向价值迭代精确计算：V_k = Σ_j Pu^j (c_j g + p_j V_{k+1})，c_j = P(Pois(q) ≥ j+1)/q；
  理论值与解析解、随机模拟对照见 4.4。
- 实验：设置、种子、版本见 `v2-evidence/README.md`；表格见 4.3；数据为合成数据，需求加压为假设。
- 贡献：以上代码、测试、提案、实验与报告由 B 完成；他人贡献与评分由团队确认。

## 8 E接收结论

- 复验基线/提交与命令：待 E 填写。
- 通过/失败项、证据路径：待 E 填写。
- 结论：待 E 填写（accepted / returned）。
- 退回负责人、修复要求、复验结果：待 E 填写。
- 综合记录路径：待 E 填写。
