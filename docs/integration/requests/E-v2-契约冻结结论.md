# E · v2 契约冻结结论（草案）

- 记录人：E（联调与验收）
- 日期：2026-12-09
- 状态：**草案**。标“已采纳”的条目由 E 按契约维护职责先行冻结；标“待确认/待拍板”的条目需团队或用户确认后才生效。
- 依据：`docs/14-两轮改进方案.md`、`docs/15-v2分工与并行开发手册.md`，以及 A/B/C/D 的 v2 request（目前在各角色分支上，尚未合入 `test/e-integration`）。
- 说明：本文件先给出 E 的结论和推荐值；合并各角色分支时，再把对应结论填入其 request 的“E 结论”节，不修改成员正文。

## 0 范围、版本与总口径

| 事项 | E 结论 | 状态 |
|---|---|---|
| 多站路线 | 用户已在 2026-12-09 提供更新后的 14/15（多站路线版，SHA256 `4AE676BF...FEF92B` / `82862FC6...F86C54`），仓库文档已同步；本轮按**多站路线**冻结，覆盖旧版单段表述。 | 已确认 |
| 契约版本 | 建议升为 **1.2.0**：新增 v2 DTO、端点和快照，1.1.0 既有字段保持不变。备选：维持 1.1.0 并用 `v2` 命名空间隔离（改动小，但版本号不能反映变化）。 | 待拍板 |
| 3.2 生灭过程库存 | **不计入本轮通过条件**。B 标为后续加分项；`docs/14` 也未列为 v2 必做。 | 建议 |
| ALNS | **不作为通过条件**；作为 B 的可选实验和论文素材保留。`docs/14` 明确“策略结果是否拉开差距不列为本轮整改或验收项”。 | 建议 |
| 装卸耗时 | 建议统一为 **6 秒/辆/次**（A 执行器默认、B 适配层已用 6 秒）。B 的 `plan_routes` 默认 30 秒需改为显式传 6 或统一默认。 | 待拍板 |
| 自动检查 | 预测窗口 30 分钟，自动检查间隔 15 分钟（900 秒），默认 2 车 × 容量 20。 | 已采纳 |
| 确定性 | 固定种子、按站点/车辆 ID 稳定排序；墙钟不参与结果。 | 已采纳 |

## 1 场景合并（A → C，D 提供预设）

### 1.1 端点与输入

| 项 | 结论 |
|---|---|
| 预览 | `POST /api/v1/scenarios/merge/preview` |
| 创建 | `POST /api/v1/scenarios/merge` |
| 输入 | `{source_ids: string[], start_minute: 0..1439, duration_min: 1..1440, name?, source_fingerprint?, request_id?}` |
| 预览响应 | 目标轴上的规范化 OD、同向重叠区间、各区间贡献来源与相加后的有效需求率、预计总请求、`source_fingerprint`、越界/空档提示 |
| 创建响应 | 201 + 新建的 v1 兼容 Scenario；重复 `request_id` 返回同一结果 |

### 1.2 语义

- 来源按原钟表时间换算到目标时间轴；目标窗口外需求归零，不截断来源本身。
- 同向 OD 重叠段按**实际需求率相加**，不相乘倍率；不同方向各自保留。
- 预览必须返回来源内容指纹；创建时在同一运行锁下重读来源并比对指纹。
- 来源变化 → `409 SOURCE_CHANGED`，浏览器清掉旧预览并保留表单。
- 越界/跨度非法 → `400 OUT_OF_RANGE`；来源不存在/停用 → `404 SOURCE_NOT_FOUND` 或 `409 SOURCE_UNAVAILABLE`。
- 相同 `request_id` 重试返回首次成功结果；同 `request_id` 不同输入 → `409 REQUEST_CONFLICT`。
- 合并结果是独立副本，来源后续修改不影响已创建副本。

【已采纳，待 A/C 确认字段命名与错误码】

## 2 需求与事件（D → A；A → B/C）

### 2.1 事件模板与字段

- D 的事件样例文件：`data/campus/event-examples-draft.json`；A 在运行启动时加载并换算到仿真轴。
- 区间统一 **左闭右开** `[start_sec, end_sec)`，单位秒；当天分钟在加载时换算。
- 事件字段：`id`、`kind`（`activity` / `exam_week` / `road_closure`）、`visibility`（`announced` / `sudden`）、`announced_sec`（突发为 `null`）、`start_sec`、`end_sec`、`demand_adjustments[{origin_id,destination_id,multiplier,add_rate_per_min}]`、`closed_edge_ids`。

### 2.2 可见性与叠加

- `announced` 事件在 `announced_sec <= now` 后进入预测。
- `sudden` 事件在 `start_sec <= now` 后才可见；生效前不得影响预测或公开快照。
- 有效率 = `base * Π(生效倍率) + Σ(生效增量)`；零率合法。
- 实际外生请求可以预生成，但绝不传给 B/C。
- 考试周由 A 选择调整后的全天场景模板，B 不单独处理考试周。

【已采纳 A/D 草案，待 A/D 确认 JSON 字段与文件加载入口】

## 3 路网查询（D → A/B）

| 项 | 结论 |
|---|---|
| 公共端口 | `route(source, destination, closed_edge_ids=frozenset()) -> Route`；返回距离、折线，不可达返回 `UNREACHABLE` |
| 兼容 | 空集合行为与 1.1.0 完全一致 |
| 缓存 | 缓存键包含路网版本与封闭边集合；开放路径缓存不得复用于封路查询 |
| 在途封路 | 已完成/正在执行的既定路段按“完成既定段”处理；后续路段用显式 `closed_edge_ids` 重新查询，不能悄悄穿过封路 |
| 未知边 ID | 配置校验阶段拒绝，不静默忽略 |
| v1 适配器 | 非空封闭边集合时显式 `NotImplementedError`，不得用开放路网伪装成修路成功 |
| 不可达 | B 跳过该段，不整体报错 |

【已采纳，待 D/A 确认签名与 `NetworkError` 错误码】

## 4 预测与派车（A → B → A）

### 4.1 输入输出

- A → B：`DispatchContext`，含 `state`、`scenario`、`params`、`fleet[]`（`id/capacity/station_id/available_sec/load/locked_stop`）、`events[]`、`method`、`seed`（采用 B 提案第 2 节）。
- B → A：`RoutePlan`，含 `estimator_version`、`method`、`now_sec`、`horizon_sec`、`stations[]`、`routes[]`、`unassigned[]`、`objective`（采用 B 提案第 3 节）。
- ETA 必须包含排队、空驶、装卸、载货行驶；第一站从 `available_sec` 与 `station_id` 出发。

### 4.2 口径

- `locked_stop` 由 A 锁定并执行，B 不输出、不修改；其数量从 B 的可用盈余/缺口中**只扣一次**，避免与 A 的 `reserved_inbound` 重复扣减（待 A 确认账本口径）。
- 本轮 B 只为**空闲且没有排队路线**的车辆规划；忙碌车辆由 A 继续执行既定路线，不要求 B 触发重规划。中途遇封路按第 3 节处理。
- 不重复占用：同一批库存/空位在一次规划中分给一辆车后即扣除；`max_dispatch` 限制每批取车总量。
- 装卸秒数以第 0 节冻结值为准；参数需放进 planner 可见的 `params`。
- 计划过期/重算：每次自动检查重新预测完整窗口，窗口重叠不累加。

【已采纳 A/B 草案，待 A 确认规划账本与 `locked_stop` 扣减口径】

## 5 车辆执行与界面状态（A → C/E）

### 5.1 状态与快照

- 可观测状态：`idle`、`queued`、`deadhead`（空驶）、`loading`（装车）、`carrying`（载货行驶）、`unloading`（卸车）、`blocked`（受阻）。
- 快照字段：`run_id`、`seq`、`sim_time_sec`、`vehicle_id`、`position{x,y}`、`load`、`capacity`、`status`、`route_id`、`current_stop_seq`、`progress`、`actual_pickup`、`actual_dropoff`、`queue_len`。
- 位置按路线折线累计像素弧长插值；实际到站/完成时刻与预测 ETA 分开记录。

### 5.2 传输与恢复

- REST 与 WS 使用同一 `run_id`、递增 `seq`、同一仿真时钟；旧序号不得覆盖新快照。
- 刷新后使用最新快照恢复；暂停期间位置保持。
- 自动调度开关放在运行请求/选项：`auto_dispatch`；检查间隔必须与步长对齐且不小于步长，默认 900 秒。
- 公开快照只含已可见事件；突发事件生效前隐藏；已结束事件从活动状态移除，历史接口可保留。
- 地图：`GET /api/v1/map` 保留 `image_url`，新增详细地名层地址（`campus-map-labels.svg`）和署名文本；署名在地图框外展示；详细层阈值为全图缩放级别 +0.75；两个 SVG 继续由 `/assets/campus/` 发布，缺失时回退普通底图。

【已采纳 A/C 草案，待 A/C/D 确认快照 DTO 与地图元数据字段名】

## 6 待拍板清单

| # | 事项 | 推荐 | 需要谁确认 |
|---|---|---|---|
| 1 | 多站路线是否正式取代 14/15 的单段表述 | 已确认：是（2026-12-09 最新 14/15） | 用户/组长 |
| 2 | 装卸耗时 6 秒还是 30 秒 | 6 秒（与现有执行器/适配器一致） | 用户/组长 |
| 3 | 3.2 生灭过程库存、ALNS 是否计入本轮验收 | 不计入 | 用户/组长 |
| 4 | 契约版本 1.2.0 还是维持 1.1.0 | 1.2.0（additive） | 用户/组长 |
| 5 | 忙碌车辆是否由 B 调 A 的 `replan` | 本轮不做，B 只规划空闲车 | A/B |
| 6 | `locked_stop` 是否已包含在 A 的 `reserved_inbound` | 只扣一次，待 A 给账本定义 | A |

## 7 E 下一步要发布的夹具

1. 场景合并：同向重叠、不同方向、零需求空档、越界、来源变化（`SOURCE_CHANGED`）、重复 `request_id`。
2. 事件：同一天的有预告/无预告活动、突发修路、考试周模板；可见与不可见两组公开快照。
3. 路网：封路绕行、无替代路径不可达、恢复后重新可达、缓存不串用。
4. 车队：空闲、排队、空驶、装车、载货、卸车、受阻、暂停、刷新恢复的状态序列；带 `locked_stop` 与带载车辆。
5. 一份 `RoutePlan` 样例，供 A、C 做替身。
6. 同一批验收输入同时提供给替身和真实实现，避免只验证 Mock。
