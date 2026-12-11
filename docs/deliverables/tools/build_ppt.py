# -*- coding: utf-8 -*-
"""生成答辩 PPT（每页标页码与讲述人，按每位同学的实际任务组织，含贡献与评分表）。

讲述人以成员代称 A～F 标注，真实姓名待团队确认后替换；评分列留空待填。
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
OUT = ROOT / "docs/deliverables/source/答辩PPT.pptx"

FONT = "微软雅黑"
C_DARK = RGBColor(0x1F, 0x3B, 0x57)
C_ACCENT = RGBColor(0x2C, 0x6E, 0xB4)
C_GREY = RGBColor(0x66, 0x66, 0x66)
C_WHITE = RGBColor(0xFF, 0xFF, 0xFF)
C_LIGHT = RGBColor(0xF2, 0xF6, 0xFA)

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def _set_run(run, size, bold=False, color=C_DARK, name=FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = name
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        e = rPr.find(qn(tag))
        if e is None:
            e = rPr.makeelement(qn(tag), {})
            rPr.append(e)
        e.set("typeface", name)


def add_textbox(slide, left, top, width, height):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    return tb, tf


def _footer(slide, idx, speaker):
    tb, tf = add_textbox(slide, 10.9, 7.05, 2.2, 0.35)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.RIGHT
    _set_run(p.add_run(), 12, color=C_GREY)
    p.runs[0].text = str(idx)
    tb2, tf2 = add_textbox(slide, 0.5, 7.05, 4.5, 0.35)
    p2 = tf2.paragraphs[0]
    _set_run(p2.add_run(), 12, color=C_GREY)
    p2.runs[0].text = f"讲述人：{speaker}"


def add_title_bar(slide, text):
    bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(1.0))
    bar.fill.solid()
    bar.fill.fore_color.rgb = C_DARK
    bar.line.fill.background()
    tf = bar.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    _set_run(p.add_run(), 24, bold=True, color=C_WHITE)
    p.runs[0].text = text
    tf.margin_left = Inches(0.5)
    tf.margin_top = Inches(0.12)


def content_slide(title, speaker, bullets, idx, font_size=16):
    slide = prs.slides.add_slide(BLANK)
    add_title_bar(slide, title)
    tb, tf = add_textbox(slide, 0.6, 1.2, 12.1, 5.7)
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(9)
        _set_run(p.add_run(), font_size)
        p.runs[0].text = ("• " + b) if b else ""
    _footer(slide, idx, speaker)
    return slide


def image_slide(title, speaker, path, caption, idx, width_in=7.5):
    slide = prs.slides.add_slide(BLANK)
    add_title_bar(slide, title)
    if Path(path).exists():
        slide.shapes.add_picture(str(path), Inches((13.333 - width_in) / 2), Inches(1.4),
                                 width=Inches(width_in))
    tb, tf = add_textbox(slide, 1.0, 6.4, 11.3, 0.6)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    _set_run(p.add_run(), 13, color=C_GREY)
    p.runs[0].text = caption
    _footer(slide, idx, speaker)
    return slide


def table_slide(title, speaker, headers, rows, idx, col_widths=None):
    slide = prs.slides.add_slide(BLANK)
    add_title_bar(slide, title)
    n_rows = len(rows) + 1
    n_cols = len(headers)
    gt = slide.shapes.add_table(n_rows, n_cols, Inches(0.7), Inches(1.3),
                                Inches(11.9), Inches(0.5 * n_rows))
    table = gt.table
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        cell.text = h
        cell.fill.solid()
        cell.fill.fore_color.rgb = C_ACCENT
        for p in cell.text_frame.paragraphs:
            _set_run(p.runs[0] if p.runs else p.add_run(), 13, bold=True, color=C_WHITE)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            cell = table.cell(i + 1, j)
            cell.text = str(v)
            cell.fill.solid()
            cell.fill.fore_color.rgb = C_LIGHT if i % 2 == 0 else C_WHITE
            for p in cell.text_frame.paragraphs:
                if p.runs:
                    _set_run(p.runs[0], 11.5)
    _footer(slide, idx, speaker)
    return slide


def member_slide(member, role, v1_tasks, v2_tasks, deliverable, idx):
    slide = prs.slides.add_slide(BLANK)
    add_title_bar(slide, f"{member} · {role}")
    tb, tf = add_textbox(slide, 0.6, 1.15, 12.1, 5.8)
    p = tf.paragraphs[0]
    _set_run(p.add_run(), 15, bold=True, color=C_ACCENT)
    p.runs[0].text = "第一轮（v1 基线）"
    for t in v1_tasks:
        pp = tf.add_paragraph()
        _set_run(pp.add_run(), 13.5)
        pp.runs[0].text = "• " + t
    p2 = tf.add_paragraph()
    p2.space_before = Pt(8)
    _set_run(p2.add_run(), 15, bold=True, color=C_ACCENT)
    p2.runs[0].text = "第二轮（v2 真实性）"
    for t in v2_tasks:
        pp = tf.add_paragraph()
        _set_run(pp.add_run(), 13.5)
        pp.runs[0].text = "• " + t
    p3 = tf.add_paragraph()
    p3.space_before = Pt(8)
    _set_run(p3.add_run(), 14, bold=True, color=C_DARK)
    p3.runs[0].text = "成果：" + deliverable
    _footer(slide, idx, member)
    return slide


# ------------------------------------------------------------------ 幻灯片
# 1 封面
s = prs.slides.add_slide(BLANK)
bg = s.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
bg.fill.solid()
bg.fill.fore_color.rgb = C_DARK
bg.line.fill.background()
tb, tf = add_textbox(s, 1.0, 2.2, 11.3, 1.6)
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
_set_run(p.add_run(), 32, bold=True, color=C_WHITE)
p.runs[0].text = "校园共享单车智能调度与可视化仿真系统"
tb2, tf2 = add_textbox(s, 1.0, 4.0, 11.3, 1.2)
p2 = tf2.paragraphs[0]
p2.alignment = PP_ALIGN.CENTER
_set_run(p2.add_run(), 16, color=C_WHITE)
p2.runs[0].text = "组号：（待确认）   成员：A～F（姓名待确认）"
p3 = tf2.add_paragraph()
p3.alignment = PP_ALIGN.CENTER
_set_run(p3.add_run(), 14, color=C_WHITE)
p3.runs[0].text = "课程：智能交通专题 · 方案B（软件仿真/平台原型）"
_footer(s, 1, "全体")

# 2 项目总览
content_slide("项目总览：两轮迭代", "F", [
    "第一轮（v1 基线）：双校区路网 + 离散事件仿真 + 三配对策略 + 五页面可视化，120 组对照实验。",
    "第二轮（Campus Flow v2）：有限实体车队、多站路线、场景合并、全天预设、自动调度、热力图、车辆位置、三类事件。",
    "目标：贴近校园出行与运输条件，验证有限车队下多站派车的效果。",
    "数据：14 站（主11/东3）、全天 930 分钟（07:00–22:30）、合成需求。",
], 2)

# 3 分工总览
table_slide("六人分工总览", "F", ["成员", "职责", "v1 交付", "v2 交付"], [
    ["A", "后端与仿真", "引擎/运行管理/持久化/REST·WS", "有限车队/多站执行/事件/合并"],
    ["B", "预测与派车", "fluid-v2/三策略/批量统计", "多站派车/ALNS/生灭过程/30种子实验"],
    ["C", "前端", "五页面/地图交互/客户端", "地图修复/合并/热力图/车队/事件"],
    ["D", "地图与数据", "底图/路网/14站/八场景", "全天预设/活动·考试周·修路/封路"],
    ["E", "联调与验收", "契约/集成/120组实验", "全联调/功能审计/全天运行/验收"],
    ["F", "论文与PPT", "课程材料", "论文/PPT/运行说明/来源索引"],
], 3)

# 4 A
member_slide("成员 A", "后端与仿真", [
    "离散事件仿真引擎（借还/改道/等待/守恒）",
    "运行管理、单实验槽、持久化与历史快照",
    "REST/WebSocket 接口与统一错误体",
], [
    "有限实体车队（2 辆×20）与多站路线执行、重规划",
    "三类事件生效与可见性过滤、封路上下文",
    "自动调度时钟触发与实际执行",
    "场景合并预览/来源校验/独立副本",
], "67（v1）+ 76（v2）项模块测试", 4)

# 5 B
member_slide("成员 B", "预测与派车", [
    "库存约束流体预测 fluid-v2（需求水位曲线）",
    "供需估算与三种配对策略（无调度/贪心/最小费用流）",
    "批量组合与统计汇总",
], [
    "多站派车规划（单段配对/最近邻/ALNS）",
    "生灭过程最优库存（可选目标方法）",
    "统计推断（配对 t/Wilcoxon/Holm）",
    "30 种子 × 420 次对照实验",
], "561 项模块测试；ALNS 最优性 57/60", 5)

# 6 C
member_slide("成员 C", "前端", [
    "五页面（总览/站点/控制/调度/实验）",
    "地图交互、REST/WS 客户端、显式 Mock",
], [
    "地图四边拖动/缩放/选址修复",
    "场景合并预览与创建、全天入口",
    "库存热力图、调度车位置、事件界面、自动调度开关",
], "浏览器套件 10 项通过", 6)

# 7 D
member_slide("成员 D", "地图与数据", [
    "2.5D 底图与加权路网、14 站、八场景",
    "站点投影、路径计算、跨校区链",
], [
    "全天预设（930 分钟、57 OD、约 400 请求）",
    "大型活动/考试周/修路三类事件模板",
    "封路绕行（route_with_closures）与地名/署名",
], "21 项模块测试；封路绕行 266→350 米", 7)

# 8 E
member_slide("成员 E", "联调与验收", [
    "公共契约维护与串行集成",
    "120 组对照实验与五页面真实证据",
], [
    "v2 全联调与薄适配层（HTTP/WS 分流）",
    "全天 930 分钟真实运行与功能审计",
    "8 项业务验收、10 项浏览器、契约冻结",
], "763 passed；8 acceptance；10 browser", 8)

# 9 F
member_slide("成员 F", "文档与课程交付", [
    "论文、答辩 PPT、运行说明、来源索引",
], [
    "整理两轮方法/数据假设/验收/实验结果",
    "更新论文与 PPT、标注版本/参数/种子/来源",
], "论文（≥30 页）+ 答辩 PPT + 索引", 9)

# 10 需求
content_slide("需求分析", "A", [
    "功能需求 FR01～FR11：底图路网、站点、场景、运行控制、借还、监测、预测、三策略、调度、实验、持久化。",
    "v2 真实性需求：有限车队、多站派车、场景合并、全天预设、自动调度、热力图、车辆位置、三类事件。",
    "关键规则：守恒（含车载库存）、单槽、结构冻结、命令幂等、异常不写历史。",
    "非功能：固定种子可复现、每阶段守恒、本地可运行、可测试。",
], 10)

# 11 架构
content_slide("系统总体架构", "A", [
    "前后端分离：Vue3 ← REST/WS → FastAPI；单一推进者原则。",
    "纯计算模块：NetworkService（距离/路线/封路）、DispatchService（供需/派车计划）。",
    "v2 独立运行服务，与 v1 共用 Store 与 SQLite，同槽串行化。",
    "持久化：SQLite + SQLAlchemy，历史快照独立于当前站点表。",
], 11)
image_slide("双校区 2.5D 底图与路网", "D", MAP, "主校区 11 站 + 东校区 3 站，唯一跨校区链 469 米", 12, width_in=8.5)

# 12 关键设计
content_slide("关键设计：有限车队与多站派车", "B", [
    "有限车队：2 辆×20，多站路线，载量站间延续，空驶/装卸/运输耗时，FIFO 排队，满站留载。",
    "多站派车：K 车容量 Q 的取送货问题，目标=缺口100+满站20+晚到+行驶+末尾带载。",
    "四种方法：无调度 / 单段配对（基线）/ 最近邻 / ALNS。",
    "ALNS：自适应大邻域搜索，穷举交叉验证最优性，优势在满站时长。",
    "生灭过程最优库存：连续时间马尔可夫链 + 逆向价值迭代，作为可选对照。",
], 13)

# 13 结果 v1
image_slide("实验结果 v1 · 借车成功率", "E", FIG / "fig_borrow_success_rate.png",
            "8 场景 × 3 策略 × 5 种子 = 120 组，贪心/最小费用流将成功率提升至接近 100%", 14, width_in=9.5)

# 14 结果 v2
image_slide("实验结果 v2 · 多站派车", "E", FIG / "fig_v2_borrow_success_rate.png",
            "4 配置 × 4 方法 × 30 种子 = 420 次；调度 +11.8～+14.5 个百分点", 15, width_in=9.5)
table_slide("实验结果 v2 · 全天真实运行", "E", ["指标", "实际值"], [
    ["请求 / 成功 / 失败", "610 / 569 / 41"],
    ["调度取车 / 送达", "144 / 144（守恒）"],
    ["多站路线 / 最大停靠数", "27 / 6"],
    ["自动检查 / 产生路线", "62 / 25"],
    ["缺车站·分钟", "53.75"],
    ["封路", "16:00–16:30，E133–E138 封闭"],
], 16)

# 15 结果分析
content_slide("结果分析", "E", [
    "v1：无调度高峰场景成功率低至 40.7%～62.7%，调度显著提升；贪心/最小费用流高度重合。",
    "v2：调度比不调度 +11.8～+14.5 个百分点；最近邻/ALNS 显著优于单段配对。",
    "ALNS 优势在满站时长（约最近邻的 1/3～1/5），代价是行驶更多；成功率未胜过最近邻。",
    "生灭过程成功率未优于 fluid-v2，但配合 ALNS 满站时长下降 21%～52%。",
], 17)

# 16 局限
content_slide("局限与真实性说明", "F", [
    "需求率为课程合成参数；部分道路边长经比例估算。",
    "预测为流体期望近似；自动调度只给空闲车规划（全天队列为 0）。",
    "考试周为晚间窗口调整而非全天模板；真实样例均为预告事件、无突发封路。",
    "重规划/部分取送仅服务层证据；v2 历史不在实验分析页。",
    "Python 3.13/3.12 与基线 3.12 存在环境偏差。",
], 18)

# 17 贡献与评分
table_slide("成员贡献与评分（评分待确认）", "F", ["成员", "职责", "实际贡献", "评分/100"], [
    ["A", "后端与仿真", "引擎、车队、事件、合并、持久化、143 项测试", ""],
    ["B", "预测与派车", "fluid-v2、多站派车、ALNS、生灭过程、561 项测试", ""],
    ["C", "前端", "五页面、地图修复、合并、热力图、车队、浏览器套件", ""],
    ["D", "地图与数据", "底图、路网、全天预设、事件模板、封路、21 项测试", ""],
    ["E", "联调与验收", "契约、集成、全天运行、验收、审计", ""],
    ["F", "论文与PPT", "论文、答辩 PPT、运行说明、来源索引", ""],
], 19)

# 18 总结
content_slide("总结与展望", "F", [
    "两轮完成：v1 建立离散事件仿真与三策略基线；v2 引入有限车队、多站派车与事件。",
    "以最小费用流 + 穷举双重验证算法正确性；fluid-v2 改进潮汐站点供需估算。",
    "有限车队下 ALNS 显著抑制满站；生灭过程提供最优库存解析对照。",
    "展望：真实调查数据、忙碌车队排队、考试周全天模板、突发封路样例、消融实验。",
], 20)

# 19 致谢
s = prs.slides.add_slide(BLANK)
bg = s.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
bg.fill.solid()
bg.fill.fore_color.rgb = C_DARK
bg.line.fill.background()
tb, tf = add_textbox(s, 1.0, 3.0, 11.3, 1.5)
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
_set_run(p.add_run(), 40, bold=True, color=C_WHITE)
p.runs[0].text = "谢谢，请老师批评指正"
_footer(s, 21, "全体")

prs.save(OUT)
print("saved", OUT, "slides:", len(prs.slides._sldIdLst))
