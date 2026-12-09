# v2 跨模块夹具（E 维护）

状态：**已冻结（联调落地）**，对应 `docs/integration/requests/E-v2-契约冻结结论.md`。字段名已按合入后的 A/B/C/D 实现核对；公共 HTTP/WS 适配层位于 `backend/app/main.py`，事件分钟轴到秒轴的转换位于 `backend/app/services/v2_events.py`。

- 数据版本：`campus-review-v1`（4500 × 3163，14 站）。
- 用途：给 A/B/C/D 的替身测试和 E 的跨模块验收使用同一批输入；正式验收时用同一批输入跑真实实现，不能只跑 Mock。
- 说明：A 的 `draft_schema=a-v2-internal-1` 是内部草案标记，不是最终公共 Schema；E 的适配层会移除它，并把 `contract_version` 恢复为 `1.1.0`、附加 `v2_schema=1.2.0` 和 `campusFlow`。夹具中的 `test_only` 或 `fixture` 字段只用于说明来源，不应进入生产响应。
- 真实接口入口：`POST /api/v1/v2/runs`、`POST /api/v1/scenarios/merge/preview`、`POST /api/v1/scenarios/merge`；状态、控制、派车和 WS 继续使用 v1 路径，由 `run_id` 分流。

| 文件 | 内容 |
|---|---|
| `merge_preview_request.json` | 场景合并请求，含两个可手算来源场景 |
| `merge_preview_response.json` | 对应的预览响应：同向重叠 0.5 次/分、零需求空档、预计 24 次 |
| `merge_create_request.json` | 使用预览指纹的创建请求 |
| `merge_errors.json` | 来源变化、越界、重复来源、空来源的错误码 |
| `events_day.json` | 一天三类事件：活动、考试周、突发修路 |
| `events_visibility.json` | 不同仿真时刻的可见事件与封边集合测试向量 |
| `closure_cases.json` | 真实 campus 路网上的绕行与不可达样例 |
| `dispatch_context_idle.json` | B 的 `DispatchContext`：两辆空闲车 |
| `dispatch_context_busy_locked.json` | 车队忙碌、锁定停靠点、已有载货、已有规划声明 |
| `route_plan.json` | B 的 `RoutePlan` 输出样例 |
| `vehicle_state_sequence.json` | A 执行器导出的车辆状态序列（裁剪，`test_only=true`） |
| `map_metadata.json` | 地图元数据，含 v2 建议新增的普通/详细图层字段 |
