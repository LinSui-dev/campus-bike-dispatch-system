# B-v2 预测与多站派车接口提案

- 提出人：B（预测与派车）
- 受影响：A（输入状态与路线执行）、D（带封路的路径查询）、E（契约与夹具）、C（只读展示路线建议，可选）
- 依据：14-两轮改进方案、15-v2 分工与并行开发手册第 2 节“预测与派车建议（A → B → A）”，以及团队确认的“一趟按路线连续访问多个站点”
- 状态：待 E 协调。契约确定前，B 用 `backend/tests/owner_b/` 内的自建夹具与路网替身开发；字段名以最终契约为准，B 只改适配层。

## 1 入口

B 新增一个纯函数入口，保留 v1 的 `estimate`/`plan` 不变：

```python
DispatchService().plan_routes(context: DispatchContext, network: NetworkPort) -> RoutePlan
```

纯计算：不读 DB、HTTP、墙钟；不修改输入；相同输入和 `seed` 输出完全相同。

## 2 A → B 输入 `DispatchContext`（建议）

```json
{
  "state": "<State，沿用 1.1.0：stations/rides/waiting/tasks/sim_time_sec/duration_sec>",
  "scenario": "<Scenario：A 已按考试周等模板选好的当日需求>",
  "params": "<Params + v2 字段，见下>",
  "fleet": [
    {
      "id": "truck-1",
      "capacity": 20,
      "station_id": "M04",
      "available_sec": 1260,
      "load": 6,
      "locked_stop": {"station_id": "M04", "action": "dropoff", "quantity": 6, "eta_sec": 1200}
    }
  ],
  "events": [
    {"id": "ev-1", "kind": "activity", "visibility": "announced", "announced_sec": 0,
     "start_sec": 3600, "end_sec": 7200, "od_demands": ["<OD，与 Scenario 同格式>"]},
    {"id": "ev-2", "kind": "road_closure", "visibility": "sudden", "announced_sec": null,
     "start_sec": 1800, "end_sec": 5400, "closed_edge_ids": ["e12"]}
  ],
  "method": "nearest_neighbor",
  "seed": 42
}
```

车辆的“出发点”由 A 折算，B 不处理路段中间的几何位置：

| 车辆状态 | A 给出的 `station_id` / `available_sec` / `load` |
|---|---|
| 空闲停在站点或车场 | 当前站点、当前时刻、当前载量 |
| 正在前往或正在装卸某一站 | 该站（锁定停靠点）、预计完成装卸的时刻、完成后的载量；同时给出 `locked_stop` |

`locked_stop` 由 A 锁定并执行，B **不输出、不修改**它；B 只规划其后的停靠点。车上已有载量（`load>0`）必须在 B 的新路线中送出。

v2 参数（建议放 Params，默认值供讨论）：

| 字段 | 默认 | 说明 |
|---|---|---|
| `fleet_size` / `vehicle_capacity` | 2 / 20 | A 使用；B 以 `fleet[]` 为准 |
| `dispatch_speed_kmh` | 10 | 已有，调度车速度 |
| `handling_sec_per_bike` | 30 | 每辆单车装或卸的耗时 |
| `horizon_min` | 30 | 已有，预测窗口 |
| `auto_dispatch_interval_min` | 15 | A 触发自动检查的间隔；B 每次都重新预测完整窗口，窗口重叠、不累加 |
| `route_method` | `nearest_neighbor` | `none` / `pair_greedy` / `pair_min_cost_flow` / `nearest_neighbor` / `alns`（见 B-v2算法补充） |
| `alns_max_iterations` | 100 | ALNS 迭代上限；校园数据 2 车约 0.2–2 秒 |

## 3 B → A 输出 `RoutePlan`（建议）

```json
{
  "estimator_version": "fluid-v2",
  "method": "nearest_neighbor",
  "now_sec": 1200,
  "horizon_sec": 1800,
  "stations": [
    {"station_id": "M04", "supply": 0, "demand": 12, "overflow": 0,
     "first_shortage_sec": 1500, "first_full_sec": null}
  ],
  "routes": [
    {"vehicle_id": "truck-1", "start_station_id": "M04", "start_sec": 1260, "start_load": 6,
     "stops": [
       {"seq": 1, "station_id": "M13", "action": "pickup", "quantity": 8,
        "eta_sec": 1440, "depart_sec": 1680, "load_after": 14,
        "deadline_sec": null, "late_sec": 0},
       {"seq": 2, "station_id": "E01", "action": "dropoff", "quantity": 14,
        "eta_sec": 1860, "depart_sec": 2280, "load_after": 0,
        "deadline_sec": 1800, "late_sec": 60}
     ],
     "end_load": 0}
  ],
  "unassigned": [{"station_id": "E03", "action": "dropoff", "quantity": 4}]
}
```

- `first_shortage_sec`：需求水位曲线（不调度、假设想借的人都能借到）首次低于 0 的时刻，即预计开始借不到车，作为送车截止时刻；窗口内不缺车为 null。
- `first_full_sec`：需求水位首次超过容量的时刻，即预计开始还不进车，作为取车截止时刻。
- `late_sec = max(0, eta_sec − deadline_sec)`；deadline 为 null 时为 0。
- `unassigned`：运力不足没排进任何路线的缺口或盈余，供 C/E 显示“车队全忙”。
- `objective`（B 内部评价口径，所有方法共用）：`{total, unmet, late_bike_min, travel_min, end_load}`，
  total = 未满足缺口/溢出 ×100 + 晚到辆·分钟 + 行驶车·分钟 + 末尾带载 ×100。仅供实验和展示，A 不依赖。
- `search`（仅 `method=alns`）：`{iterations, evaluations, initial_cost, best_cost, baseline_cost, used,
  destroy_weights, repair_weights}`；`used` 为 `alns` 或 `nearest_neighbor`（ALNS 未改进时保留基线结果）。

## 4 执行口径（需与 A 确认）

| 事项 | B 的计算方式 / 建议 |
|---|---|
| 时间取整 | 行驶时间沿用 `forecast.travel_steps_sec`：`max(step, ceil(距离/速度/step)·step)`；装卸时间 `ceil(数量×handling/step)·step`，数量 0 为 0。所有时刻是 step 的整数倍。 |
| 到达与离开 | `eta = 上一站 depart + 行驶`；`depart = eta + 装卸`；第一站从 `available_sec` 和 `station_id` 出发。 |
| 实际可取 / 可送少于计划 | 建议 A：少取、少送，剩余载量带到下一站；路线结束仍有载量，车辆带载空闲，下一次检查由 B 的新路线送出。 |
| 重规划 | 每次检查重新生成全部未开始停靠点；`locked_stop` 不变；B 不保证新路线延续旧路线。 |
| 不重复占用 | B 在一次规划中共享同一组盈余 / 缺口余量，分给一辆车后即扣除；`locked_stop` 的数量先从余量中扣除。**请 A 确认**：`locked_stop` 的送车量是否已计入 `reserved_inbound`（若已计入，B 不再重复扣减）。 |
| 预计余车 / 空位 | 用 fluid 推演的逐步库存；取车量 ≤ 到达时刻预计库存，送车量 ≤ 到达时刻预计空位，并扣除本次规划中更早停靠点的取送量。 |

## 5 路网与封路（D、A）

- B 需要按**出发时刻**查询路径：`network.route(source, destination, closed_edges=frozenset[str])`。建议 D 在现有 `route` 上增加可选参数 `closed_edges`，默认空集合，行为与 1.1.0 相同；缓存键包含封闭边集合。
- B 根据 `events` 中**可见**的 `road_closure` 计算某时刻生效的封闭边集合；A 传入的 `network` 不需要预先绑定封路。
- 不可达抛 `NetworkError("UNREACHABLE")`，B 跳过这一段，不让路线包含它，不整体报错。
- 若 D 不加参数，备选方案：A 每次传入已绑定“当前生效封路”的 `network`，B 不考虑已公布的将来封路（在报告中注明局限）。

## 6 事件可见性

| 事件 | B 何时可用 | 用途 |
|---|---|---|
| `visibility="announced"` | `announced_sec ≤ now` | 活动 OD 叠加进预测；封路用于未来出发时刻的路径 |
| `visibility="sudden"` | `start_sec ≤ now`（生效后） | 同上 |
| 考试周 | 由 A 选好当日 `scenario` | B 不单独处理 |

活动 OD 的 `periods` 与 Scenario 同为相对场景起点的分钟；B 直接追加到需求列表中参与积分。

## 7 请 E 提供的夹具

1. 同一状态下“有预告 / 无预告”活动各一份；
2. 车队空闲、车队全忙、带 `locked_stop` 与带载车辆各一份；
3. 小路网封路后绕行与断连各一份；
4. 一份 `RoutePlan` 样例供 A、C 做替身。

## 8 与 A 内部草案（feat/a-v2）的对接（B 已实现，待 E 冻结）

A 的 `CampusFlowEngine(planner=...)` 已给出规划端口，B 按 A 的草案适配，不要求 A 改动：

- 入口：`app.dispatch.v2_adapter.make_engine_planner(method, seed=..., handling_sec_per_bike=6)` 返回
  `planner(view) -> [{id, vehicle_id, stops[{station_id, action, quantity, estimated_arrival_sec}]}]`；
  `V2DispatchService` 作为 A 的 dispatcher（每步供需采样时跳过修路断开的 OD，而不是报错）。
- 只给空闲且没有排队路线的车规划；`planning_claims` 已承诺的取送先从盈余/缺口中扣除。
- 取/送量同时受“当前库存/空位 − 已承诺”硬上限约束，每批取车总量 ≤ `max_dispatch`，与 A 的
  `STALE_FLEET_PLAN` / `INVALID_FLEET_PLAN` 校验一致；卸不清的路线整条不提交。
- 路网用 A 的 `network.route(s, d, at_sec=t)`（按出发时刻处理已知封路）；场景已由 A 叠加可见事件，B 不重复叠加。
- 本地组合（A feat/a-v2 + D feat/d-v2 路网与全天场景 + B）全天 930 分钟、每 15 分钟检查共 62 次，
  50 次运行中 A 没有拒收任何一批 B 的路线。
- 需 E 确认：装卸秒数应放进 planner 可见的 params（目前 B 默认 6 秒与 A 一致）；忙碌车辆是否改用 `replan`。
