# E · v2 契约冻结结论（草案）

- 记录人：E（联调与验收）
- 日期：2026-12-09
- 状态：**已冻结（联调落地）**。第 0–5 节为冻结口径，第 8 节记录 E 实际落地的适配层；只有第 9 节列出的少量事项仍待团队确认。实现依据以 `test/e-integration` 上 A/B/C/D 合入后的代码为准。
- 依据：`docs/14-两轮改进方案.md`、`docs/15-v2分工与并行开发手册.md`，以及 A/B/C/D 的 v2 request（目前在各角色分支上，尚未合入 `test/e-integration`）。
- 字段来源：本节已按 A 的 `feat/a-v2` 内部实现和 D 的 `feat/d-v2` 真实代码核对，避免只按提案文字冻结。A 内部标记 `draft_schema=a-v2-internal-1` 仍不是最终公共 DTO。

## 0 范围、版本与总口径

| 事项 | E 结论 | 状态 |
|---|---|---|
| 多站路线 | 用户已在 2026-12-09 提供更新后的 14/15（多站路线版，SHA256 `4AE676BF...FEF92B` / `82862FC6...F86C54`），仓库文档已同步；本轮按**多站路线**冻结，覆盖旧版单段表述。 | 已确认 |
| 契约版本 | **不升公共版本**：公共 State 继续为 `1.1.0`，v1 字段不变；v2 快照附加 `v2_schema=1.2.0` 标记、`campusFlow`、`fleet`、`events`、`station_metrics`、`auto_checks`。这样 C 现有的 `CONTRACT_VERSION` 校验和 v1 运行都能继续工作。 | 已采纳 |
| 3.2 生灭过程库存 | **不计入本轮通过条件**。B 已在 `3b6b4aa` 补做，作为可选 `target_method=birth-death`；默认仍为 fluid-v2，`docs/14` 未列为必做。 | 已确认（可选） |
| ALNS | **不作为通过条件**；作为 B 的可选实验和论文素材保留。`docs/14` 明确“策略结果是否拉开差距不列为本轮整改或验收项”。 | 已确认（可选） |
| 装卸耗时 | 统一为 **6 秒/辆/次**。A 执行器和 B 的 `make_engine_planner` 均显式传 6；B 的 `plan_routes` 默认 30 秒只作为独立调用的默认值，不进入 A 集成路径。 | 已采纳 |
| 自动检查 | 预测窗口 30 分钟，自动检查间隔 15 分钟（900 秒），默认 2 车 × 容量 20。 | 已采纳 |
| 确定性 | 固定种子、按站点/车辆 ID 稳定排序；墙钟不参与结果。 | 已采纳 |

## 1 场景合并（A → C，D 提供预设）

### 1.1 入口与输入

| 项 | A 实际实现 | E 结论 |
|---|---|---|
| 预览 | `ScenarioMergeService.preview(source_ids, start_minute, duration_min)` | `POST /api/v1/scenarios/merge/preview` |
| 创建 | `ScenarioMergeService.create(identifier, name, source_ids, start_minute, duration_min, source_fingerprint)` | `POST /api/v1/scenarios/merge` |
| 输入 | `source_ids: string[]`、`start_minute: 0..1439`、`duration_min: 1..1440` | 与实现一致 |
| 创建附加 | `identifier`（新场景 ID）、`name`、`source_fingerprint` | 与实现一致 |
| 预览响应 | `draft_schema`、`source_fingerprint`、`source_ids`、`start_minute`、`duration_min`、`od_demands`、`overlaps`、`expected_requests` | 采纳，字段名以本表为准 |
| 创建响应 | 201 + 新建的 v1 兼容 Scenario | 采纳 |

### 1.2 语义与错误

- 来源按原钟表时间换算到目标时间轴；目标窗口外需求归零，不截断来源本身。
- 同向 OD 重叠段按**实际需求率相加**，不相乘倍率；不同方向各自保留。
- 预览返回来源内容指纹；创建时在同一运行锁下重读来源并比对指纹。
- 来源变化 → `409 SOURCE_CHANGED`；越界/跨度非法 → `400 OUT_OF_RANGE`；来源为空/非字符串 → `400 INVALID_SOURCES`；来源重复 → `400 DUPLICATE_SOURCE`。
- 合并结果是独立副本，来源后续修改不影响已创建副本。
- A 当前没有 `request_id` 幂等参数；若 C 需要网络不确定后的重试语义，建议在 1.2.0 增加 `request_id`，相同 ID 返回首次成功结果，不同输入返回 `409 REQUEST_CONFLICT`。 | 待 A/C 确认 |

### 1.3 输出字段（与 A 实现一致）

```json
{
  "draft_schema": "a-v2-internal-1",
  "source_fingerprint": "<sha256 hex>",
  "source_ids": ["fixture-src-a", "fixture-src-b"],
  "start_minute": 420,
  "duration_min": 120,
  "od_demands": [
    {"origin_id": "M04", "destination_id": "M13", "rate_per_min": 1,
     "periods": [{"start_min": 0, "end_min": 30, "multiplier": 0.0},
                 {"start_min": 30, "end_min": 60, "multiplier": 0.5},
                 {"start_min": 60, "end_min": 120, "multiplier": 0.0}]}
  ],
  "overlaps": [
    {"origin_id": "M04", "destination_id": "M13", "start_min": 30, "end_min": 60,
     "source_ids": ["fixture-src-a", "fixture-src-b"], "effective_rate_per_min": 0.5}
  ],
  "expected_requests": 24.0
}
```

说明：`rate_per_min` 统一为 1，实际速率由 `periods[].multiplier` 表达；零需求空档必须显式列出。可手算样例见 `contracts/examples/v2/merge_preview_response.json`。

【已采纳，待 A/C 确认 HTTP 字段名与错误码】

## 2 需求与事件（D → A；A → B/C）

### 2.1 事件模板与字段

- D 的事件样例文件：`data/campus/event-examples-draft.json`；A 在运行启动时加载并换算到仿真轴。
- A 的 `EventTimeline` 要求事件字段**恰好**为：`id`、`kind`、`start_sec`、`end_sec`、`announced_sec`、`demand_adjustments`、`closed_edge_ids`，含未知字段会被拒绝。
- 区间统一 **左闭右开** `[start_sec, end_sec)`，单位秒；`start_sec/end_sec` 必须对齐 `step_sec`。
- `kind`：`activity` / `exam_week` / `road_closure`；只有 `road_closure` 可以带非空 `closed_edge_ids`。
- `announced_sec`：预告事件为不晚于 `start_sec` 的整数；突发事件为 `null`。
- `demand_adjustments[]`：`{origin_id, destination_id, multiplier, add_rate_per_min}`，同一事件内 OD 唯一、非自环，倍率和增量有限且非负。

### 2.2 可见性与叠加

- `visible(now)` 返回满足 `announced_sec <= now` 或 `start_sec <= now` 的事件，并附 `status`：`announced`（未生效）、`active`（生效中）、`ended`（已结束）。
- **结束事件仍在快照列表中，状态为 `ended`**；C 按状态过滤，不要假设列表只含活动事件。
- `sudden` 事件在 `start_sec <= now` 后才进入可见列表和预测。
- 有效率 = `base * Π(生效倍率) + Σ(生效增量)`；零率合法。
- 实际外生请求可以预生成，但绝不传给 B/C。
- 考试周：E 的 `v2_events.py` 按 D 草稿的 `class_window_multiplier=0.7` 作用于考试周附加 OD 窗口（19:00–21:00）内的基础 OD，并叠加附加 OD；不另建全天模板。D 的草稿只给出附加窗口，没有给出倍率的独立时间窗，按此解释落地。
- 事件文件：D 维护 `data/campus/event-examples-draft.json`（分钟轴）；A 运行启动时由 E 的适配层转换成 A 的秒轴 DTO，A 不再直接读取 D 的草稿格式。

【已采纳 A/D 实现；事件加载入口已由 `backend/app/services/v2_events.py` 冻结】

## 3 路网查询（D → A/B）

| 项 | D/A 实际实现 | E 结论 |
|---|---|---|
| D 公共方法 | `NetworkService.route_with_closures(source_id, destination_id, closed_edge_ids: frozenset[str])` | 采纳为公共端口 |
| 返回 | `{distance_m, polyline}`；不可达抛 `NetworkError("UNREACHABLE")`；未知边 ID 抛 `ValueError` | 采纳 |
| 兼容 | 空 `closed_edge_ids` 直接复用 v1 `route` 与缓存 | 采纳 |
| 缓存 | 封路查询走独立图视图，不复用开放路径缓存 | 采纳 |
| A 适配 | A 的 `NetworkView.route` 以关键字 `closed_edge_ids=` 调用 `query`，需薄适配到 D 的第三个位置参数 | 已确认，E 提供适配样例 |
| 在途封路 | 已完成/正在执行的既定路段按“完成既定段”处理；后续路段用显式 `closed_edge_ids` 重新查询，不能悄悄穿过封路 | 采纳 |
| v1 适配器 | 非空封闭边集合时显式 `NotImplementedError`，不得用开放路网伪装成修路成功 | 采纳 |
| 不可达 | B 跳过该段，不整体报错 | 采纳 |

【已采纳 D/A 实现；E 联测确认 M10→M13 关闭 E036 后 266.43m → 349.97m，跨校区六条边全关后 UNREACHABLE】

## 4 预测与派车（A → B → A）

### 4.1 输入输出

- A → B：`planner_input()` 返回 `{state, scenario, params, network}`；`state` 为 A 的 v2 快照（含 `fleet`、`events`、`station_metrics`），`network` 为 `NetworkView`（带可见封路）。
- B → A：B 的 `RoutePlan` 含 `estimator_version`、`method`、`now_sec`、`horizon_sec`、`stations[]`、`routes[]`、`unassigned[]`、`objective`（B 提案第 3 节）。
- A 的车队端口实际接收 **plans 列表**：`[{id, vehicle_id?, stops:[{station_id, action, quantity, estimated_arrival_sec?}]}]`；B 的适配层 `make_engine_planner` 负责把 `RoutePlan.routes` 转成该列表。
- ETA 必须包含等待车辆可用、空驶、装卸、载货行驶；第一站从 `available_sec` 与 `station_id` 出发。

### 4.2 口径

- `locked_stop` 由 A 锁定并执行，B 不输出、不修改。A 的 `FleetExecutor.claims()` 会把未完成停靠点计入规划声明，`reserved_inbound` 在 v2 引擎中恒为 0；因此 B 只需按快照中的 `planning_claims` 扣减一次，不再重复扣 `reserved_inbound`。 | 已确认 |
- 本轮 B 只为**空闲且没有排队路线**的车辆规划；忙碌车辆由 A 继续执行既定路线，不要求 B 触发重规划。中途遇封路按第 3 节处理。 | 已确认 |
- 不重复占用：同一批库存/空位在一次规划中分给一辆车后即扣除；`max_dispatch` 限制每批取车总量。
- 装卸秒数以第 0 节冻结值为准；参数需放进 planner 可见的 `params`。
- 计划过期/重算：每次自动检查重新预测完整窗口，窗口重叠不累加。

### 4.3 A→B 集成路径的实际约定（已联调）

- A 的 `planner_input()` 传 `{state, scenario, params, network}`；`scenario` 已由 A 的 `EventTimeline.scenario(..., known_at=now)` 叠加当前可见事件。B 的 `make_engine_planner` 因此传 `events=[]`，**不得再次叠加事件**。
- B 独立调用 `plan_routes` 时才使用 B 格式的 `events`（`visibility`/`announced_sec`/`od_demands`/`closed_edge_ids`）；集成路径不要同时传 A 格式事件和已叠加的 `scenario`。
- `context.fleet` 与 `state.fleet` 是两个东西：前者是 B 的规划游标列表（`id/capacity/station_id/available_sec/load/locked_stop`），后者是 A 的完整车队快照。集成适配器从 `state.fleet.vehicles` 只取空闲、空载、无排队路线的车生成 `context.fleet`。
- `fleet[].load` 是**锁定停靠点完成后的载量**，不是当前车上载量。例如锁定 dropoff 6 完成后，`load=0` 且 `locked_stop.quantity=6`；B 只从余量中扣减一次，不重复输出该停靠点。
- `execution.claims` 取 A 的 `state.fleet.planning_claims`（`{pickup:{station:qty}, dropoff:{station:qty}}`）；集成时 `hard_caps=true`、`timed_network=true`、`pickup_budget=params.max_dispatch`。
- `stations[]` 的 `supply/demand` 是扣除 `claims`/`locked_stop` 之前的原始预测；`unassigned` 是扣减后的剩余缺口/盈余。
- B 的 `to_engine_plans` 只提交 `start_load=0`、`end_load=0`、`stops` 非空的路线；A 的 `FleetExecutor.submit` 再按当前库存/空位和 `max_dispatch` 校验。

【已采纳 A/B 实现，并在组合 worktree 上用 `contracts/examples/v2/` 验证】

## 5 车辆执行与界面状态（A → C/E）

### 5.1 状态与快照（按 A 实际实现冻结）

- 车辆状态：`idle`、`empty_travel`（空驶）、`loaded_travel`（载货行驶）、`loading`（装车）、`unloading`（卸车）、`blocked`（受阻）、`route_waiting`（运行终点等待）。
- 路线状态：`queued`、`active`、`completed`、`cancelled`。
- 停靠点状态：`pending`、`travelling`、`servicing`、`completed`、`blocked`。
- 车辆快照字段：`id`、`capacity`、`station_id`、`cargo`、`status`、`route_id`、`stop_index`、`revision`、`leg`、`due_sec`、`blocked_reason`、`service_target`、`position`、`progress`。
- `leg` 字段：`from_id`、`to_id`、`depart_sec`、`arrival_sec`、`distance_m`、`polyline`；位置按折线累计像素弧长插值。
- 路线停靠点字段：`station_id`、`action`、`quantity`、`estimated_arrival_sec`、`actual_quantity`、`status`、`arrival_sec`、`arrival_delay_sec`、`completed_sec`。
- 快照容器：`seq`、`sim_time_sec`、`status`、`fleet{vehicles,routes,queue,planning_claims,metrics}`、`events[]`、`station_metrics`、`auto_checks`。

### 5.2 传输与恢复

- REST 与 WS 使用同一 `run_id`、递增 `seq`、同一仿真时钟；旧序号不得覆盖新快照。
- 刷新后使用最新快照恢复；暂停期间位置保持。
- 自动调度开关放在运行请求/选项：`auto_dispatch`；`check_interval_sec` 必须与 `step_sec` 对齐且不小于步长，默认 900 秒。
- 公开快照只含已可见事件；突发事件生效前隐藏；已结束事件保留并标 `ended`。
- 地图：`GET /api/v1/map` 现有字段为 `profile`、`width`、`height`、`network_version`、`synthetic`、`snap_tolerance_px`、`image_url`。**不新增公共字段**：C 已按 `image_url` 所在目录推导 `campus-map.svg` 和 `campus-map-labels.svg`，缺失详细层时回退 `image_url`；真实 campus 浏览器复验通过。 | 已采纳 |

【状态名、快照字段和地图入口均已冻结；C 不需要改 MapInfo 类型】

## 6 待拍板清单

| # | 事项 | 推荐 | 需要谁确认 |
|---|---|---|---|
| 1 | 多站路线是否正式取代 14/15 的单段表述 | 已确认：是（2026-12-09 最新 14/15） | 用户/组长 |
| 2 | 装卸耗时 6 秒还是 30 秒 | 6 秒；A/B 集成路径已显式传 6 | 已确认（用户/组长如无异议即生效） |
| 3 | 3.2 生灭过程库存、ALNS 是否计入本轮验收 | 不计入；B 已完成 3.2 作为可选方法 | 已确认（可选） |
| 4 | 契约版本 1.2.0 还是维持 1.1.0 | 维持 1.1.0，v2 字段 additive；避免破坏 C 的版本校验和 v1 运行 | 已采纳 |
| 5 | 场景合并是否增加 `request_id` 幂等 | 本轮未加；创建接口仍按 `source_fingerprint` 防来源变化。网络重试可能返回 409 约束冲突，需 C 提示用户刷新 | 待 A/C 后续 |
| 6 | 地图新增 `overview_image_url` / `label_image_url` / `attribution` | 不新增；C 现有推导和回退已通过真实 campus 复验 | 已采纳 |

## 7 E 已发布 / 计划发布的夹具

已发布到 `contracts/examples/v2/`：

1. 场景合并：请求、预览响应、创建请求、错误码（同向重叠、零空档、越界、重复来源）。
2. 事件：一天三类事件、可见性与状态测试向量。
3. 路网：真实 campus 版本上的绕行、不可达样例。
4. 车队：空闲与忙碌/锁定/带载的派车上下文、`RoutePlan` 样例、车辆状态序列。
5. 地图元数据。

已补：

- A 的 HTTP/WS 薄适配层已落地，真实接口由 `tests/integration/test_v2_integration.py` 覆盖；
- C 已接入真实接口，关闭 Mock 的 campus 浏览器流程已通过并保存截图；
- 同一批场景合并、事件、车队输入同时用于模块夹具和真实实现，避免只验证 Mock。

## 8 联调落地实现（E）

### 8.1 HTTP / WS 入口

| 能力 | 入口 | 分流规则 |
|---|---|---|
| 启动 v2 | `POST /api/v1/v2/runs` | 请求体为 v1 `RunRequest` + `options.auto_dispatch`；成功后返回冻结后的公共 State |
| 状态 | `GET /api/v1/runs/{id}/state` | 若 `id` 在 v2 引擎表中，返回 v2 公共 State；否则走 v1 |
| 控制 | `POST /api/v1/runs/{id}/control` | 同一 `run_id` 分流；`reset` 返回 `{mode,saved,run_id}` |
| 手动派车 | `POST /api/v1/runs/{id}/dispatch` | 返回 `{request_id,tasks,supply_demand,routes}`，`supply_demand` 为 B 的 fluid-v2 输出 |
| 供需 | `GET /api/v1/runs/{id}/supply-demand` | 直接调用 v2 引擎的 `supply_demand()` |
| 任务 | `GET /api/v1/runs/{id}/tasks` | v2 返回空列表；多站路线在 `fleet.routes` 和 `campusFlow.vehicles` 中 |
| 合并预览/创建 | `POST /api/v1/scenarios/merge/preview`、`/merge` | 直接调用 A 的 `ScenarioMergeService` |
| 实时 | `WS /ws/runs/{id}` | 同一 `run_id` 分流；v2 用递增 `seq`，终态发送后关闭 |

### 8.2 公共 State 的形状

- `contract_version` 保持 `1.1.0`；新增 `v2_schema='1.2.0'`。
- v1 字段全部保留：`stations`、`rides`、`waiting`、`tasks`、`metrics`、`context`、`vehicles`。
- 附加字段：`fleet{vehicles,routes,queue,planning_claims,metrics}`、`events`、`station_metrics`、`auto_checks`。
- C 使用的视图：`campusFlow={autoDispatch,checkIntervalSec,queued,vehicles[{id,position,capacity,cargo,status}],events[{id,name,kind,start_sec,end_sec,status,closed_edge_ids}]}`。
- 事件名称由 `v2_events.py` 按事件 ID 映射；事件列表只含当前可见事件，已结束事件保留并标 `ended`。

### 8.3 算法映射

| 前端 `algorithm` | A v2 派车方法 | 说明 |
|---|---|---|
| `none` | `none` | 不派车，手动派车也返回空 |
| `greedy` | `nearest_neighbor` | 多站最近邻构造，作为本轮默认可运行策略 |
| `min_cost_flow` | `pair_min_cost_flow` | 站间配对基线，单段路线接入有限车队 |

### 8.4 证据

- HTTP/WS 全链路：`tests/integration/test_v2_integration.py`（6 个用例，含手动排队释放与重规划替换尾部）。
- 对照 14/15 的功能审计：`docs/integration/results/v2-功能审计.md`。
- 真实 campus 浏览器：`frontend/tests/campus-v2.spec.ts` 最后一节，命令见 `docs/integration/results/v2-集成记录.md` 6.3。
- 截图：`docs/integration/results/evidence/v2/`。
