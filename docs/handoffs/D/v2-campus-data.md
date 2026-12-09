# D · v2 地图与数据交付

状态为 draft。基线为 ced5e16，交付分支为 feat/d-map。

- 普通和详细地名 SVG、发布 PNG 已移除图内标题和左下说明，尺寸仍为 4500 × 3163。图外应显示原署名「依据校方手绘图及 © OpenStreetMap contributors 概化」。详细 SVG 对应放大图层，缩放切换交 C 接入。
- campus-class-day 从 07:00 到 22:30，沿用已有站点与 OD 方向，分时权重与总量见 data/campus/class-day-demand-notes.json。57 条有效有向 OD 合计约 400.65 个预期请求。倍率窗口覆盖全天，空档显式为零。现有八场景保留。
- NetworkService.route_with_closures 接受明确的封闭边集合，封闭原始边的所有拆分段，保持原 route 调用兼容。闭边查询使用独立视图，不复用开放路径缓存。E 确认后可将该入口纳入公共端口。
- data/campus/event-examples-draft.json 提供大型活动、考试周和修路输入草案。事件时钟、可见性、叠加规则由 E 协调后交 A/B 接入。

验证记录为 D 测试 21 项通过，全天预设通过现有 Scenario Schema，57 条 OD 均可达。E036 关闭后 M10 到 M13 从 266.43 米绕行至 349.97 米。跨校区边关闭后返回 UNREACHABLE，恢复后路径与原结果一致。基线检查通过。前端缩放与事件时钟待联调。
