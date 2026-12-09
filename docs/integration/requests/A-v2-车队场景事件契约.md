# A-v2：场景合并、有限车队和事件适配契约提案

状态：proposed，等待E协调；未改contracts/、B/C/D代码或v1 HTTP字段。
共同拉取基线：ced5e16b68c828772f98042d4480d00c0ac99548（docs/campus-flow-v2）。角色分支：feat/a-v2，用户明确要求新建并推送个人v2分支。

## 范围差异

远程14/15是每车单段取送；用户在2026-12-09会话明确选择附件(1)的多站路线/中途重规划版本。本实现将单段配对视为两停靠点路线。附件不是推送或修改他人文件的额外授权；本次个人分支推送来自用户直接请求。

## 待E冻结

现有机器契约仍为1.1.0，没有Fleet、RouteStop、Event、MergePreview或封路端口。A先提供内部可执行模块和同输入测试，不单方面发布v2 HTTP端点或将扩展状态冒充v1 State。以下字段是A内部草案，不是团队已确认接口：

- 合并输入：来源场景ID、目标start_minute/duration_min；纯预览含来源内容指纹、规范化OD及同向重叠提示。创建必须匹配指纹，来源变化409 SOURCE_CHANGED。跨午夜用显式目标时间轴（目标起点0..1439，时长1..1440），来源按钟表窗口对齐；跨出目标轴拒绝OUT_OF_RANGE，未覆盖区间需求归零。OD用实际rate相加，不相加倍率；副本独立保存为v1兼容Scenario。
- 场景合并HTTP建议：POST /scenarios/merge/preview 与 POST /scenarios/merge（具体URI/DTO由E确定），接入已有运行锁和idle限制；创建与普通Scenario使用同一Store事务。
- 车队路线内部格式：route id、可选vehicle_id、stops[{station_id,action:pickup/dropoff,quantity}]；计划载量非负、不超容量、最终卸清。FIFO排队；计划声明只占规划账本，不扣真实库存或占实体载货。每次实际装卸完成重新校验，允许部分取送；卸不下的车留在车上，受阻后重试。双车共用规划声明账本以避免重复承诺同批库存/车位；真实借还车仍会使计划过期。
- 多站重规划：expected_revision乐观锁；已完成及正在前往/装卸/受阻的一站锁定，只替换后续未开始停靠点；已有载货须在新路线送出；请求幂等。当前已经被接纳的行驶路段遇封路按“完成既定段”处理，新路段显式传closed_edge_ids重新查询，不能悄悄穿过封路。此策略待E/D确认。
- 时间：整数模拟秒，事件半开[start_sec,end_sec)，路线行驶/装卸均耗时，位置只由模拟时钟插值；暂停不变。未来停靠点不能算已载货；stop/终点保留未卸载量，reset舍弃不伪造还库。
- 默认参考2车×容量20、载货/空驶沿用dispatch_speed_kmh、装/卸每车每辆单车6秒（新增默认待E确认）；自动检查900秒，可配置且须step对齐，终点不派车。每轮按稳定车/路线ID顺序执行，车上载量计入守恒。
- 事件内部格式：id/kind(activity,exam_week,road_closure)/start_sec/end_sec/announced_sec（null=突发），demand_adjustments[{origin_id,destination_id,multiplier,add_rate_per_min}]、closed_edge_ids。有效率=base*各生效倍率之积+各生效增量之和，零率合法。未来预告在announced_sec后可进入预测；突发事件在start_sec后才进入预测；实际外生请求可预生成，但绝不传给B/C。路网查询显式附当前或预测可见的闭边集合。
- D适配建议：route(source,destination,closed_edge_ids=...)，缓存包含版本/闭边集合；尚未支持闭边的v1适配器仅允许空闭边，非空显式NotImplementedError。不能以旧开放路网伪造修路成功。
- A服务提供同锁内部方法以取得车队、位置、在途、库存、已知事件和seq，并提供版本化内部运行历史，等待E定DTO后加薄HTTP/WS适配，不修改现有State Schema。

## 验证建议

E复用A模块输入复验：两个同时忙碌、第三路线排队、途中库存改变、满站留载恢复；多站载量连续与重规划锁定；预告与突发的相同输入隔离；封路绕行/断连恢复；合并同向重叠/基础率/零空档/来源变化；全天930分钟守恒、暂停/恢复/重置保存舍弃及失败重试。A模块替身证据不替代B/C/D真实集成或人类截图。

## A内部实现补充（仍待E冻结）

事件start_sec/end_sec须对齐step_sec，避免将突发需求量化到生效之前；预告在首次不早于announced_sec的公开边界可见。物理行驶与装卸使用整数秒，可在两次状态发布之间完成；缺车/满位积分按实际转移时点计算，而不是把整个发布步当成仍缺车。

RouteStop可附estimated_arrival_sec；执行器保留预测值，并记录实际arrival_sec/completed_sec/arrival_delay_sec，不能拿预测到货冒充实际到货。max_dispatch限制每批路线的计划取车总量。规划声明采用当前余量的保守约束；未来预测余量与承诺优先级需E/B确认，不能把同一份库存/空位同时许给两条路线。

装卸使用到站时计算的service_target确定耗时，结束时再次取可行最小值；服务中减少库存/空位会产生部分取送，不补造车辆。零量检查至少1秒防止无时间的状态循环。未卸清车载保留，排队声明不计守恒。queue_wait_sec为已分配路线的累计等待，pending_queue_wait_sec为仍排队的等待，total_queue_wait_sec是二者之和；busy_vehicle_sec与fleet_utilization记录运力占用。

图上位置按路线折线的累计像素弧长插值，物理行驶时长和成本使用路网总米距；不同路段米/像素比例不一时，位置是沿路示意。若需每个路段的物理位置精度，需D/E冻结分段米距格式；A未新增或假称该数据。

## E结论

待填写。对装卸粒度、规划声明与ETA、在途封路政策、时间轴跨午夜对齐、URI/Schema及版本策略请E协调A/B/C/D确认。
