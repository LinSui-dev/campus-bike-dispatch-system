# 成员 C · Campus Flow v2 前端交接

## 1 身份与范围

- 成员 C，前端。日期为 2026-12-09。状态为 **ready**（前端自测范围，待 E 复验）。
- 公共基线 `ced5e16b68c828772f98042d4480d00c0ac99548`（`docs/campus-flow-v2`），被测代码 `efa57580dd0d74ff62c83c5c26f646b0fbe1f0f7`。
- 远程交付分支 [feat/c-v2](https://github.com/LinSui-dev/campus-bike-dispatch-system/tree/feat/c-v2)。按相邻 A、D 角色已有 v2 命名新建分支。最终远程 HEAD 以推送后交接消息为准。
- 对应 v2 手册 C 的四项任务和 v1 回归 AC-C01～AC-C04、AC-D03 的地图显示部分，对应 FR01～FR04、FR06、FR09、FR10 及 T09、T10、T12～T15。
- 本次覆盖地图、场景预览与创建的 Mock 工作流、全天预设入口、热力图、车队和事件界面。真实合并、有限车队、自动调度与事件状态接入待 E 冻结接口并与 A/B 联调。

## 2 成果与入口

- `frontend/src/components/CampusMap.vue`、`frontend/src/style.css` 修复地图缩放、拖动约束、四边裁剪、选址视角和窗宽变化。比例热力图使用可借库存 ÷ 容量，始终显示实际借车数量。调度车位置由快照驱动，同位置车辆以图标偏移区分，暂停时保留快照位置。
- `frontend/src/components/{GlobalControls,MergeScenario,FlowEvents,MockControls}.vue`、`frontend/src/App.vue` 与 `frontend/src/pages/{OverviewPage,ControlPage,DispatchPage,ExperimentsPage}.vue` 更新页面和入口。运营总览可选全天场景并启动，仿真控制可合并场景和设置下一次运行的自动调度，智能调度页显示车队。批量初始选择仍与当前批量时长匹配，全天预设可手选。
- `frontend/src/{api,transport,campusFlow}.ts`、`frontend/src/stores/{config,runtime}.ts` 维护页面投影、场景切换与快照恢复。保留 `contract_version=1.1.0` 和现有 REST/WS 字段。新页面所需的前端视图模型定义在 `campusFlow.ts`，待约定的适配入口为 `api.ts`。
- `frontend/src/mocks/{transport,campusFlow}.ts` 为显式 Mock 提供合并、合成全天场景和仿真状态投影。`frontend/playwright.config.ts` 与 `frontend/tests/{campus-v2,frontend}.spec.ts` 提供浏览器复验。
- `#/overview` 选择「全天上课日」，会将运行时长设为 930 分钟。`#/control` →「合并已有场景」按来源的钟表时间生成预览；目标窗口或来源勾选变化后重新预览；来源数据变化由服务端或替身判定。`#/dispatch` 显示车队载量与状态。
- Mock 消息 `/fixture/merge/preview` 接收 `{source_ids, start_minute, duration_min}`，创建消息 `/fixture/merge` 另带 `{id, name, source_fingerprint}`。这些路径仅在浏览器 Mock 内部使用。实跑 `/api/v1/runs` 接收原公共 RunRequest，全天预设 ID 为 `campus-class-day`。

## 3 安装与复现

从独立检出的 C 分支仓库根目录执行。自测使用 Windows、Node 24.15.0、npm 11.12.1、Python 3.11.9、Playwright 1.58.2 Chromium Headless Shell 145.0.7632.6。

```powershell
npm.cmd --prefix frontend ci
python -m venv .venv
$env:Path = (Join-Path $PWD '.venv/Scripts') + ';' + $env:Path
python -m pip install -r backend/requirements-lock.txt
Push-Location frontend
npx.cmd playwright install chromium --only-shell
Pop-Location
python scripts/check_baseline.py
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test -- --reporter=line

# 从 C 工作区复验 D 的真实校区数据，使用另一工作树和独立临时 DB
git fetch origin feat/d-v2
git worktree add --detach ../campus-flow-d-check 6512f07296e90e18c59b3b1d777b4c62142708d4
$env:C_TEST_DATA_PROFILE = 'campus'
$env:C_TEST_BACKEND_ROOT = (Resolve-Path ../campus-flow-d-check).Path
npm.cmd --prefix frontend test -- tests/campus-v2.spec.ts --grep '关闭 Mock' --reporter=line --output ../artifacts/c-browser-campus
Remove-Item Env:C_TEST_DATA_PROFILE,Env:C_TEST_BACKEND_ROOT
```

Playwright 使用 15173（Mock）、15174（真实浏览器入口）、18015（真实后端）和当前 C 工作区的进程独立 SQLite 文件，结束时关闭服务。手动运行 Mock 时，在 C 工作区设置 `$env:VITE_USE_MOCK = 'true'` 后执行 `npm.cmd --prefix frontend run dev -- --port 15173`，以 Ctrl+C 停止。切换到真实服务时重启 Vite，设置 `VITE_USE_MOCK=false` 和对应的 `BACKEND_URL`。真实 v1 模式会明确显示尚待接入的 v2 操作。

## 4 验收证据

|范围|输入及操作|实际结果|证据|
|---|---|---|---|
|地图与选址，AC-C03 回归|Mock 显示道路；放大后向东南西北拖到底；进入选址；调至 470 像素宽；点全图|四轴到边误差不超过 2 像素，留白点击不打开表单，选址前后视角一致，窄窗居中且无横向滚动|[左](evidence/v2/map-edge-left.png) / [右](evidence/v2/map-edge-right.png) / [上](evidence/v2/map-edge-top.png) / [下](evidence/v2/map-edge-bottom.png) / [选址](evidence/v2/map-zoom-placement.png) / [窄屏](evidence/v2/map-narrow.png)|
|地名层与全天入口|真实 v1 HTTP/WS，D 分支 `6512f07`、campus profile、种子 42，在首页选择全天后启动并暂停刷新|普通和详细地图切换成功，署名在地图框外。请求含 930 分钟，状态从 07:00 起，重载后仍暂停且仿真时间一致，最后舍弃重置|[普通](evidence/v2/campus-overview-labels.png) / [详细](evidence/v2/campus-detailed-labels.png) / [真实暂停恢复](evidence/v2/campus-day-real-v1.png)|
|场景合并|Mock 选早课及 07:30 开始的早课副本；先填 120 分钟再改 180 分钟；注入来源变化和保存故障|越界可读且表单保留；2 条有向 OD，预计 120 次，07:30–08:00 同向有效率 0.6 次/分钟；确认零需求末段；来源变动要求重新预览；取消不写入，保存失败可沿用 ID 重试，成功后进入可编辑副本|[预览](evidence/v2/merge-preview.png) / [来源变化](evidence/v2/merge-source-changed.png)|
|库存热力图|Mock 初始库存 0/20、10/20、20/20，再查看运行库存|三档颜色可区分，图标有实际辆数，说明有 0%、50%、100%，运行时以快照更新|[三档库存](evidence/v2/map-inventory-bands.png)|
|自动调度、车辆与三类事件|Mock 全天、贪心、种子 42。开启自动调度、检查事件状态并观察首辆调度车；暂停、切页并刷新|大型活动从预告到生效和结束，考试周显示生效；突发施工生效前隐藏，生效时标记 e2，结束后移除。15 分钟联调点出现载货车辆；暂停、切页和刷新后位置与时钟一致；无手动派车请求|[事件与热力](evidence/v2/run-events-heatmap.png) / [车辆暂停](evidence/v2/fleet-paused.png) / [刷新恢复](evidence/v2/fleet-recovered.png)|
|Mock 关闭与 v1 回归|浏览器访问真实 fixture/campus 服务；AC-C01～C04 执行运行、重置、断线恢复、道路站点、批量与历史用例|真实 HTTP 读取站点，业务待接入口显示状态，无 Mock 标记及夹具存储。既有 AC-C01～C04 浏览器模块用例通过|[关闭 Mock](evidence/v2/mock-off.png) / [浏览器结果](evidence/v2/browser-summary.json)|

- 基线检查通过，前端类型检查及生产构建通过。浏览器套件 10 项通过，含 4 项 v2 用例；单独使用 D 真实校区数据 1 项通过。平台正式门禁由 E 在合并后的 v2 集成环境执行。
- 后端真实校区复验使用 D 的数据与该分支上的 v1 服务。车队、事件与合并截图标为 Mock，所用需求及状态仅用于浏览器自测。

## 5 依赖与集成

- D 已提供 4500 × 3163 普通/详细 SVG、署名和 `campus-class-day`。现有 `/assets/campus/` 发布目录可直接读取两套 SVG，缺少普通 SVG 时可回退 `image_url`。详细层阈值为当前全图缩放级别 +0.75。
- E 需审核 [C v2 前端接入提案](../../integration/requests/C-v2-前端接入.md)，协调合并来源指纹错误、已生效与可见事件、车队位置和载量、自动调度选项及 REST/WS 版本。A 私有实现参照 `8aede32a3a3afd62dbd2c45ff8f137827d9df012`。
- 等公共接口落地后，在 `frontend/src/api.ts` 接入正式传输并在 `frontend/src/stores/runtime.ts` 复验版本、当前运行 ID 与序号。C 的合并流程、暂停刷新、事件可见性与车队状态验收输入在 `frontend/tests/campus-v2.spec.ts`，真实 v2 验收须关闭 Mock。
- C 无数据库迁移需求。真实测试用隔离 DB 以导入 D 最新预设，旧数据库的预设更新由 A/E 协调。

## 6 限制与未完成项

|问题|复现|影响|责任人|下一步|
|---|---|---|---|---|
|v2 HTTP/WS 接口待冻结和接入|在公共基线关闭 Mock，打开合并或自动调度|显示接口待接入；真实合并、真实车辆暂停恢复、自动调度和事件状态待验收|E、A、C，预测由 B 配合|E 协调公开样例与标准，A 公开服务，C 接入后复验|
|全天系统实验与封路后真实调拨路径待集成|用完整 v2 运行至终点并核对守恒、缺车时刻和延迟|本次实测覆盖全天预设的 930 分钟请求、启动、暂停和恢复；全天跑完及真实业务指标由 E 记录|E、A、B、D|使用真实模块和已确认模板复验|

## 7 给 F 的文档素材

- 使用 `campus-overview-labels.png`、`campus-detailed-labels.png` 与 `campus-day-real-v1.png` 展示 D 的校区底图、随缩放显示的地名和全天入口。底图署名为校方手绘图及 © OpenStreetMap contributors，需求模板采用 D 的合成课表假设。
- 合并、车队与事件的截图可用于说明界面机制，图注标为 Mock。F 以 E 后续记录的真实证据为依据填写运行指标。

## 8 E 接收结论

- 复验基线、实际命令和结果：待 E 填写。
- 证据路径与接收结论（accepted / returned）：待 E 填写。
- 退回要求、复验结果及综合记录：待 E 填写。
