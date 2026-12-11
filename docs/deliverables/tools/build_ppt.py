# -*- coding: utf-8 -*-
"""按北交红色模板（北交红色模板.pptx）重新生成答辩 PPT。

内容按 redesign 分支最新系统（工作日按课表场景 + 多站派车 + iOS 端 + 热力图回放 + 性能优化）
与每位同学的实际任务组织，每页含页码与讲述人（成员代称 A～F，姓名待确认），贡献/评分表评分列留空。
"""
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[3]
FIG = ROOT / "docs/deliverables/source/figures"
MAP = ROOT / "data/campus/campus_map.png"
TEMPLATE = Path(r"E:/大学课程/ppt模板/北交红色模板.pptx")
OUT = ROOT / "docs/deliverables/source/答辩PPT.pptx"

FONT = "微软雅黑"
C_DARK = RGBColor(0x33, 0x33, 0x33)
C_RED = RGBColor(0xA6, 0x1B, 0x1B)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)

prs = Presentation(str(TEMPLATE))

# 删除模板自带示例页，保留母版与版式（同时释放关系，避免重复 partname）
xml_slides = prs.slides._sldIdLst
for sldId in list(xml_slides):
    rId = sldId.get(qn("r:id"))
    if rId is not None:
        prs.part.drop_rel(rId)
    xml_slides.remove(sldId)


def _ea(run, name=FONT):
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        e = rPr.find(qn(tag))
        if e is None:
            e = rPr.makeelement(qn(tag), {})
            rPr.append(e)
        e.set("typeface", name)


def _set_text(ph, text, size=None, bold=None, color=None):
    ph.text = text
    for para in ph.text_frame.paragraphs:
        for run in para.runs:
            _ea(run)
            if size:
                run.font.size = Pt(size)
            if bold is not None:
                run.font.bold = bold
            if color is not None:
                run.font.color.rgb = color


def add_slide(layout_idx):
    return prs.slides.add_slide(prs.slide_layouts[layout_idx])


def find_ph(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def _footer(slide, idx, speaker):
    tb = slide.shapes.add_textbox(Inches(11.0), Inches(7.05), Inches(2.0), Inches(0.35))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    _set_text_p(p, str(idx), 11, color=RGBColor(0x88, 0x88, 0x88))
    tb2 = slide.shapes.add_textbox(Inches(0.5), Inches(7.05), Inches(4.5), Inches(0.35))
    tf2 = tb2.text_frame
    tf2.word_wrap = True
    p2 = tf2.paragraphs[0]
    _set_text_p(p2, f"讲述人：{speaker}", 11, color=RGBColor(0x88, 0x88, 0x88))


def _set_text_p(paragraph, text, size, bold=False, color=C_DARK):
    run = paragraph.add_run()
    run.text = text
    _ea(run)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def content_slide(title, speaker, bullets, idx, font_size=15):
    slide = add_slide(1)
    t = slide.shapes.title
    if t is not None:
        _set_text(t, title)
    body = find_ph(slide, 1)
    if body is not None:
        tf = body.text_frame
        tf.text = ""
        for i, b in enumerate(bullets):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(8)
            _set_text_p(p, ("• " + b) if b else "", font_size)
    _footer(slide, idx, speaker)
    return slide


def image_slide(title, speaker, path, caption, idx, width_in=7.5):
    slide = add_slide(1)
    t = slide.shapes.title
    if t is not None:
        _set_text(t, title)
    if Path(path).exists():
        slide.shapes.add_picture(str(path), Inches((13.333 - width_in) / 2), Inches(1.5),
                                 width=Inches(width_in))
    tb = slide.shapes.add_textbox(Inches(1.0), Inches(6.4), Inches(11.3), Inches(0.6))
    p = tb.text_frame.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    _set_text_p(p, caption, 12, color=RGBColor(0x88, 0x88, 0x88))
    _footer(slide, idx, speaker)
    return slide


def table_slide(title, speaker, headers, rows, idx, font_size=11.5):
    slide = add_slide(1)
    t = slide.shapes.title
    if t is not None:
        _set_text(t, title)
    n_rows = len(rows) + 1
    n_cols = len(headers)
    gt = slide.shapes.add_table(n_rows, n_cols, Inches(0.8), Inches(1.5),
                                Inches(11.7), Inches(0.45 * n_rows))
    table = gt.table
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        cell.text = h
        cell.fill.solid()
        cell.fill.fore_color.rgb = C_RED
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                _ea(r)
                r.font.size = Pt(13)
                r.font.bold = True
                r.font.color.rgb = C_WHITE
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            cell = table.cell(i + 1, j)
            cell.text = str(v)
            for p in cell.text_frame.paragraphs:
                for r in p.runs:
                    _ea(r)
                    r.font.size = Pt(font_size)
    _footer(slide, idx, speaker)
    return slide


def member_slide(member, role, v1_tasks, v2_tasks, deliverable, idx):
    slide = add_slide(1)
    t = slide.shapes.title
    if t is not None:
        _set_text(t, f"{member} · {role}")
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.5), Inches(11.7), Inches(5.4))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    _set_text_p(p, "第一轮（v1 基线）", 14, bold=True, color=C_RED)
    for tsk in v1_tasks:
        pp = tf.add_paragraph()
        _set_text_p(pp, "• " + tsk, 13)
    p2 = tf.add_paragraph()
    p2.space_before = Pt(8)
    _set_text_p(p2, "第二轮（v2 真实性）", 14, bold=True, color=C_RED)
    for tsk in v2_tasks:
        pp = tf.add_paragraph()
        _set_text_p(pp, "• " + tsk, 13)
    p3 = tf.add_paragraph()
    p3.space_before = Pt(8)
    _set_text_p(p3, "成果：" + deliverable, 13, bold=True)
    _footer(slide, idx, member)
    return slide


# ------------------------------------------------------------------ 幻灯片
# 1 封面
s = add_slide(0)
t = s.shapes.title
if t is not None:
    _set_text(t, "校园共享单车智能调度与可视化仿真系统")
sub = find_ph(s, 1)
if sub is not None:
    _set_text(sub, "组号：（待确认）   成员：A～F（姓名待确认）\n课程：智能交通专题 · 方案B（软件仿真/平台原型）", size=16)
_footer(s, 1, "全体")

# 2 项目总览
content_slide("项目总览", "F", [
    "目标：用仿真复现校园一天的潮汐借还，以预测+调度算法提前搬车，量化不同策略效果。",
    "后端 FastAPI（仿真引擎+调度算法）· 网页 Vue3 控制台 · iOS SwiftUI 调度员端。",
    "数据：双校区 25 站（默认启用 14 站、565 车位），82 节点/109 边路网，工作日按课表场景。",
    "算法：不调度 / 单段配对（贪心·最小费用流）/ 最近邻 / ALNS；fluid-v2 与生灭过程两种预测。",
    "亮点：三种热力图回放、算法对比平台、iOS 任务下发、约 11 倍性能优化。",
], 2)

# 3 分工总览
table_slide("六人分工总览", "F", ["成员", "职责", "核心交付"], [
    ["A", "后端与仿真", "引擎/运行管理/持久化/REST·WS；有限车队/多站执行/事件/合并"],
    ["B", "预测与派车", "fluid-v2/生灭过程/多站派车/ALNS/统计实验"],
    ["C", "前端", "五页面/热力图回放/车辆·事件/iOS端/算法对比/站点设置"],
    ["D", "地图与数据", "底图/路网/站点/工作日场景/事件模板/封路"],
    ["E", "联调与验收", "契约/集成/全天运行/功能审计/验收"],
    ["F", "论文与PPT", "论文/PPT/运行说明/来源索引"],
], 3)

# 4～9 各成员任务
member_slide("成员 A", "后端与仿真", [
    "离散事件仿真引擎（借还/改道/等待/守恒）",
    "运行管理、单实验槽、持久化与历史快照",
    "REST/WebSocket 接口与统一错误体",
], [
    "有限实体车队（2 辆×20）与多站路线执行、重规划",
    "三类事件生效与可见性过滤、封路上下文",
    "自动调度时钟触发与实际执行、场景合并校验",
], "67（v1）+ 76（v2）项模块测试", 4)

member_slide("成员 B", "预测与派车", [
    "库存约束流体预测 fluid-v2（需求水位曲线）",
    "供需估算与三种配对策略（无调度/贪心/最小费用流）",
    "批量组合与统计汇总",
], [
    "多站派车规划（单段配对/最近邻/ALNS）",
    "生灭过程最优库存（可选目标方法）",
    "统计推断（配对 t/Wilcoxon/Holm）与 30 种子×420 次实验",
], "561 项模块测试；ALNS 最优性 57/60", 5)

member_slide("成员 C", "前端", [
    "五页面（总览/站点/控制/调度/实验）",
    "地图交互、REST/WS 客户端、显式 Mock",
], [
    "全屏底图+悬浮面板的仿真控制台改版",
    "需求/未满足/预测风险三种热力图与时间轴回放",
    "算法对比平台（单槽可取消）、站点设置页",
    "iOS 调度员端（任务/车辆状态/校园地图/提醒）",
], "浏览器套件 10 项通过", 6)

member_slide("成员 D", "地图与数据", [
    "2.5D 底图与加权路网、14 站、八场景",
    "站点投影、路径计算、跨校区链",
], [
    "工作日（按课表）场景：由站点属性合成潮汐需求",
    "大型活动/考试周/修路三类事件模板",
    "封路绕行（route_with_closures）与地名/署名",
], "21 项模块测试；封路绕行 266→350 米", 7)

member_slide("成员 E", "联调与验收", [
    "公共契约维护与串行集成",
    "120 组对照实验与五页面真实证据",
], [
    "v2 全联调与薄适配层（HTTP/WS 分流）",
    "全天 930 分钟真实运行与功能审计",
    "8 项业务验收、10 项浏览器、契约冻结",
], "763 passed；8 acceptance；10 browser", 8)

member_slide("成员 F", "文档与课程交付", [
    "论文、答辩 PPT、运行说明、来源索引",
], [
    "整理两轮方法/数据假设/验收/实验结果",
    "更新论文与 PPT、标注版本/参数/种子/来源",
], "论文（≥30 页）+ 答辩 PPT + 索引", 9)

# 10 需求
content_slide("需求分析", "A", [
    "功能需求 FR01～FR13：底图路网、站点、工作日场景、运行控制、借还、监测、预测、多站派车、调度、实验、热力图、iOS端、持久化。",
    "用户角色：研究/管理（调参/看仿真/做对比）与调度员（看手机任务）。",
    "关键规则：守恒（含车载库存）、单槽、结构冻结、命令幂等、异常不写历史。",
    "非功能：固定种子可复现、每阶段守恒、本地可运行、一天仿真快速跑完、播放不卡顿。",
], 10)

# 11 架构
content_slide("系统总体架构", "A", [
    "三端：FastAPI（引擎+算法+接口）· Vue3（研究控制台）· SwiftUI（调度员 iOS 端）。",
    "后端分层：network / engine / dispatch / services / sim / experiments。",
    "数据流：配置 → 工作日需求与事件 → 引擎逐步推进 → 定期预测·派车 → 指标与热力返回。",
    "单一推进者原则：只有运行管理器推进引擎；前端/iOS 不写库存、调度只出计划。",
    "持久化：SQLite + SQLAlchemy，历史快照独立于当前站点表。",
], 11)
image_slide("双校区 2.5D 底图与路网", "D", MAP, "82 节点 / 109 边，唯一跨校区链 469 米", 12, width_in=8.5)

# 12 需求与事件建模
content_slide("需求与事件建模", "B", [
    "工作日（按课表）：由站点属性合成，24 条课表/三餐“流”+ 全天零散出行（60 次/小时）。",
    "时段内用三角形到达曲线离散成 5 分钟需求率；跨校区按亲和度折算（0.05）。",
    "三类事件：体育馆活动（到场/散场）、考试周（晚间自习）、修路（13:00–17:00 封边）。",
    "事件提前公告开关：开启提前 30 分钟可见、可预先布局；关闭发生才可见。",
], 13)

# 13 关键设计：预测
content_slide("关键设计：站点库存预测", "B", [
    "fluid-v2：流体期望推演 30 分钟窗口，取“需求水位曲线”最低点作缺口，识别先借后还。",
    "安全库存 S_i = max(safety_stock, Q95(Poisson(B))−B)，需求越大余量越多。",
    "生灭过程（Raviv & Kolka 2013）：库存看作生灭过程，价值迭代求 F(x) 与可接受区间。",
    "两种方法可切换对照：fluid-v2 默认，birth-death 显式建模溢出、利于降满站。",
], 14)

# 14 关键设计：多站派车 + ALNS
content_slide("关键设计：多站派车与 ALNS", "B", [
    "供需账本：StationBook 维护每站盈余/缺口余量，多车共享防抢站；每站有取/送截止时刻。",
    "五种方法：不调度 / 单段配对·贪心 / 单段配对·最小费用流 / 最近邻 / ALNS。",
    "ALNS（Ropke & Pisinger 2006）：最近邻为初始解；随机/最差/相关性移除 + 贪心/后悔值插入。",
    "目标=缺口×100+溢出×100+晚到+行驶+末尾带载；每 20 轮自适应权重、模拟退火接受。",
    "穷举交叉验证：60 算例中 57/60 达最优；优势在满站时长（约为最近邻 1/3～1/5）。",
], 15)

# 15 系统实现：控制台与热力图
content_slide("系统实现：控制台与热力图回放", "C", [
    "仿真控制台：全屏底图+悬浮面板；站点颜色/调度车/路线/封路/活动范围；运行条与指标卡。",
    "右侧面板：调度决策日志（含 ALNS 收敛曲线）、站点分析、全天趋势，可收起。",
    "三种热力图：需求 / 未满足（缺车+满站拒还）/ 预测风险；时间窗 15 分钟/1 小时/当天。",
    "时间轴回放：拖回任意时刻查看当时地图状态；站点设置页可改位置/车位/初始库存/启用。",
], 16)

# 16 系统实现：iOS 调度员端
content_slide("系统实现：iOS 调度员端", "C", [
    "SwiftUI（iOS 17，XcodeGen 生成工程），每 0.8 秒轮询 /api/sim/driver。",
    "任务列表：当前与后续任务，含去哪个站、装/卸多少辆、几点前到、为什么去（来自预测）。",
    "车辆状态（行驶/等待/装卸进度）与完整校园地图（缩放拖动、跟随本车、封路/站点叠加）。",
    "新任务弹出横幅并振动；算法输出从图表变为调度员可直接执行的指令。",
], 17)

# 17 系统实现：性能优化
content_slide("系统实现：仿真性能优化", "B", [
    "完整一天仿真（无界面、ALNS）：272 秒 → 23.7 秒，约 11 倍，借车成功率逐位相同。",
    "六项热点优化：需求率积分二分、封路路径缓存、偏离度降频、站点余量最小值、场景缓存、省深拷贝。",
    "实时播放：生产者—消费者缓冲，计算与显示解耦，帧间最长 0.56 秒（120×）/0.24 秒（600×）。",
    "正确性：同种子优化前后逐项指标一致；回归测试全部通过（数据需同机重测注明环境）。",
], 18)

# 18 结果 v1
image_slide("实验结果 v1 · 借车成功率", "E", FIG / "fig_borrow_success_rate.png",
            "8 场景 × 3 策略 × 5 种子 = 120 组，贪心/最小费用流将成功率提升至接近 100%", 19, width_in=9.5)

# 19 结果 v2
image_slide("实验结果 v2 · 多站派车", "E", FIG / "fig_v2_borrow_success_rate.png",
            "4 配置 × 4 方法 × 30 种子 = 420 次；调度 +11.8～+14.5 个百分点", 20, width_in=9.5)
table_slide("实验结果 v2 · 全天真实运行", "E", ["指标", "实际值"], [
    ["请求 / 成功 / 失败", "610 / 569 / 41"],
    ["调度取车 / 送达", "144 / 144（守恒）"],
    ["多站路线 / 最大停靠数", "27 / 6"],
    ["自动检查 / 产生路线", "62 / 25"],
    ["缺车站·分钟", "53.75"],
    ["封路", "16:00–16:30，E133–E138 封闭"],
], 21)

# 20 结果分析
content_slide("结果分析", "E", [
    "v1：无调度高峰场景成功率低至 40.7%～62.7%，调度显著提升；贪心/最小费用流高度重合。",
    "v2：调度比不调度 +11.8～+14.5 个百分点；最近邻/ALNS 显著优于单段配对。",
    "ALNS 优势在满站时长（约最近邻的 1/3～1/5），代价是行驶更多；成功率未胜过最近邻。",
    "生灭过程成功率未优于 fluid-v2，但配合 ALNS 满站时长下降 21%～52%。",
], 22)

# 21 局限
content_slide("局限与真实性说明", "F", [
    "需求率为课表合成的泊松需求，非真实骑行记录；部分道路边长经比例估算。",
    "预测为流体期望近似；自动调度只给空闲车规划（全天队列为 0）。",
    "考试周为晚间窗口调整而非全天模板；真实样例均为预告事件、无突发封路。",
    "重规划/部分取送仅服务层证据；v2 历史不在实验分析页；性能数据需同机重测。",
], 23)

# 22 贡献与评分
table_slide("成员贡献与评分（评分待确认）", "F", ["成员", "职责", "实际贡献", "评分/100"], [
    ["A", "后端与仿真", "引擎、车队、事件、合并、持久化、143 项测试", ""],
    ["B", "预测与派车", "fluid-v2、多站派车、ALNS、生灭过程、561 项测试", ""],
    ["C", "前端", "五页面、热力图回放、车辆·事件、iOS端、浏览器套件", ""],
    ["D", "地图与数据", "底图、路网、工作日场景、事件模板、封路、21 项测试", ""],
    ["E", "联调与验收", "契约、集成、全天运行、验收、审计", ""],
    ["F", "论文与PPT", "论文、答辩 PPT、运行说明、来源索引", ""],
], 24)

# 23 总结
content_slide("总结与展望", "F", [
    "以课表+站点属性合成工作日潮汐需求，离散事件仿真复现校园一天借还。",
    "fluid-v2 水位曲线改进潮汐站点估算；有限车队下 ALNS 显著抑制满站。",
    "三端闭环：网页控制台 + 热力图回放 + iOS 调度员端；约 11 倍性能优化且结果不变。",
    "展望：真实调查数据、忙碌车队排队、考试周全天模板、突发封路样例、强化学习调度。",
], 25)

# 24 致谢（末尾幻灯片）
s = add_slide(10)
t = s.shapes.title
if t is not None:
    _set_text(t, "谢谢，请老师批评指正")
txt = find_ph(s, 13)
if txt is not None:
    _set_text(txt, "北京交通大学 · 智能交通专题")
_footer(s, 26, "全体")

prs.save(OUT)
print("saved", OUT, "slides:", len(prs.slides._sldIdLst))
