# 成员A · Campus Flow v2 内部模块交接

## 1 身份与范围

- 成员/模块：A，后端与仿真。状态：**ready（仅下述内部模块及模块自测范围）**；不是整轮v2系统ready，也不是E的accepted。
- 共同拉取基线：`ced5e16b68c828772f98042d4480d00c0ac99548`，来源`origin/docs/campus-flow-v2`。结束前再次fetch/merge，实际为Already up to date。
- 新建个人分支：`feat/a-v2`；被测代码SHA：`6e50c5f5c2244ec25a9249a02b9810e2b07feb34`。用户明确要求新建角色分支并推送；v1的feat/a-engine和旧测试目录均保留。
- 远程交付分支：https://github.com/LinSui-dev/campus-bike-dispatch-system/tree/feat/a-v2 。最终远程HEAD、push及ls-remote核验由推送后的交接消息提供，避免报告自引用；不要把预定URL单独当作推送成功证据。
- 依据：AGENTS、docs/00/10/11、15、14、v1 A任务书及相关设计、13、contracts/README/Python/Schema、handoff模板。
- **用户已明确选择附件“(1)”的多站路线与中途重规划版本**，覆盖远程14/15中“每车一次单段取送”的旧范围。选定14附件SHA256：`4AE676BFDD830C20CCE6F5E147E62D268B4EC1E6721D72459861E2FE31FEF92B`；15附件SHA256：`82862FC6432C9A3B4D1F86870D5D4424D96268DF2679EB65B91972D0BAF86C54`。没有覆盖F的设计文档。
- 本次已交范围：场景合并的纯预览/来源校验/独立副本；有限双车与FIFO后续路线；多站载量/部分取送/满站留载恢复/中途及服务中重规划；自动时钟；三类事件及可见性过滤；封路上下文；模拟位置；分站缺车和实际运输统计；内部单槽控制/状态序号/原子历史及失败重试。
- **明确未包含**：E尚未冻结的v2 HTTP/WS DTO与路由、v1/v2共用全局槽及v2批量线协议适配；B真实v2预测与路线规划；D真实v2全天/事件/封路端口；C真实界面；E整轮系统验收。不能用本报告的ready省略这些P0待接入项。

## 2 成果与入口

仅修改A归属与A自己的提案/交接路径：

|文件|实现|
|---|---|
|backend/app/engine/simulation.py|抽取借车方法和边界内部扩展点；v1默认路径不改变|
|backend/app/engine/fleet_v2.py|有限车队、多站路线、规划声明账本、实际装卸与载量、FIFO排队、受阻重试、路线版本与重规划、位置/成本/等待/占用|
|backend/app/engine/events_v2.py|活动/考试周/修路时窗，需求倍率与增量，预告/突发过滤，显式闭边查询及拒绝忽略封路的v1适配器|
|backend/app/engine/campus_flow_v2.py|复用借还车内核，接车队与事件、自动检查、只读预测视图、跨步缺车精确积分、守恒|
|backend/app/services/scenario_merge.py|纯预览、同向有效率叠加、零空档、跨午夜目标轴、内容指纹与创建前确认|
|backend/app/services/runtime_v2.py|独立内部运行服务，同锁step/控制/合并、seq、幂等、暂停/倍速/停止/重置、保存失败保留内存、单次执行回调|
|backend/app/models/flow_v2.py|新增独立campus_flow_v2_runs结果表，一次事务保存冻结配置/选项/完整状态序列/命令|
|backend/tests/owner_a/v2/|76项模块测试、显式合成端口、实际执行器状态样例导出|
|docs/integration/requests/A-v2-车队场景事件契约.md|待E协调的接口、语义和版本提案|
|docs/handoffs/A/v2/|本报告、运行日志、XML和9帧状态样例|

公开的**内部Python入口**（不是已冻结公共契约）：

```python
from app.services.scenario_merge import compose_scenarios, ScenarioMergeService
preview = compose_scenarios(sources, start_minute=420, duration_min=930)
# ScenarioMergeService(owner)中的owner有store、lock和idle()；可复用v1管理器或独立v2服务。
# create(..., source_fingerprint=preview['source_fingerprint'])会在同锁下重读来源再创建。

from app.engine.campus_flow_v2 import CampusFlowEngine
engine = CampusFlowEngine(run_id, config_snapshot, closure_aware_query, estimator,
                          options=options, planner=planner)
state = engine.step()
state = engine.snapshot()
view = engine.planner_input()

from app.services.runtime_v2 import V2RunService
service = V2RunService(store, query_factory, dispatcher_factory, planner=planner)
state = service.start(request_id, config_snapshot, options=options)
service.routes(run_id, request_id, plans)
service.replan(run_id, request_id, vehicle_id, future_stops, expected_revision)
service.advance()  # 唯一推进者；也可auto_advance=True启用本服务工作者。
service.control(run_id, {'action': 'pause'})
service.control(run_id, {'action': 'resume'})
service.control(run_id, {'action': 'speed', 'value': 120})
service.control(run_id, {'action': 'reset', 'save': False})
# run_once(request_id, config_snapshot, options=...)是内部同步执行并保存回调，非新增冻结RunSpec。
```

`contracts/`仍为**1.1.0**，没有修改字段/枚举/签名或对外发布新HTTP端点。内部扩展状态明确标记`draft_schema=a-v2-internal-1`及`contract_version=unfrozen-v2`，不能当v1 State发送。v1 `app.main:create_app`和现有REST/WS入口继续保持原契约。

计划内部示例（可带estimated_arrival_sec，实际到站单独记录）：

```python
plans = [{
    'id': 'route-a', 'vehicle_id': 'vehicle-001',
    'stops': [
        {'station_id': 's1', 'action': 'pickup', 'quantity': 4},
        {'station_id': 's2', 'action': 'dropoff', 'quantity': 1},
        {'station_id': 's3', 'action': 'pickup', 'quantity': 2},
        {'station_id': 's4', 'action': 'dropoff', 'quantity': 5},
    ],
}]
# 原配对可由B转成pickup/dropoff两站路线。A不改B的算法。
```

给B：planner接收`{state, scenario, params, network}`。scenario只编入已可见事件；network是剔除了隐藏事件记录的已知路网视图，支持按at_sec查询已公布未来封路。不给未来请求列表、完整内部配置或未公布事件时间表。

给D：A内部query为`query(source_id, destination_id, closed_edge_ids=...)`。`OpenNetworkAdapter(v1_network)`仅在闭边集合为空时委托旧路网；非空显式NotImplementedError，不能假装修路已接入。正式签名/在途策略由E/D确认。

给C：`evidence/state-sequence.json`为执行器实际导出的9帧，含双车忙与排队、沿路位置、多站重规划、暂停、事件与终态；**根字段test_only=true**，B/D使用显式合成替身，不是HTTP响应实测或冻结Schema。用于C先做Mock，不能自动回退到生产。

## 3 安装与复现

工作目录：独立clone根目录。实际环境Python **3.12.16**、Node **24.15.0**；仓库文档的Node20未在本次复验。后端31项锁依赖未新增，pip check通过。

```powershell
git clone --branch feat/a-v2 https://github.com/LinSui-dev/campus-bike-dispatch-system.git campus-v2-A
cd campus-v2-A
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-lock.txt
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m pytest backend/tests/owner_a/v2 -q

# 正常门禁/应用生命周期的DB必须独立，不能指向旧运行的个人配置库。
$env:DATA_PROFILE='fixture'
$env:DATABASE_URL='sqlite:///' + (Join-Path ([System.IO.Path]::GetTempPath()) ('bike-v2-'+[guid]::NewGuid().ToString()+'.db')).Replace('\','/')
.\scripts\check.ps1
.\.venv\Scripts\python.exe -m pytest tests/acceptance -m acceptance -q
.\scripts\check.ps1 -Acceptance
# 最后一条当前应停在旧验收表AC-F01未通过；7项是v1真实验收，不能冒充v2系统验收。

# 重新生成显式替身状态样例（临时DB自动释放，不改用户库）
$env:PYTHONPATH='.;backend'
.\.venv\Scripts\python.exe -m backend.tests.owner_a.v2.export_examples --output artifacts/v2-state-sequence.json

# 当前v1回归应用入口；端口避开既有8000/5173。此命令不会启用未冻结v2 HTTP。
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8012 --workers 1
# 停止：该终端Ctrl+C。独立v2服务调用service.close()，不会保存未完成实验。
```

内部v2运行必须在独立应用/数据库内使用，不得把V2RunService与旧RunManager各自作为并发可写的全局槽接到同一系统。E冻结契约后由A补共享槽和HTTP/WS适配；目前没有假称界面能启动新v2内核。测试全部使用临时库和显式输入；未修改旧A目录、用户测试目录或其运行DB。

## 4 验收证据

A-v2编号为本次模块映射，**不是擅自新增的公共AC编号**。公共FR/T/AC的v2扩充与最终状态由E维护。

|模块验收|具体输入/操作|预期和实际结果|证据|
|---|---|---|---|
|A-v2-Merge|2 req/min场景首15分钟×3，另5 req/min同向重叠；目标外留空、反向OD、跨午夜、重复来源/越界|有效率分别0/6/2/7/0；重叠仅同向；空档显式0；来源更新后409 SOURCE_CHANGED；副本独立；busy创建409。通过|v2/test_merge.py，module.xml|
|A-v2-Fleet|2车各取送2辆，第三路线排队；四站多站路线，容量6/8；缺车、满站及双车抢最后车位|不提前扣库存；第三路线等14秒；部分取送按实际；满位留载；同一空位不重复卸入。通过|v2/test_fleet.py|
|A-v2-Multi|双车各多站；一趟取4/送1/再取2/送5；中途和装车中重规划|载量延续；无负/超载；完成站与当前前往/装卸站锁定；后续替换；revision冲突409；新路线须送出旧载货。通过|v2/test_fleet.py的multi/replan系列，v2/test_service.py|
|A-v2-Clock|15秒小周期单元、930分钟默认900秒检查、暂停/倍速、终点|单元0/15/30/45触发，终点不触发；全天62次到915分钟；暂停不step、位置不变，seq和current_speed一致。通过|v2/test_events_engine.py、test_service.py|
|A-v2-Events|活动倍率与增量、考试周、修路、已预告/突发、绕行与断连|base×倍率乘积＋增量和；半开边界；未来未公布事件不在B对象内；已接纳路段完成，新段遇闭边等待/绕行；恢复后运输继续。通过，仅合成路网|v2/test_events_engine.py|
|A-v2-Conservation|单独930分钟；另930分钟+双车多站+自动检查+三类事件|每个公开边界及实际转移守恒，931帧，双多站路线完成，三类事件均生效。通过，不是D正式全天素材验收|v2/test_events_engine.py的all_day系列|
|A-v2-Local|固定注入请求t1/t16、固定2辆补车、100米/36kmh、装卸每辆1秒|t1失败、t4运输2、t14卸完、t16借车成功、t46骑行归还；成本200辆·米。通过，合成固定刺激|v2/test_events_engine.py::test_local_shortage_then_transport_arrives_and_borrow_recovers_at_recorded_times|
|A-v2-Metrics|发布步长60秒，但t14卸车；满站/排队/行驶|s2缺车14秒，s4缺车60秒，总74/60站·分钟；按真实载量计成本，等待与运力占用可查；ETA与实际到站分开。通过|v2/test_events_engine.py::test_shortage_integrates_exact_transfer_time_between_published_boundaries、test_fleet.py的ETA/partial测试|
|A-v2-Persist|装车2辆在途stop/reset保存/舍弃；插入后抛错；异常关闭重启；并发创建|车载不假装还库；单事务回滚；保存失败留槽可重试/舍弃；异常无不完整历史；仅一个创建成功。通过|v2/test_service.py|
|A-v2-Samples|执行器导出9帧|test_only标识、内部草案状态、位置/载量/路线/剩余站/实际取送量/事件/seq可读。通过，不是C截图或WS真实联调|evidence/state-sequence.json|

实际命令与结果：

|检查|命令|实测|原始记录|
|---|---|---|---|
|依赖|.venv python --version、pip check；node --version|Python3.12.16，Node24.15.0，No broken requirements found|environment.txt、node.txt、dependencies.txt|
|v2模块|pytest backend/tests/owner_a/v2 -q --junitxml=...|**76 passed，0 failed**，1条锁依赖既有TestClient弃用提示|module.txt、module.xml|
|常规门禁|scripts/check.ps1，独立fixture临时DB|**690 passed（原614＋新增76）**；基线与前端类型/构建通过，退出0|regular-gate.txt|
|旧真实验收回归|pytest tests/acceptance -m acceptance -q|**7 passed**；这些是现有v1真实A/B/D用例|v1-acceptance-regression.txt；formal-gate.txt也重跑7项|
|正式门禁|scripts/check.ps1 -Acceptance，独立DB|690通过、构建通过、旧7项通过；**AC-F01 is not passed**，脚本退出1。未将其写成v2验收通过|formal-gate.txt|

首轮有一条单元预期把满站仍载货状态误写为unloading，实际应为blocked，已按物理预期纠正并保留对载量/库存/恢复的断言。另经复查补充预测对象内容隔离、步长对齐、max_dispatch及跨步缺车积分的回归；没有跳过/删除失败断言或制造通过。未声称远程CI已通过。

## 5 依赖与集成

- 提案：`docs/integration/requests/A-v2-车队场景事件契约.md`，状态proposed。请E协调A/B/C/D冻结：v2 Schema/版本/URI、ETA含义、未来余量承诺、装卸粒度、在途遇封路、事件叠加/可见性、来源时间轴及共享运行槽。
- B对接：在本服务的planner视图上生成每车有序停靠点；实际库存和位置只由A写。内部默认参考2车×20，预测窗口沿用Params.horizon_min=30，自动周期900秒；默认装/卸每辆单车6秒仍是待确认内部默认，不是实测常数。
- D对接：按输入闭边集算路；当前正常路网可以显式OpenNetworkAdapter，闭边未实现就501/NotImplementedError，禁止静默忽略。D的全天/活动/考试周模板与封路样例未合入本分支。
- C对接：先消费带test_only的状态序列作为Mock。v2 API/WS尚未接线，不能宣称真实刷新恢复；v1恢复路径由旧7项及原回归保持。
- 替身文件只有`backend/tests/owner_a/v2/support.py`中的QueryDouble及owner_a的DispatchDouble、测试固定planner；生产模块没有导入tests。V2RunService也没有自动开启Mock开关。切真实实现时替换query_factory、dispatcher_factory及planner，由E统一契约样例验证，不改库存写入所有权。
- DB：仅新增内部campus_flow_v2_runs，旧v1表/数据不改；历史含实际engine版本a-v2-internal-1、Python/NetworkX版本、完整初始配置、v2选项、状态序列、命令。异常不写半条结果；不恢复未完成运行。
- E最小复验顺序：先跑76项同输入单元；确认合并/封路契约；接B/D并重复多车/重规划/事件案例；再由A补正式API/WS和共享槽/批量适配，接C验证暂停/刷新/Mock关闭；最后D正式930分钟及E真实全系统验收。不要把本报告自动替换公共acceptance.json。

## 6 限制与未完成项

|事项|当前证据/复现|影响|责任与下一步|
|---|---|---|---|
|v2机器契约未冻结|contracts仍1.1.0；旧远程14/15仍单段范围|公共v2 API/WS、运行槽统一与批量协议未接入，不能从现有界面声称运行v2|E协调冻结，A补其归属的适配，B/C/D同步|
|B/D真实v2依赖未接|目前固定路线、合成路网及零需求估算替身|只证明A执行正确，不证明提前调度效果或真实绕行|B/D交接后E整合复验|
|规划承诺为当前余量的保守账本|同一批库存/空位不重复许给多路线；真实借还可让计划过期|未来预计归还可支持的计划可能被保守拒绝；允许实际部分取送|E/B确定预测余量与保留策略|
|在途封路策略待确认|已接纳路段完成，新段查闭边|未模拟在道路中点紧急掉头，不能隐含宣称已实现|E/D确认或提供新端口后A适配|
|图上位置精度|总米距决定时间；像素弧长决定沿路示意位置|米/像素比不同路段时视觉位置是近似|F注明；需要分段精度则E/D另定数据格式|
|旧正式验收被F项阻止，v2系统验收未建立|formal-gate日志AC-F01|本次不标全P0、v2系统或课程交付完成|E/F处理旧表；E另立v2验收与真实记录|
|Node20、真实浏览器截图和CI未执行|本次Node24构建、模块/后端回归|不冒充基线Node20/新C界面/远端CI通过|C/E按正式环境复验|

## 7 给F的文档素材

- A实现的增量：有限实体车队替代无限并行运输；路线可多站、实际载量逐站变化；FIFO等待，装卸耗时，满站留载；重规划保留当前已开始停靠点；隐藏事件在A内预生成需求但只把允许可见内容交B。
- 真实时间与简化：用户借车仍按离散桶起点执行；事件生效/结束必须对齐步长；车辆行驶与服务在整数秒事件时刻推进；到期路段不瞬移，停止/终点不假装卸完，零量检查至少1秒。位置是沿路示意，不是GPS。
- 统计：车辆数=停车+骑行+等待还车+车上载货；排队计划和未开始取车不计载货。成本用实际载量×实际行驶米距；空驶距离另列；queue_wait_sec只含已分配路线，pending/total另列；缺车/满位按真实转移时点积分，利用率按模拟时间。
- 全部新增测试素材为合成固定输入与明确测试端口。930分钟试验只证明内核守恒/边界；不是D课表的实际调查，也不证明某算法更好。没有生成新地图、伪造实测OD、系统截图、论文或PPT。
- 实际贡献：A归属的内部执行器、服务与持久化、76项模块测试、状态样例、契约提案和交接。其他成员贡献、组号/姓名/评分由团队确认，不代填。

## 8 E接收结论

- 复验基线/提交与命令：待E填写。
- 通过/失败、证据路径：待E填写。
- 结论：未接收；accepted / returned只能由E填写。A内部模块ready不等于全角色集成已accepted。
- 退回负责人/修复要求/复验：待E填写。
- 系统综合结果路径：待E建立v2真实验收记录。
