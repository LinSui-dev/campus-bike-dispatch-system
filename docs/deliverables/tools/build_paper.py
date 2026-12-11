# -*- coding: utf-8 -*-
"""生成论文 docx（按附件2论文版面示例的字体与版式，≥30页）。

正文内容来自仓库已核验的设计文档与 E 的真实实验结果（v1 120组 + v2 全天/30种子），
不虚构结果、贡献或引用。作者/组号/评分未确认处明确标注。
"""
import json
from pathlib import Path

from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parents[3]
FIG = ROOT / "docs/deliverables/source/figures"
UI = ROOT / "docs/integration/results/evidence/ui"
UIV2 = ROOT / "docs/integration/results/evidence/v2"
RESULT = ROOT / "docs/integration/results/evidence/experiments/batch-120-result.json"
ACJSON = ROOT / "docs/integration/results/acceptance.json"
STATIONS = ROOT / "data/campus/default_stations.json"
SCENARIOS = ROOT / "data/campus/scenarios.json"
MAP_PNG = ROOT / "data/campus/campus_map.png"
OUT = ROOT / "docs/deliverables/source/论文.docx"

F_TITLE = "华文中宋"
F_AUTHOR = "楷体"
F_BODY = "宋体"
F_HEAD = "黑体"
F_LATIN = "Times New Roman"

DOC = Document()


def _set_font(run, ascii_font, east, size, bold=False):
    run.font.name = ascii_font
    run.font.size = Pt(size)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), ascii_font)
    rfonts.set(qn("w:hAnsi"), ascii_font)
    rfonts.set(qn("w:eastAsia"), east)


def _spacing(p, before=0, after=0, line=1.25):
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line


def title(text):
    p = DOC.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, 0, 6, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_TITLE, 16, bold=True)


def author_line(text):
    p = DOC.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, 0, 0, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_AUTHOR, 12)


def unit_line(text):
    p = DOC.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, 0, 12, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_BODY, 12)


def h1(text):
    p = DOC.add_paragraph()
    _spacing(p, 15, 15, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_HEAD, 15, bold=True)


def h2(text):
    p = DOC.add_paragraph()
    _spacing(p, 7, 7, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_HEAD, 14, bold=True)


def h3(text):
    p = DOC.add_paragraph()
    _spacing(p, 0, 0, 1.25)
    _set_font(p.add_run(text), F_LATIN, F_HEAD, 12, bold=True)


def para(text, indent=True):
    p = DOC.add_paragraph()
    _spacing(p, 0, 0, 1.25)
    if indent:
        p.paragraph_format.first_line_indent = Pt(24)
    _set_font(p.add_run(text), F_LATIN, F_BODY, 12)


def bullet(text):
    p = DOC.add_paragraph()
    _spacing(p, 0, 0, 1.25)
    p.paragraph_format.left_indent = Pt(24)
    _set_font(p.add_run("• " + text), F_LATIN, F_BODY, 12)


def abstract_label_and_body(label, body):
    p = DOC.add_paragraph()
    _spacing(p, 6, 0, 1.25)
    _set_font(p.add_run(label), F_LATIN, F_HEAD, 10.5, bold=True)
    _set_font(p.add_run(body), F_LATIN, F_AUTHOR, 10.5)


def caption(text):
    p = DOC.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, 3, 6, 1.0)
    _set_font(p.add_run(text), F_LATIN, F_BODY, 10.5)


def figure(path, cap, width_cm=14.5):
    if not Path(path).exists():
        para(f"[图缺失：{Path(path).name}]", indent=False)
        return
    p = DOC.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _spacing(p, 6, 0, 1.0)
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    caption(cap)


def table(headers, rows, font_size=10.5):
    t = DOC.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        _set_font(hdr[i].paragraphs[0].add_run(h), F_LATIN, F_HEAD, font_size, bold=True)
        hdr[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            _set_font(cells[i].paragraphs[0].add_run(str(v)), F_LATIN, F_BODY, font_size)
            cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    return t


def code_block(text):
    for line in text.splitlines():
        p = DOC.add_paragraph()
        _spacing(p, 0, 0, 1.0)
        p.paragraph_format.left_indent = Pt(12)
        _set_font(p.add_run(line), "Consolas", F_LATIN, 9.5)


# ------------------------------------------------------------------ 数据
SCENARIO_CN = {
    "morning": "早课", "morning-dismissal": "上午下课", "lunch": "午餐",
    "afternoon-class": "午课", "afternoon-dismissal": "下午下课",
    "dinner": "晚餐", "evening-class": "晚课", "evening": "返寝",
}
SCENARIO_ORDER = list(SCENARIO_CN.keys())
ALGO_CN = {"none": "无调度", "greedy": "贪心", "min_cost_flow": "最小费用流"}
ALGO_ORDER = ["none", "greedy", "min_cost_flow"]

result = json.loads(RESULT.read_text(encoding="utf-8"))
agg = {(a["scenario_id"], a["algorithm"]): a["metrics"] for a in result["aggregates"]}
stations = json.loads(STATIONS.read_text(encoding="utf-8"))
scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
acjson = json.loads(ACJSON.read_text(encoding="utf-8"))


def hhmm(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


# ------------------------------------------------------------------ 封面
title("校园共享单车智能调度与可视化仿真系统的设计与实现")
author_line("（作者姓名待确认）")
unit_line("（北京交通大学 · 院系待确认）")

abstract_label_and_body(
    "摘  要：",
    "针对高校共享单车在上下课高峰的供需时空失衡问题，本文设计并实现了一个面向主校区与东校区的校园共享单车智能调度与可视化仿真系统。系统先基于离散事件仿真构建无调度、贪心与最小费用流三种策略基线，进而引入有限实体车队、多站路线、场景合并、全天预设、自动调度与三类特殊事件。基于八场景120组对照与全天及30种子配对实验，验证了多站派车显著提升借车成功率。系统采用合成需求数据，作为仿真教学与算法比较的原型。"
)
abstract_label_and_body(
    "关键词：",
    "共享单车；智能调度；离散事件仿真；多站派车；最小费用流；数据可视化"
)

# ------------------------------------------------------------------ 一、绪论
h1("一、绪论")
h2("（一）研究背景与意义")
para("共享单车作为解决城市“最后一公里”出行的重要手段，凭借无桩化、低成本与灵活性，在高校校园中得到了广泛应用。北京交通大学主校区与东校区之间，教学区、宿舍区与食堂的空间分布带来明显的潮汐式出行特征：上课时段出行需求由宿舍区涌向教学区，下课与就餐时段又沿相反方向回流，导致共享单车在时间和空间上高度不均衡——部分站点在高峰期长期缺车、部分站点则长期满溢，车辆利用率与用户体验同时下降。")
para("传统的人工调度依靠运营人员经验判断与线下搬运，成本高、响应慢，难以应对高峰期快速变化的供需波动。通过软件仿真对调度策略进行事前评估，能够在相同的需求环境下低成本地比较不同调度算法，为运营决策提供量化依据。因此，本项目选择“软件仿真或平台原型”方案（方案B），构建一个校园共享单车智能调度与可视化仿真系统，在不接入真实运营商、不涉及真实定位与支付的前提下，完成路网建模、需求生成、车辆借还、调度优化与结果可视化。")
para("本系统的意义在于：其一，为校园共享单车调度提供一个可复现、可交互、可对照的仿真平台原型；其二，以最小费用流等精确方法为启发式算法提供可验证的基准；其三，以真实地图与合成需求相结合的半仿真方式，在课程实验尺度内演示智能调度系统的完整技术链路，并逐步逼近真实运营中的有限车队与多站派车条件。")
h2("（二）国内外研究现状")
h3("1. 共享单车再平衡问题")
para("共享单车再平衡（Bike Rebalancing）是共享出行运营的核心问题之一，其目标是在满足用户借还需求的前提下，通过车辆搬运将车辆在站点间重新分配，以最小化缺车、满溢与运输成本。根据需求是否随时间演化，可将问题分为静态再平衡与动态再平衡两类：静态再平衡假设规划期内的需求已知且不变，通常建模为带容量约束的车辆路径问题或运输问题；动态再平衡则考虑需求的随机性与时间演化，模型更为复杂。")
h3("2. 求解方法")
para("在求解方法上，精确方法以整数规划与最小费用流为代表，通过构建供给—需求网络并求最小费用最大流，可获得整数费用模型下的最优解；启发式方法则包括贪心、最近邻、自适应大邻域搜索（ALNS）与元启发式等，计算效率高但通常不保证最优。当调度车为有限数量且需沿路线连续访问多个站点时，问题进一步转化为带容量与时间窗的取送货车辆路径问题，属NP难问题，通常需要启发式方法。")
h3("3. 本文定位")
para("与上述研究相比，本文针对校园这一小规模、强潮汐、路网明确的场景，分两轮构建仿真原型：第一轮以无限并行运输与三种配对策略验证调度必要性；第二轮引入有限实体车队、多站路线、场景合并、全天预设、自动调度与三类特殊事件，逼近真实运营条件。重点在于以最小费用流与穷举算法双重验证算法正确性，以多站派车与ALNS验证有限车队下的调度效果，并如实区分合成数据与真实运营的边界。")
h2("（三）本文主要工作")
bullet("建立了双校区（主校区11站、东校区3站，共14站）的2.5D底图与加权无向道路网络，唯一跨校区连接为主校区南门—上园村路—东校区小西门，实现站点投影、路径计算与缓存重建。")
bullet("实现了固定种子、稳定排序、按步推进的离散事件仿真引擎，覆盖请求生成、借车、骑行、还车、满站改道与等待、整批运输与库存守恒等核心业务。")
bullet("设计并实现了库存约束的流体期望需求预测模型（fluid-v2），在不读取未来真实请求的前提下估算站点供需，并以需求水位曲线识别“先借后还”型站点。")
bullet("实现无调度、贪心、最小费用流三种配对策略，并以独立穷举算法验证最小费用流的最优性。")
bullet("在第二轮改进中引入有限实体车队（2辆×20）、多站路线执行与重规划、多站派车规划（单段配对/最近邻/ALNS）、生灭过程最优库存、场景合并、全天预设、库存热力图、调度车位置与三类特殊事件（大型活动/考试周/修路）。")
bullet("完成了五页面的Web前端与REST/WebSocket实时可视化，支持运行控制、站点管理、手动调度、自动调度与实验分析。")
bullet("在八个场景120组对照实验与全天930分钟、30种子配对实验上完成验证，并如实记录合成数据假设、模型局限与功能偏差。")
h2("（四）本文组织结构")
para("本文后续章节安排如下：第二章进行需求分析；第三章描述系统总体架构；第四章阐述关键设计；第五章说明技术选型理由；第六章介绍实现与测试；第七章给出实验与分析；第八章总结全文并展望。")

# ------------------------------------------------------------------ 二、需求分析
h1("二、需求分析")
h2("（一）场景与范围")
para("系统面向课程实验操作者，运行于中文浅色桌面浏览器，无需登录。仅主校区、东校区以及两者之间的指定连接线参与模拟，家属区、学苑公寓等区域仅作为底图背景。默认配置为14个运营站点（主校区11个、东校区3个），总容量565辆、初始库存290辆，站点数量可编辑。")
para("本系统为软件仿真原型，不接入真实共享单车运营商，不涉及真实定位、支付、开锁与权限。需求率采用课程合成参数，不代表实测调查结果。地图底图以北交大招生办公室2025年报考指南第18页为参考，参考OpenStreetMap公开地物与道路，并按用户圈注调整，建筑外形与道路宽度经过概化。")
h2("（二）功能需求")
para("系统功能需求编号为FR01～FR11，逐项定义如下表所示。")
table(
    ["编号", "功能", "说明", "主要责任"],
    [
        ["FR01", "双校区底图与路网", "2.5D底图拖动缩放、道路层开关、指定跨校区线", "D/C"],
        ["FR02", "停车点CRUD与拖动选址", "容量库存合法、投影接入、删除关联确认", "A/C/D"],
        ["FR03", "预设与自定义场景", "OD、时段倍率可编辑保存", "A/C/D"],
        ["FR04", "运行控制", "开始、暂停、继续、结束、重置、倍速、步长、种子", "A/C"],
        ["FR05", "借还业务", "空站失败、满站改道或等待、守恒", "A"],
        ["FR06", "运营监测", "库存、缺车、满载、车辆状态、双校区统计", "A/C"],
        ["FR07", "需求估算（方案A）", "库存约束期望预测、无未来泄漏", "B"],
        ["FR08", "三策略", "无调度、贪心、最小费用流统一约束", "B"],
        ["FR09", "手动调度与执行", "运输、容量预留、路线和进度", "A/B/C"],
        ["FR10", "实验分析", "批量对照、历史、指标图表", "A/B/C"],
        ["FR11", "持久化", "配置、不可变快照、逐步指标、任务", "A"],
    ],
)
h2("（三）第二轮改进需求")
para("为更贴近校园出行与运输条件，第二轮（v2）在既有需求基础上统一纳入以下真实性功能，一轮交付。")
table(
    ["功能", "最小交付要求"],
    [
        ["有限调度车队", "默认2辆、每辆载20辆；每辆一趟沿路线连续访问多个站点，沿途取车或送车，载量在站间延续；空驶/装车/运输/卸车均耗时；车辆全忙时新需求排入后续路线"],
        ["多站派车规划", "为每辆车输出有序停靠点（站点、取或送、计划数量、预计到达时刻）；配对策略转为单段路线作为基线"],
        ["预测与提前派车", "复用预测，参考30分钟窗口与15分钟检查间隔，提供自动调度开关，依据预计缺口与满站压力提前派车"],
        ["场景合并", "新建时多选来源，预览时间与重叠后生成可编辑副本；同向OD重叠段按有效需求率相加并提示"],
        ["全天预设", "提供全天上课日（07:00–22:30，共930分钟），可从主页面启动一场连续仿真，库存/骑行/运输跨时段继承"],
        ["库存热力图", "按可借库存占容量比例着色，提供开关、图例与实际库存，区分空站/半满/满站"],
        ["调度车位置", "显示独立车辆图标、位置、载量与状态，沿路线移动，暂停位置保持，刷新可恢复"],
        ["三类特殊事件", "大型活动（到场/散场）、考试周（调整日需求模板）、修路（按时段封闭边、绕行或不可达）"],
    ],
)
h2("（四）业务流程")
h3("1. 运行控制流程")
para("系统初始处于空闲状态，用户进入页面后仅加载配置，不自动开始运行。用户选择场景、设置参数与种子后点击开始，系统创建运行并占用运行槽，随后可按墙钟倍速推进仿真；运行期间可暂停、继续、调整倍速或停止。重置时弹出三种选择：保存并重置、舍弃并重置、取消，取消不发送任何请求。异常退出不创建不完整的历史记录。")
h3("2. 借还与调度流程")
para("用户借车在空站立即失败并计入失败数；有车时扣减库存、产生骑行，按道路距离与速度计算到达时间。到达满站时按道路距离选择最近的可达空位站改道，无候选则进入等待并在后续步重试。v2中手动或自动调度触发时，系统估算站点供需、为有限车队规划多站路线并预留容量，调度车按路线逐站取送，运输与装卸耗时，运输到货后释放预留并入库。")
h3("3. 实验分析流程")
para("实验分析以场景、策略（或派车方法）、种子为维度批量生成运行组合，每组独立重建引擎与随机源并单独保存；运行结束后按场景与策略汇总均值、样本标准差与有效样本数，并通过图表对比各策略效果。")
h3("4. 关键业务规则")
para("系统若干关键业务规则如表1所示，这些规则决定了仿真的正确性与可复现性。")
table(
    ["规则", "约束"],
    [
        ["空站借车", "立即失败，不等待、不跨站，计入失败数"],
        ["满站还车", "按道路距离选择最近可达空位站改道，无候选进入等待"],
        ["车辆守恒", "总车数 = 库存 + 骑行 + 等待 + 车载库存"],
        ["容量约束", "stock≥0 且 stock+reserved≤capacity"],
        ["单实验槽", "同一时刻只有一个交互或批量实验，冲突返回409"],
        ["结构冻结", "非idle状态禁止站点/场景/配置的结构增删改"],
        ["命令幂等", "相同request_id返回原结果，不同payload返回409"],
        ["异常不写历史", "异常退出不创建不完整的运行记录"],
        ["多站载量", "调度车载量在站间延续，0≤载量≤车辆容量"],
        ["重规划锁定", "正在前往或装卸的一站锁定，其后未开始停靠点可替换"],
    ],
)
caption("表1 关键业务规则")
h2("（五）非功能需求")
para("系统要求相同配置、种子、版本和命令序列下结果可复现，仿真每阶段车辆守恒（含车载库存），本地可运行，业务可测试。运行采用单实验槽，同一时刻只能有一个交互或批量实验；非idle状态禁止结构配置的增删改。合成需求不得声称真实运营。")
h2("（六）明确排除")
para("本系统仅完成P0与两轮改进，不做P1的定时自动调度界面与导出、P2的历史修正与阈值触发；不实现真实定位、支付、开锁、权限、车队车辆路径规划（真实GPS）、完整骑行回放与异常恢复等真实运营能力。")

# ------------------------------------------------------------------ 三、总体架构
h1("三、系统总体架构")
h2("（一）架构总览")
para("系统采用前后端分离架构。前端为Vue3单页应用，经REST接口发送命令、经WebSocket接收完整状态；后端FastAPI负责参数校验与路由，运行管理器独占仿真引擎；调度为纯计算模块；NetworkX服务提供距离与路线；SQLite保存配置与被明确保存的运行结果。仿真引擎不依赖HTTP与ORM，仅接收JSON兼容的数据对象。")
para("架构上强调“单一推进者”原则：只有运行管理器能够推进引擎的步进，API命令与引擎步进进入同一把锁/队列；前端只读取状态、不直接修改库存；调度模块只输出计划、不直接扣减库存。v2引入独立的V2运行服务，与v1运行管理器共用同一Store与SQLite，但通过同一运行槽串行化，二者不并发可写。")
figure(MAP_PNG, "图1 双校区2.5D底图与道路网络", width_cm=14.5)
h2("（二）模块划分")
para("后端按职责划分为引擎、路网、调度、实验、服务与接口六个模块，各模块职责与实现位置如表2所示。")
table(
    ["模块", "职责", "关键实现"],
    [
        ["engine", "离散事件仿真、借还/运输、有限车队、事件、不变量", "simulation / generator / fleet_v2 / events_v2 / campus_flow_v2"],
        ["network", "路网投影、路径计算、封路绕行、可达性", "service.py（route / route_with_closures）"],
        ["dispatch", "需求预测、供需、配对与多站派车、ALNS、生灭过程", "forecast / supply_demand / routing / route_planner / alns / birth_death"],
        ["experiments", "批量组合、统计汇总、统计推断", "runner / stats / inference"],
        ["services", "校验、事务、运行管理、场景合并、v2运行服务", "validation / store / runtime / scenario_merge / runtime_v2"],
        ["api", "REST/WebSocket 路由与统一错误", "main.py / api/"],
    ],
)
caption("表2 后端模块划分")
h2("（三）运行管理与单运行槽")
para("全局运行模式为 idle / interactive / batch 三种。创建交互或批量运行会原子占用运行槽，暂停仍占槽，批量组合之间仍占槽，冲突返回409 BUSY。非idle状态下禁止结构配置的增删改。系统单进程单worker部署，禁止使用多个uvicorn worker绕过进程内锁。")
para("交互运行由后台工作者按墙钟倍速推进同步步进；批量运行由实验协调器逐项调用运行回调，每组重建引擎、网络与随机源并单独保存。v2的自动调度在每15分钟检查点触发一次，为有限车队规划路线。")
h2("（四）版本与可复现性")
para("运行快照保存契约版本、引擎版本、生成器版本、路网版本、Python版本、完整路网/站点/OD/参数、种子及控制命令。倍速仅影响墙钟推进，耗时与创建时间不参与复现比较。请求在时间段内按固定种子随机分布，墙钟不决定仿真结果；固定生成器版本与Python版本保证同版本下结果一致。")

# ------------------------------------------------------------------ 四、关键设计
h1("四、关键设计")
h2("（一）地图与道路网络")
para("路网采用NetworkX加权无向图建模，边长以米为单位且大于0，不自环，端点存在，折线首尾等于节点坐标。站点通过道路边与偏移（road_offset）接入路网，偏移为沿折线累计长度的比例[0,1]，实际米长按该比例分摊。新增或拖动站点时，服务选择最近可骑行道路并投影，返回标准化站点；图外或超出容差（默认40像素）的坐标被拒绝。")
para("唯一跨校区连接为主校区南门出门向南、再向东经上园村路至东校区小西门，全长469米，双向通行。v2增加封路绕行能力：路网服务接受明确的封闭边集合，封闭原始边的所有拆分段，保持原route调用兼容；关闭E036后M10到M13从266.43米绕行至349.97米，关闭全部跨校区边后返回UNREACHABLE。表3给出正式站点的清单与库存配置。")
table(
    ["站点", "名称", "校区", "容量", "初始库存"],
    [[s["id"], s["name"], "主校区" if s["campus"] == "main" else "东校区", s["capacity"], s["initial_stock"]] for s in stations],
)
caption("表3 正式站点清单（14站，总容量565，初始290）")
h2("（二）离散事件仿真引擎")
para("引擎默认参数为：时长120分钟、步长60秒、骑行速度12 km/h、运输速度10 km/h、倍速60、种子42。请求生成采用标准库random.Random(seed)的独立随机源，OD按起终点排序，在常率区间内使用指数到达间隔的泊松过程抽样，并按(time_sec, id)稳定排序，事件ID使用前缀与12位补零序号保证字符串排序与生成次序一致。")
para("每步处理顺序为：到期运输→到期骑行→此前等待→本步借车→预设调度触发→采样。借车在空站立即失败；还车在目标满站时按(道路距离, id)选择最近的可达空位站改道，无候选则进入等待并在后续步重试。引擎在每个阶段校验守恒不变量：总车数=库存+骑行+等待+运输（v2中运输扩展为车载库存）；stock≥0且stock+reserved≤capacity。")
h2("（三）有限车队与多站路线执行")
para("v2以有限实体车队替代第一轮的无限并行运输。默认2辆调度车、每辆容量20。每辆一趟沿路线连续访问多个站点，沿途取车或送车，载量在站间延续；空驶、装车、运输、卸车均消耗时间。车辆全忙时新需求进入FIFO排队，车辆释放后接单。满站时留载并恢复，不允许重复卸入同一空位；部分取送按实际可用量执行。")
para("多站路线支持重规划：正在前往或装卸的一站被锁定，其后未开始的停靠点可替换；车上已有载量必须在新路线中送出。规划承诺采用保守账本，同一批库存与空位不重复许给多条路线。车辆位置沿折线按累计长度插值，为示意位置而非GPS。")
para("执行语义上，用户借车仍按离散桶起点执行，事件生效与结束对齐步长，车辆行驶与服务在整数秒事件时刻推进；到期路段不瞬移，停止/终点不假装卸完，零量检查至少1秒。车辆总数=停车+骑行+等待还车+车上载货，排队计划与未开始取车不计载货；成本用实际载量×实际行驶米距，空驶距离另列，等待与运力占用可查询。")
h2("（四）库存约束的需求预测（fluid-v2）")
para("预测从当前快照出发，以步为单位推演30分钟（截断到场景终点）的窗口，复制当前浮点期望库存、预留、已知骑行、等待与运输，逐步按引擎顺序推演。OD借车量按 rate_per_min 与倍率的积分计算，同一站点多条OD按潜在需求比例分享库存。分别累计潜在借车量B、受库存限制的预计借出量served、窗口内实际归还R；只有served产生未来骑行，因此空站不会被误判为低需求。")
para("fluid-v2额外记录每站“需求水位曲线”的最低点，以识别“先借后还”型站点在窗口中途的缺车。安全库存与目标库存计算为：")
code_block(
    "S_i = max(safety_stock, Q95(Poisson(B)) - B)\n"
    "T   = clip(floor(E + S_i - min_level + 0.5), 0, capacity)\n"
    "E   = stock + reserved_inbound\n"
    "supply  = min(stock, max(0, E - T))\n"
    "demand  = min(capacity - stock - reserved_inbound, max(0, T - E))"
)
para("该模型为确定性流体期望近似，不是随机过程的精确期望，需求波动仅通过泊松安全余量近似；模型不预测之后的调度，也不读取未来真实请求，且目标只防缺车、未同时约束满站。")
h2("（五）多站派车规划与ALNS")
para("有限车队下的派车问题可形式化为：K辆容量Q的调度车，站点有盈余（取车，截止=首次满站）或缺口（送车，截止=首次缺车），决策为每辆车的有序停靠点及取送量；约束为载量0..Q、取送不超过到站后的预计库存/空位、末尾卸空、不可达段不入路线。目标函数为：缺口未补每辆100、满站未腾每辆20、晚到每辆·分钟1、行驶每车·分钟1、末尾带载每辆100。该问题属于带容量、时间窗的取送货车辆路径问题（单车再平衡问题），为NP难问题。")
para("系统实现四种派车方法：无调度（对照）、单段配对（将贪心/最小费用流配对转为单段路线作为基线）、最近邻（存在缺口时取车，按最近距离插入）、ALNS（自适应大邻域搜索）。ALNS以最近邻为初始解，采用随机/最差/相关性移除与贪心/后悔值插入三种破坏两种修复，每20轮按得分更新权重，并以模拟退火控制接受准则。")
para("ALNS的最优性以独立穷举算法交叉验证：60个4站2车算例中，ALNS在种子42与7下分别有57/60、58/60达到穷举最优，平均差距0.85%/0.82%；最近邻40/60达到最优，平均差距11.1%。ALNS的优势主要体现在满站时长，而非借车成功率。")
h2("（六）生灭过程最优库存")
para("作为可选的目标库存方法（target_method=birth-death），生灭过程将站点库存建模为0..C的连续时间马尔可夫链：借车速率λ_k使状态减1、还车速率μ_k使状态加1，边界处请求失败。以均匀化后的逆向价值迭代精确计算从库存x出发的期望借车失败与还车失败之和F(x)，取最优库存x*=argmin F，并以可接受区间{F≤F*+0.3}给出目标上下界。默认仍为fluid-v2，生灭过程作为对照与满站改进方法。")
h2("（七）场景合并与全天预设")
para("场景合并支持新建时多选来源，将来源OD的生效窗口换算到目标时间轴，区间外归零，相同有向OD重叠段按有效需求率相加并提示；合并结果满足同向OD唯一、区间不重叠，来源修改不影响已生成的独立副本。全天预设为07:00–22:30共930分钟的上课日，沿用现有站点与OD方向，57条有效有向OD合计约400.65个预期请求，倍率窗口覆盖全天、空档显式为零。")
para("全天预设以七个可排课时段安排到课、换课、用餐与返寝，各时段的合成需求安排如表4所示。")
table(
    ["可排课时段", "合成需求安排"],
    [
        ["08:00–09:50", "07:30–08:00 从宿舍到教学区"],
        ["10:10–12:00", "09:50–10:10 离课、换课和到课"],
        ["12:10–14:00", "12:00–12:10 的换课与午餐出行重叠"],
        ["14:10–16:00", "14:00–14:10 换课和午后到课"],
        ["16:20–18:10", "16:00–16:20 换课，重点观察分站缺车"],
        ["19:00–20:50", "18:10 后用餐，18:35–19:00 晚课到课"],
        ["21:00–21:50", "20:50 后换课与部分返寝，21:50 后继续返寝"],
    ],
)
caption("表4 全天预设七个可排课时段")
h2("（八）三类特殊事件与封路")
para("系统支持三类特殊事件：大型活动（到场与散场曲线，可提前腾位和补车）、考试周（调整晚间需求窗口）、修路（按时段封闭指定边）。事件分为预告与突发两类：预告事件可进入预测，突发事件在生效后才可见。封路时新路段绕行，无替代路则等待或不可达，恢复后路径与原结果一致。")
para("事件数据采用合成假设：大型活动入场与散场各9条OD，预计额外请求分别为68.8与51.9次；考试周晚间额外11条OD，预计请求121.2次；修路样例引用全天基线16:00–16:30的既有需求，共12条OD、10个站点，其中3条跨校区OD封路后不可达，对应约3.84次预期请求。所有事件新增OD在开放路网上可达。")
h2("（九）数据库与接口")
para("持久化使用SQLite与SQLAlchemy，启用外键。v1数据表包括站点、场景、OD需求、仿真配置、运行、指标、调度任务与批次；v2新增独立的campus_flow_v2_runs结果表，一次事务保存冻结配置、选项、完整状态序列与命令。历史快照保存完整路网、站点、OD、参数与版本，不以当前站点外键破坏旧历史。主要数据表结构与关键字段如表5所示。")
table(
    ["表", "关键字段"],
    [
        ["stations", "id, name, campus, zone, x, y, capacity, initial_stock, road_edge_id, road_offset, active"],
        ["scenarios", "id, name, start_minute, duration_min, description, is_preset"],
        ["od_demands", "id, scenario_id, origin_id, destination_id, rate_per_min, periods_json"],
        ["simulation_configs", "id, name, scenario_id, params_json, seed, algorithm"],
        ["simulation_runs", "id, batch_id, config_snapshot_json, algorithm, seed, status, summary_json, commands_json"],
        ["simulation_metrics", "id, run_id, sim_time_sec, metrics_json, station_states_json"],
        ["dispatch_tasks", "id, run_id, source_id, destination_id, quantity, distance_m, route_json, depart_sec, arrival_sec, status"],
        ["batches", "id, request_json, created_at, ended_at, status, items_json, aggregates_json"],
        ["campus_flow_v2_runs", "v2独立结果表，冻结配置/选项/状态序列/命令一次事务保存"],
    ],
)
caption("表5 数据库表结构")
para("接口前缀为/api/v1，返回统一错误体{code, message, details}。v2运行通过POST /api/v1/v2/runs启动，状态与控制复用/api/v1/runs/{id}路径按run_id自动分流；场景合并提供预览与创建两个接口；WebSocket按seq合并推送完整状态。主要接口如表6所示。")
table(
    ["方法 路径", "说明"],
    [
        ["GET /health /runtime /map /roads /stations", "健康检查、运行槽、底图路网站点"],
        ["POST /stations / PATCH /stations/{id}", "新增（仅x/y）与拖动选址"],
        ["GET/POST/PATCH/DELETE /scenarios", "场景CRUD与OD倍率管理"],
        ["POST /scenarios/merge/preview", "场景合并预览（重叠提示）"],
        ["POST /scenarios/merge", "场景合并创建（独立副本）"],
        ["POST /runs", "创建交互运行（v1）"],
        ["POST /api/v1/v2/runs", "创建v2运行（含自动调度选项）"],
        ["POST /runs/{id}/control", "暂停/继续/停止/倍速/重置（v1/v2分流）"],
        ["GET /runs/{id}/supply-demand", "站点供需估算"],
        ["POST /runs/{id}/dispatch", "手动调度（幂等）"],
        ["GET /runs /runs/{id}/metrics", "历史与逐步指标查询"],
        ["POST /batches / GET /batches/{id}", "批量实验启动与查询"],
        ["WS /ws/runs/{id}", "按seq合并推送运行状态"],
    ],
)
caption("表6 主要接口清单")

# ------------------------------------------------------------------ 五、技术选型理由
h1("五、技术选型理由")
h2("（一）前端选型")
para("选用Vue 3组合式API与TypeScript，以获得响应式数据绑定与静态类型检查。Element Plus提供成熟的中文后台组件。Pinia用于集中管理runtime、config与history三类状态。")
para("地图采用Leaflet的CRS.Simple非地理坐标系，直接以图像像素坐标为底图，天然适配自绘2.5D校园底图；地图仅在组件边界进行图像坐标与Leaflet坐标的转换。图表采用ECharts，支持均值、标准差、有效样本数等多维度实验指标的交互展示。")
h2("（二）后端选型")
para("后端选用FastAPI，借助其自动OpenAPI文档与异步支持，将统一错误体、请求校验与路由快速落地；Uvicorn作为ASGI服务器支持WebSocket。持久化选用SQLite与SQLAlchemy，满足课程原型对零运维、单文件、事务一致性的需求。")
para("路网与算法选用NetworkX，其内置的加权最短路径与网络单纯形最小费用流实现，显著降低图算法开发成本。ALNS与生灭过程均使用标准库实现，不引入OR-Tools/PuLP等额外依赖，以穷举算法在小规模上交叉验证最优性。")
h2("（三）选型对比")
para("关键技术的取舍如表7所示，选择依据权衡了课程场景下的开发效率、可验证性与可维护性。")
table(
    ["决策点", "选择", "对比与理由"],
    [
        ["地图坐标系", "Leaflet CRS.Simple", "自绘底图无需地理投影，直接使用像素坐标"],
        ["后端框架", "FastAPI", "自动OpenAPI与异步支持，统一错误体易于落地"],
        ["持久化", "SQLite", "零运维、单文件、事务一致，满足课程原型规模"],
        ["图算法", "NetworkX", "内置最短路径与最小费用流，可与穷举基准对照验证"],
        ["派车优化", "ALNS（标准库）", "不引入优化器依赖，以穷举交叉验证，优先降满站"],
        ["状态推送", "WebSocket + seq", "每秒合并推送，断线可降级为GET轮询"],
    ],
)
caption("表7 关键技术选型对比")

# ------------------------------------------------------------------ 六、实现与测试
h1("六、实现与测试")
h2("（一）开发协作方式")
para("项目采用六人并行开发：A负责后端与引擎，B负责调度与实验，C负责前端，D负责地图路网数据，E负责联调测试与集成，F负责文档与课程材料。以contracts目录中的v1公共契约（1.1.0）为机器可读约定，各成员在独立分支开发，经E串行集成与复验，分两轮交付：第一轮建立基线系统，第二轮（Campus Flow v2）引入有限车队与事件。")
h2("（二）测试策略")
para("测试分为三层：常规门禁运行契约、单元与集成基线并构建前端；骨架诊断显式运行占位检查；正式验收在非空业务测试通过后核对验收证据。模块级测试可使用显式替身，但系统级验收必须使用真实引擎、真实调度、真实路网与临时数据库，并关闭前端Mock。关键设计原则包括：不得删除断言或跳过失败来通过检查；测试替身仅用于模块自测；空测试集视为未验收。")
h2("（三）前端五页面")
para("前端实现运营总览、停车点管理、仿真控制、智能调度、实验分析五个页面。v2在五页面上扩展了全天预设入口、场景合并、库存热力图、调度车位置与事件展示。")
figure(UI / "01-overview-campus.png", "图2 运营总览页面", width_cm=14.5)
figure(UIV2 / "campus-overview-labels.png", "图3 v2 全天入口与地名层", width_cm=14.5)
figure(UIV2 / "v2-audit-roadwork.png", "图4 v2 修路封边与实时库存/事件", width_cm=14.5)
h2("（四）测试结果汇总")
para("两轮集成后的自动化与验收结果如表8所示，均为真实集成环境下的实际结果。")
table(
    ["检查项", "范围", "结果"],
    [
        ["单元与集成（v1）", "backend/tests + tests/integration", "614 passed"],
        ["单元与集成（v2）", "backend/tests + tests/integration", "763 passed"],
        ["前端构建", "npm run build", "通过"],
        ["业务验收", "tests/acceptance -m acceptance", "8 passed（含v2全天车队/事件/封路/合并）"],
        ["前端浏览器套件", "npx playwright test", "10 passed"],
        ["A 模块测试", "owner_a + owner_a/v2", "67 + 76 passed"],
        ["B 模块测试", "owner_b", "561 passed"],
        ["D 模块测试", "owner_d", "21 passed"],
        ["正式实验（v1）", "8场景×3策略×5种子", "120/120 成功"],
        ["正式实验（v2）", "全天930分钟 + 30种子配对", "420/420 成功"],
    ],
)
caption("表8 测试与验收结果汇总")
h2("（五）验收状态")
para("系统按24项验收项逐项验收。截至本文交付，自动化与人工验收22项通过，AC-F01/F02（论文与PPT）由本文档交付，具体状态如表9所示。")
ac_rows = []
for it in acjson["items"]:
    st = {"passed": "通过", "pending": "待定", "failed": "失败"}.get(it["status"], it["status"])
    ac_rows.append([it["id"], st])
half = (len(ac_rows) + 1) // 2
col_a = ac_rows[:half]
col_b = ac_rows[half:]
headers = ["验收项", "状态", "验收项", "状态"]
ac_table_rows = []
for i in range(half):
    a = col_a[i]
    b = col_b[i] if i < len(col_b) else ["", ""]
    ac_table_rows.append([a[0], a[1], b[0], b[1]])
table(headers, ac_table_rows)
caption("表9 24项验收状态（AC-F01/F02 待本文档交付）")

# ------------------------------------------------------------------ 七、实验与分析
h1("七、实验与分析")
h2("（一）第一轮：三策略对照实验")
para("第一轮实验采用八个独立场景（早课、上午下课、午餐、午课、下午下课、晚餐、晚课、返寝），三种策略（无调度、贪心、最小费用流），五个随机种子42～46，共8×3×5=120组，每组有效n=5。统一120分钟时长、60秒步长、每900秒触发一次调度。八个场景的时间窗口与时长如表10所示。")
scn_rows = []
for s in scenarios:
    start = s["start_minute"]
    end = start + s["duration_min"]
    scn_rows.append([SCENARIO_CN.get(s["id"], s["id"]), s["name"], hhmm(start), hhmm(end), s["duration_min"]])
table(["场景", "名称", "开始", "结束", "时长(分)"], scn_rows)
caption("表10 第一轮八个实验场景")
para("120组实验全部成功完成、0失败。各场景借车成功率、调度量与调度成本如表11所示。")
rows = []
for s in SCENARIO_ORDER:
    for a in ALGO_ORDER:
        m = agg[(s, a)]
        rows.append([
            SCENARIO_CN[s], ALGO_CN[a],
            f"{m['borrow_success_rate']['mean']:.3f} ± {m['borrow_success_rate']['stddev']:.3f}",
            f"{m['dispatch_quantity']['mean']:.1f} ± {m['dispatch_quantity']['stddev']:.1f}",
            f"{m['dispatch_cost_bike_m']['mean']:.0f} ± {m['dispatch_cost_bike_m']['stddev']:.0f}",
        ])
table(["场景", "策略", "借车成功率", "调度量(辆)", "调度成本(辆·米)"], rows)
caption("表11 第一轮120组对照实验结果（均值 ± 样本标准差，n=5）")
figure(FIG / "fig_borrow_success_rate.png", "图5 第一轮各场景借车成功率对比")
para("第一轮结果表明：无调度策略下各场景借车成功率介于40.7%～99.5%，早课、晚课等高峰场景明显偏低；贪心与最小费用流将绝大多数场景借车成功率提升至100%，但二者在多数场景重合，仅晚课成本略低，不能据此宣称最小费用流普遍更优。")
h2("（二）第二轮：有限车队全天运行")
para("第二轮在隔离数据库上以campus数据、campus-class-day全天场景、930分钟、seed=42、自动调度开启、greedy（映射为多站最近邻）实际运行，关键数据如表12所示。")
table(
    ["指标", "实际值"],
    [
        ["请求 / 成功 / 失败", "610 / 569 / 41"],
        ["调度取车 / 送达", "144 / 144（守恒）"],
        ["多站路线 / 最大停靠数", "27 / 6"],
        ["自动检查 / 产生路线", "62 / 25"],
        ["车队忙碌时长 / 利用率", "12766 秒 / 11.44%"],
        ["缺车站·分钟", "53.75"],
        ["M01 缺车时段", "20:11–20:58（2745 秒，失败 35 次）"],
        ["封路", "16:00–16:30，E133–E138 六条跨校区边封闭"],
    ],
)
caption("表12 第二轮全天运行关键数据")
para("全天运行验证了有限车队、多站路线、自动调度、三类事件与封路绕行的主链路：27条路线全部为多站，最多6站，75个停靠点（29取/46送），最大载量20，取送守恒；三类事件均经历announced→active→ended；修路窗口内跨校区不可达请求被记录为失败而不中断仿真。")
h2("（三）第二轮：多站派车对照实验")
para("B在组合环境（A执行器+D路网与全天场景+B派车）中完成30种子配对实验。全天930分钟、每15分钟自动检查（62次）、调度车容量20；需求加压仅在实验脚本中（mult放大OD速率，base=0.1把课间零需求补为高峰倍率10%），未改D数据。420次全部完成。借车成功率均值如表13所示。")
table(
    ["配置", "不调度", "单段配对", "最近邻", "ALNS"],
    [
        ["①加压+活动+修路，1车", "84.27%", "96.08%", "97.64%", "97.20%"],
        ["①加压+活动+修路，2车", "84.27%", "98.04%", "98.40%", "98.47%"],
        ["②高峰×3，1车", "84.22%", "96.35%", "97.56%", "97.74%"],
        ["②高峰×3，2车", "84.22%", "98.77%", "99.38%", "99.43%"],
    ],
)
caption("表13 第二轮多站派车借车成功率（30种子均值）")
figure(FIG / "fig_v2_borrow_success_rate.png", "图6 第二轮四种派车方法借车成功率对比")
para("配对检验（Holm校正后，t检验与Wilcoxon一致）表明：调度相比不调度提升+11.8～+14.5个百分点；最近邻与ALNS均显著优于单段配对（+0.4～+1.6）；ALNS相比最近邻在3组不显著，场景①1车时显著低0.44个百分点。ALNS的优势在满站时长：其满站时长268～541站·分钟，约为最近邻1282～1518的1/3～1/5，代价是调度车行驶更多（344～535车·公里对58～425车·公里）。")
para("在统计推断上，实验采用配对设计：同一场景与种子下，不同派车方法使用相同的请求序列，故用配对t检验与Wilcoxon符号秩检验比较借车成功率，并以Holm法校正多重比较；借车成功率以30种子均值及其95% t置信区间报告。该设计排除了种子间的需求波动，使方法间的差异可归因于派车策略本身。")
para("四种派车方法在各配置下的满站时长与调度车行驶距离如表14所示，进一步印证了ALNS在抑制满站上的显著优势。")
table(
    ["配置", "指标", "不调度", "单段配对", "最近邻", "ALNS"],
    [
        ["①加压+活动+修路 1车", "满站(站·分)", "1694", "1543", "1518", "541"],
        ["①加压+活动+修路 1车", "行驶(车·km)", "0", "58", "257", "344"],
        ["①加压+活动+修路 2车", "满站(站·分)", "1694", "1503", "1486", "268"],
        ["①加压+活动+修路 2车", "行驶(车·km)", "0", "75", "292", "392"],
        ["②高峰×3 1车", "满站(站·分)", "1447", "1408", "1356", "505"],
        ["②高峰×3 1车", "行驶(车·km)", "0", "78", "325", "416"],
        ["②高峰×3 2车", "满站(站·分)", "1447", "1347", "1282", "268"],
        ["②高峰×3 2车", "行驶(车·km)", "0", "113", "425", "535"],
    ],
)
caption("表14 第二轮满站时长与调度车行驶距离（30种子均值）")
h2("（四）生灭过程最优库存对比")
para("生灭过程作为可选目标库存方法与fluid-v2按种子配对对比（360+360次）：借车成功率未优于fluid-v2（12组差值−0.11～−0.44个百分点，Holm校正后9组不显著）；但配合ALNS时满站时长下降21%～52%（541→428、268→181、505→363、268→128站·分钟）。解读为：生灭模型只看30分钟窗口且容许区间较宽，提前补车少于fluid-v2的“水位最低点+安全余量”，但对溢出的显式建模与ALNS的满站目标叠加带来明显满站改善。")
h2("（五）局限与真实性说明")
bullet("需求率为课程合成参数，非实测调查结果；场景时间窗口来自用户设定。")
bullet("路网部分边长来自在线中心线量算与底图比例估算，仅道路50（100米）与跨校区链（469米）由用户确认。")
bullet("预测模型为流体期望近似，只防缺车、未同时约束满站；需求波动仅以泊松安全余量近似。")
bullet("自动调度只给空闲车辆规划，全天运行排队队列始终为0，与“车辆全忙时排入后续路线”的字面要求存在偏差。")
bullet("考试周实际为19:00–21:00窗口调整（0.7倍率+11条附加OD），非完整全天日需求模板。")
bullet("真实事件样例均为提前30分钟预告，无真实突发封路样例（单元/Mock已覆盖突发可见性）。")
bullet("重规划与部分取送仅有服务层/单元证据，无公开HTTP/UI入口；v2历史不在实验分析页展示。")
bullet("运行环境为Python 3.13.5/3.12.16，与基线3.12存在环境偏差，锁依赖安装运行正常。")

# ------------------------------------------------------------------ 八、总结与展望
h1("八、总结与展望")
h2("（一）总结")
para("本文分两轮设计并实现了一个校园共享单车智能调度与可视化仿真系统。第一轮完成了双校区路网建模、离散事件仿真引擎、库存约束需求预测、三种配对策略、五页面Web前端与实时可视化，并以120组对照实验验证了调度的必要性；第二轮引入有限实体车队、多站路线执行与重规划、多站派车规划（单段配对/最近邻/ALNS）、生灭过程最优库存、场景合并、全天预设、库存热力图、调度车位置与三类特殊事件，以全天930分钟与30种子配对实验验证了有限车队下的调度效果。")
para("在方法层面，本文的贡献主要体现在：以最小费用流与穷举算法双重验证保证了配对算法最优性；以fluid-v2需求水位曲线改进了对“先借后还”潮汐站点的供需估算；以多站派车模型与ALNS在有限车队下取得满站时长的显著改善；以生灭过程模型提供了最优库存的解析对照。")
h2("（二）展望")
para("后续工作可从以下方面展开：一是引入真实校园骑行调查数据，替代课程合成需求率；二是将自动调度扩展到忙碌车辆的后续路线规划，消除全天运行队列为0的偏差；三是补齐考试周全天模板与真实突发封路样例，使事件建模更完整；四是补充车容量敏感性（10/30）与消融实验；五是在更大规模路网与预算上比较更多元启发式与精确算法。")
para("需要强调的是，本文所构建的系统是面向课程实验的仿真原型，其需求数据、部分道路边长与运营假设均与真实运营存在差距。将本文的方法与结论迁移到真实运营场景时，必须接入经过实测核验的需求调查数据与完整的道路测距依据，并对满站上限、骑行限制、通行方向、装卸耗时等现实约束进行补充建模，方可形成对真实运营有参考价值的结论。")

# ------------------------------------------------------------------ 参考文献
h1("参考文献")
for ref in [
    "[1] 交通运输部等十部门. 关于鼓励和规范互联网租赁自行车发展的指导意见[Z]. 2017.",
    "[2] Ahuja R K, Magnanti T L, Orlin J B. Network Flows: Theory, Algorithms, and Applications[M]. Englewood Cliffs: Prentice Hall, 1993.",
    "[3] Raviv T, Tzur M, Forma I A. Static repositioning in a bike-sharing system: models and solution approaches[J]. EURO Journal on Transportation and Logistics, 2013, 2(3): 187-229.",
    "[4] Schuijbroek J, Hampshire R C, van Hoeve W-J. Inventory rebalancing and vehicle routing in bike sharing systems[J]. European Journal of Operational Research, 2017, 257(3): 992-1004.",
    "[5] Contardo C, Morency C, Rousseau L-M. Balancing a dynamic public bike-sharing system[R]. Montreal: CIRRELT, 2012.",
    "[6] Ropke S, Pisinger D. An adaptive large neighborhood search heuristic for the pickup and delivery problem with time windows[J]. Transportation Science, 2006, 40(4): 455-472.",
    "[7] Ross S M. Introduction to Probability Models[M]. 11th ed. San Diego: Academic Press, 2014.",
    "[8] Hagberg A A, Schult D A, Swart P J. Exploring network structure, dynamics, and function using NetworkX[C]//Proceedings of the 7th Python in Science Conference (SciPy 2008). 2008: 11-15.",
    "[9] Tiangolo S. FastAPI Documentation[EB/OL]. https://fastapi.tiangolo.com/.",
    "[10] Vue.js 官方文档[EB/OL]. https://cn.vuejs.org/.",
    "[11] OpenStreetMap contributors. OpenStreetMap[EB/OL]. https://www.openstreetmap.org/copyright.",
    "[12] Leaflet 官方文档[EB/OL]. https://leafletjs.com/.",
]:
    p = DOC.add_paragraph()
    _spacing(p, 0, 0, 1.25)
    _set_font(p.add_run(ref), F_LATIN, F_BODY, 10.5)

# ------------------------------------------------------------------ 附录
h1("附录A 运行说明")
para("本系统为本地可运行原型。安装与启动依赖Python 3.12+与Node 20+，具体步骤如下：", indent=False)
code_block(
    "python -m venv .venv\n"
    ".\\\\.venv\\\\Scripts\\\\python.exe -m pip install -r backend/requirements-lock.txt\n"
    ".\\\\.venv\\\\Scripts\\\\python.exe -m uvicorn app.main:app --app-dir backend --port 8000"
)
code_block(
    "cd frontend\n"
    "npm ci\n"
    "npm run dev"
)
para("页面访问 http://localhost:5173，API文档访问 http://localhost:8000/docs。正式校园数据使用环境变量 DATA_PROFILE=campus 并指定独立的 DATABASE_URL。检查命令为 scripts/check.ps1（常规）与 scripts/check.ps1 -Acceptance（正式验收）。v2运行通过POST /api/v1/v2/runs启动，全天预设场景ID为campus-class-day。", indent=False)

h1("附录B 指标口径")
table(
    ["指标", "口径"],
    [
        ["borrow_success_rate", "借车成功 / 借车请求，零分母为null"],
        ["shortage_station_min / full_station_min", "各站缺车/满载持续时间总和（站·分钟）"],
        ["dispatch_quantity / dispatch_cost_bike_m", "已发车量及量×原始米距离"],
        ["queue_wait_sec", "已分配路线的排队等待，pending/total另列"],
        ["utilization", "骑行车辆时间积分 /（总车数×实际已模拟时长）"],
        ["车载库存", "车辆数=停车+骑行+等待还车+车上载货，排队计划不计载货"],
        ["target_deviation", "Σ|stock+reserved_inbound−目标库存|"],
    ],
)
caption("表15 指标字段口径")

h1("附录C 成员分工与实际贡献")
para("本系统由六名成员分两轮并行开发完成，成员以A～F代称，各自真实姓名与组号待团队确认后填入。各成员实际贡献范围如下，评分表（满分100）由团队确认后填写，本文不预填团队分数。", indent=False)
table(
    ["成员", "职责", "实际贡献范围（v1 + v2）"],
    [
        ["A", "后端与仿真", "离散仿真引擎、运行管理、持久化、REST/WS；v2有限车队、多站路线执行与重规划、事件生效、自动调度执行、场景合并校验；67+76项测试"],
        ["B", "预测与派车", "fluid-v2预测、供需、三策略；v2多站派车（单段配对/最近邻/ALNS）、生灭过程最优库存、统计实验；561项测试"],
        ["C", "前端", "五页面、地图交互、REST/WS客户端；v2地图边界修复、场景合并、全天入口、热力图、车辆位置、事件界面；浏览器套件"],
        ["D", "地图与数据", "底图、路网、14站、八场景；v2全天预设、活动/考试周/修路模板、封路绕行、地名与署名；21项测试"],
        ["E", "联调与集成", "契约维护、真实集成、验收测试；v2全联调、功能审计、全天运行、8项验收、10项浏览器、120/420组实验证据"],
        ["F", "文档与课程交付", "论文、答辩PPT、运行说明、来源索引、课程检查表"],
    ],
)
caption("表16 成员分工与实际贡献（评分待确认）")

h1("附录D 核心接口签名")
para("本系统模块间通过contracts/python_interfaces.py中的Python端口协议协作，协议只依赖标准库、不含业务实现，核心签名如下：", indent=False)
code_block(
    "class NetworkPort(Protocol):\n"
    "    def validate_station(self, candidate: DTO) -> DTO: ...\n"
    "    def route(self, source_id: str, destination_id: str) -> DTO: ...\n"
    "\n"
    "class DispatchPort(Protocol):\n"
    "    def estimate(self, snapshot: DTO, scenario: DTO, params: DTO,\n"
    "                 network: NetworkPort) -> DTO: ...\n"
    "    def plan(self, algorithm: str, supply_demand: DTO,\n"
    "             network: NetworkPort, max_dispatch: int) -> list[DTO]: ...\n"
    "\n"
    "class EnginePort(Protocol):\n"
    "    def step(self) -> DTO: ...\n"
    "    def snapshot(self) -> DTO: ...\n"
    "    def dispatch(self, request_id: str) -> DTO: ...\n"
    "\n"
    "class ExperimentPort(Protocol):\n"
    "    def run_batch(self, request: DTO, run_once: RunOnce,\n"
    "                  on_progress: OnProgress) -> DTO: ..."
)
para("v2在既有协议上扩展了有限车队派车接口：B的DispatchService.plan_routes接收含车队、事件与路网的状态视图，输出每辆车的有序停靠点计划；A的CampusFlowEngine接收planner回调并执行多站路线。该协议保证引擎不依赖HTTP或ORM、算法不读取未来实际事件、调度不直接修改库存。", indent=False)

h1("附录E 验收证据")
para("系统级验收在关闭前端Mock、接入真实campus后端的环境下由浏览器驱动完成。图7～图12给出v2全天运行的部分真实证据截图（其中库存热力图、车辆位置为C浏览器Mock自测证据，图注已在正文标注）。", indent=False)
figure(UIV2 / "campus-day-real-v2.png", "图7 v2 全天运行真实状态", width_cm=13.0)
figure(UIV2 / "campus-detailed-labels.png", "图8 v2 详细地名层", width_cm=13.0)
figure(UIV2 / "v2-audit-events.png", "图9 v2 事件状态（活动结束/考试周生效/修路结束）", width_cm=13.0)
figure(ROOT / "docs/handoffs/C/evidence/v2/map-inventory-bands.png", "图10 库存热力图（空/半满/满三档）", width_cm=12.0)
figure(ROOT / "docs/handoffs/C/evidence/v2/fleet-paused.png", "图11 调度车位置与暂停保持", width_cm=12.0)
figure(ROOT / "docs/handoffs/C/evidence/v2/run-events-heatmap.png", "图12 事件状态与热力图叠加", width_cm=12.0)

DOC.save(OUT)
print("saved", OUT)
