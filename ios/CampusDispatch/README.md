# 单车调度 · 调度员 iOS 端

告诉调度车司机：现在去哪个站、取/送几辆、几点前到、为什么（来自规划器的预测），并在有新任务、到下一站、道路受阻、封路时提醒和振动。
数据来自后端 `GET /api/sim/driver?vehicle_id=…`，每 0.8 秒刷新一次；地图道路来自 `GET /api/sim/setup`。

## 运行

1. 启动后端（仿真页能用即可）。真机要访问电脑，后端需监听局域网：`--host 0.0.0.0`。
2. 打开 `CampusDispatch.xcodeproj`（或改了 `project.yml` 后先执行 `xcodegen generate`），选择模拟器运行。
3. 在电脑的仿真页点「开始仿真」，手机端自动显示任务。左上角切换车辆，右上角齿轮修改服务器地址：
   - 模拟器：`http://localhost:8000`
   - 真机：`http://<电脑局域网 IP>:8000`（同一 Wi‑Fi；真机安装需要在 Xcode 里选择自己的 Apple ID 作为签名团队）

演示时建议把仿真调到 10×–30×，否则一条路线几秒就执行完了。

## 结构

- `Sources/DriverStore.swift`：轮询、与上次状态比较生成提醒、触感反馈
- `Sources/TaskViews.swift`：当前任务卡、路线停靠列表
- `Sources/CampusMap.swift`：校园小地图（道路、封路、站点库存、本车路线，自动缩放到路线附近）
- `Sources/ContentView.swift`：主界面、车队概况、设置
