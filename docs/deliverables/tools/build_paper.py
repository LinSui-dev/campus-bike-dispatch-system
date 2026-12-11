# -*- coding: utf-8 -*-
"""生成论文 docx（按附件2论文版面示例的字体与版式，≥30页）。

正文内容来自仓库已核验的设计文档、redesign 分支真实代码与 E/B 的真实实验结果
（v1 120组 + v2 全天/30种子/生灭对照），不虚构结果、贡献或引用。
作者/组号/评分未确认处明确标注。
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
stations_all = json.loads(STATIONS.read_text(encoding="utf-8"))
active_stations = [s for s in stations_all if s.get("active", True)]
scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
acjson = json.loads(ACJSON.read_text(encoding="utf-8"))

_n_active = len(active_stations)
_n_main = sum(1 for s in active_stations if s["campus"] == "main")
_n_east = sum(1 for s in active_stations if s["campus"] == "east")
_slots_active = sum(s["capacity"] for s in active_stations)
_init_active = sum(s["initial_stock"] for s in active_stations)
_slots_all = sum(s["capacity"] for s in stations_all)


def hhmm(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


# ------------------------------------------------------------------ 封面
title("校园共享单车智能调度与可视化仿真系统的设计与实现")
author_line("（作者姓名待确认）")
unit_line("（北京交通大学 · 院系待确认）")

ABSTRACT = (
    "针对高校共享单车在上下课与三餐高峰的潮汐式供需失衡，本文实现校园共享单车智能调度与可视化仿真系统。"
    "系统按课表与站点属性合成工作日需求，构建离散事件仿真引擎，比较不调度、单段配对、最近邻与ALNS等派车方法，"
    "引入生灭过程最优库存、有限车队与三类突发事件。前端提供实时地图、三种热力图回放与算法对比，并扩展iOS端。"
    "多种子实验表明多站派车显著提升借车成功率、ALNS有效抑制满站。系统为合成数据原型。"
)
abstract_label_and_body("摘  要：", ABSTRACT)
abstract_label_and_body(
    "关键词：",
    "共享单车；智能调度；自适应大邻域搜索；生灭过程；离散事件仿真；数据可视化"
)

# ------------------------------------------------------------------ 一、绪论
h1("一、绪论")
h2("（一）研究背景与意义")
para("共享单车作为解决城市“最后一公里”出行的重要手段，凭借无桩化、低成本与灵活性，在高校校园中得到了广泛应用。北京交通大学主校区与东校区之间，教学区、宿舍区、食堂与图书馆的空间分布带来明显的潮汐式出行特征：上课时段需求由宿舍区涌向教学区，下课与三餐时段又沿相反方向回流，导致共享单车在时间和空间上高度不均衡——部分站点在高峰时段长期缺车、部分站点则长期满溢甚至停在路边堵塞交通。")
para("这种潮汐失衡带来两类典型问题：其一是“借不到车”，早晨宿舍区的车辆被集中骑走，下课时教学楼周边的车又被骑空；其二是“满站拒还”，另一端的站点很快停满，后来的用户只能把车停在站外或改道他处，既降低体验又影响通行。人工调度依赖运营人员的经验判断与线下搬运，不知道“什么时候、去哪个站、搬多少辆”最合适，成本高、响应慢。")
para("通过软件仿真对调度策略进行事前评估，能够在相同的需求环境下低成本地比较不同调度算法，为运营决策提供量化依据。因此本项目选择“软件仿真或平台原型”方案（方案B），构建一个校园共享单车智能调度与可视化仿真系统，在不接入真实运营商、不涉及真实定位与支付的前提下，完成路网建模、需求生成、车辆借还、调度优化与结果可视化，并将算法输出转化为调度员手机端可执行的任务，形成从仿真到执行的闭环。")
h2("（二）国内外研究现状")
h3("1. 共享单车再平衡问题")
para("共享单车再平衡（Bike Rebalancing）是共享出行运营的核心问题之一，其目标是在满足用户借还需求的前提下，通过车辆搬运将车辆在站点间重新分配，以最小化缺车、满溢与运输成本。根据需求是否随时间演化，可分为静态再平衡与动态再平衡两类：静态再平衡假设规划期内需求已知且不变，通常建模为带容量约束的车辆路径问题或运输问题；动态再平衡则考虑需求的随机性与时间演化，模型更为复杂。Raviv 等人将静态再平衡刻画为带装卸约束的路径问题，并给出精确与启发式求解方法。")
h3("2. 求解方法")
para("在求解方法上，精确方法以整数规划与最小费用流为代表，通过构建供给—需求网络并求最小费用最大流，可获得整数费用模型下的最优解；启发式方法则包括贪心、最近邻、自适应大邻域搜索（ALNS）与元启发式等，计算效率高但通常不保证最优。当调度车为有限数量且需沿路线连续访问多个站点时，问题进一步转化为带容量与时间窗的取送货车辆路径问题，属NP难问题，通常需要启发式方法求解。Ropke 与 Pisinger 提出的 ALNS 通过多组破坏与修复算子自适应搜索，是该类问题的主流启发式之一。")
h3("3. 站点库存控制")
para("在站点库存控制层面，可将单个站点的库存视为生灭过程：借车使库存减一、还车使库存加一，边界处请求失败。Raviv 与 Kolka 基于该模型以价值迭代求解最优库存，给出“可接受库存区间”，为本站点目标库存的设定提供了随机过程的理论依据。本文将其实现为与流体预测并列的可选目标库存方法，用于交叉对照。")
h3("4. 本文定位")
para("与上述研究相比，本文针对校园这一小规模、强潮汐、路网明确的场景，构建一个完整的仿真与调度原型：以离散事件仿真引擎复现校园一天的潮汐借还，以课表驱动的合成需求刻画工作日出行，以预测加调度算法提前把车从“会满”的站搬到“会缺”的站，以多种子对照实验量化不同策略的效果，并以iOS调度员端将算法结果转化为可执行任务。重点在于以最小费用流与穷举双重验证算法正确性，以多站派车与ALNS验证有限车队下的调度效果，并如实区分合成数据与真实运营的边界。")
h2("（三）本文主要工作")
bullet("建立了双校区底图与加权无向道路网络（82节点、109边），唯一跨校区连接为主校区南门—上园村路—东校区小西门（469米），实现站点投影、路径计算与封路绕行。")
bullet("以课表与三餐为骨架，从站点属性自动合成“工作日（按课表）”全天的潮汐需求与零散出行，并支持大型活动、考试周、道路施工三类突发事件与提前公告开关。")
bullet("实现了固定种子、稳定排序、按步推进的离散事件仿真引擎，覆盖请求生成、借车、骑行、还车、满站改道与等待、有限车队执行与库存守恒。")
bullet("设计并实现了库存约束的流体期望预测（fluid-v2）与生灭过程最优库存（birth-death）两种目标库存方法，在需求水位曲线与可接受区间上识别站点缺口与盈余。")
bullet("实现无调度、单段配对（贪心/最小费用流）、最近邻、ALNS五种派车方法，并以独立穷举算法交叉验证ALNS的最优性。")
bullet("构建了以全屏底图加悬浮面板为核心的仿真控制台、三种热力图与时间轴回放、单槽可取消的算法对比平台、站点设置页，并扩展了iOS调度员端。")
bullet("针对仿真热点完成性能优化，在结果逐位不变的前提下将完整一天仿真由272秒提速至23.7秒（约11倍），并保证实时播放流畅。")
bullet("在八个场景120组、全天930分钟、30种子420次及生灭过程720次对照实验上完成验证，并如实记录合成数据假设、模型局限与功能偏差。")
h2("（四）本文组织结构")
para("本文后续章节安排如下：第二章进行需求分析；第三章描述系统总体架构与技术选型；第四章阐述关键模型与算法；第五章说明系统实现；第六章给出测试与实验分析；第七章总结全文并展望。")

# ------------------------------------------------------------------ 二、需求分析
h1("二、需求分析")
h2("（一）场景与范围")
para("系统面向课程实验操作者与调度员，运行于中文浅色桌面浏览器与iOS手机，无需登录。仅主校区、东校区以及两者之间的指定连接线参与模拟。校园数据共定义25个站点（主校区21个、东校区4个），总车位995辆；默认启用其中14个（主校区11个、东校区3个），总容量565辆、早7点初始库存290辆，站点数量、位置、车位与初始库存均可在“站点设置”页编辑。")
para("本系统为软件仿真原型，不接入真实共享单车运营商，不涉及真实定位、支付、开锁与权限。需求率采用课程合成参数，不代表实测调查结果；地图底图参考学校公开的报考指南地图与OpenStreetMap道路，经过概化处理，建筑外形与道路宽度为示意。")
h2("（二）用户角色")
bullet("研究与管理角色：调整场景与算法参数、启动/暂停/倍速仿真、查看调度决策与热力图回放、运行算法对比实验、编辑站点。")
bullet("调度员角色：在手机上查看当前与后续任务（去哪个站、装/卸多少辆、几点前到、为什么去），查看车辆状态与校园地图，接收新任务提醒。")
h2("（三）功能需求")
para("系统功能需求编号为FR01～FR13，逐项定义如表1所示。")
table(
    ["编号", "功能", "说明", "主要责任"],
    [
        ["FR01", "双校区底图与路网", "2.5D底图拖动缩放、道路层、指定跨校区线、封路绕行", "D/C"],
        ["FR02", "停车点CRUD与拖动选址", "容量库存合法、投影接入、删除关联确认、启用/停用", "A/C/D"],
        ["FR03", "工作日与预设场景", "按课表与站点属性合成工作日需求；OD、时段倍率可编辑", "B/D/C"],
        ["FR04", "运行控制", "开始、暂停、继续、结束、重置、倍速、步长、种子", "A/C"],
        ["FR05", "借还业务", "空站失败、满站改道或等待、守恒", "A"],
        ["FR06", "运营监测", "库存、缺车、满载、车辆状态、双校区统计", "A/C"],
        ["FR07", "需求估算", "fluid-v2与生灭过程两种目标库存，无未来泄漏", "B"],
        ["FR08", "多站派车", "无调度/单段配对/最近邻/ALNS统一约束", "B"],
        ["FR09", "手动与自动调度", "自动检查派车、手动调度、容量预留、路线和进度", "A/B/C"],
        ["FR10", "实验分析", "批量对照、统计推断、历史、指标图表、单槽可取消", "A/B/C"],
        ["FR11", "热力图与回放", "需求/未满足/预测风险三种热力图与时间轴回放", "C"],
        ["FR12", "调度员iOS端", "任务列表、车辆状态、校园地图、提醒振动", "C"],
        ["FR13", "持久化", "配置、不可变快照、逐步指标、任务、v2运行", "A"],
    ],
)
caption("表1 功能需求清单")
h2("（四）非功能需求")
para("系统要求相同配置、种子、版本和命令序列下结果可复现，仿真每阶段车辆守恒（含车载库存），本地可运行，业务可测试。性能上，一天的仿真要能快速跑完，实时播放不卡顿。运行采用单实验槽，同一时刻只能有一个交互或批量实验；非idle状态禁止结构配置的增删改。合成需求不得声称真实运营。")
h2("（五）数据假设与真实性说明")
para("本项目所有需求均为按课表与站点属性合成的泊松需求，不是真实骑行记录；地图底图与道路经过概化，部分道路长度由底图比例估算，仅跨校区链路469米等关键长度经确认；模型不考虑车辆损坏维修、调度员人力成本与天气等因素。上述假设在论文中如实说明，不把fixture截图或合成数据表述为校园实测。")
h2("（六）关键业务规则")
para("系统若干关键业务规则如表2所示，这些规则决定了仿真的正确性与可复现性。")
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
caption("表2 关键业务规则")
h2("（七）业务流程")
h3("1. 运行控制流程")
para("系统初始处于空闲状态，用户进入页面后仅加载配置，不自动开始运行。用户选择场景、设置参数与种子后点击开始，系统创建运行并占用运行槽，随后按墙钟倍速推进仿真；运行期间可暂停、继续、调整倍速或停止。重置时弹出三种选择：保存并重置、舍弃并重置、取消，取消不发送任何请求。异常退出不创建不完整的历史记录。")
h3("2. 借还与调度流程")
para("用户借车在空站立即失败并计入失败数；有车时扣减库存、产生骑行，按道路距离与速度计算到达时间。到达满站时按道路距离选择最近的可达空位站改道，无候选则进入等待并在后续步重试。自动调度每隔15分钟触发一次，系统估算站点供需、为有限车队规划多站路线并预留容量，调度车按路线逐站取送，运输与装卸耗时，运输到货后释放预留并入库。")
h3("3. 实验分析流程")
para("实验分析以场景、派车方法、目标库存方法、种子为维度批量生成运行组合，每组独立重建引擎与随机源并单独保存；运行结束后按场景与方法汇总均值、样本标准差与有效样本数，通过配对t检验与Wilcoxon检验比较方法差异，并通过图表对比各方法效果。")

# ------------------------------------------------------------------ 三、总体架构
h1("三、系统总体架构")
h2("（一）三端架构")
para("系统采用“后端—网页前端—iOS调度员端”三端结构。后端FastAPI承载仿真引擎、调度算法与REST/WebSocket接口；网页前端为Vue 3 + TypeScript + Vite + Leaflet单页应用，供研究人员配置场景、观看仿真与运行对比实验；iOS调度员端为SwiftUI原生应用，把后端生成的调度任务转化为司机可执行的指令。三端通过HTTP与WebSocket通信，网页与iOS共享同一份站点、路网与运行状态。")
figure(MAP_PNG, "图1 双校区2.5D底图与道路网络", width_cm=14.5)
h2("（二）后端分层")
para("后端按职责划分为路网、引擎、调度、服务、仿真接口与实验六个模块，各模块职责与实现位置如表3所示。")
table(
    ["模块", "职责", "关键实现"],
    [
        ["network", "路网投影、路径计算、封路绕行、可达性", "service.py（route / route_with_closures）"],
        ["engine", "离散事件仿真、借还/运输、有限车队、事件、不变量", "campus_flow_v2 / fleet_v2 / events_v2 / simulation"],
        ["dispatch", "需求预测、供需、配对与多站派车、ALNS、生灭过程", "forecast / supply_demand / routing / route_planner / alns / birth_death"],
        ["services", "校验、事务、运行管理、场景合并、实时运行服务", "validation / store / runtime_v2 / scenario_merge"],
        ["sim", "统一运行配置、工作日场景、对外接口、洞察接口", "config / weekday / api / compare / insight"],
        ["experiments", "批量组合、统计汇总、统计推断", "runner / stats / inference"],
    ],
)
caption("表3 后端模块划分")
h2("（三）数据流")
para("一次运行的数据流为：统一运行配置（sim/config.py）把用户配置翻译为冻结快照、车队/事件选项与规划器三样东西；工作日场景按启用站点的属性与车位生成OD需求；引擎按固定步长推进时间，每步依次处理调度车到达、骑行到达、等待重试与本步借车；每隔固定时间（默认15分钟）做一次调度决策——预测、供需、路线规划、车队执行；指标与热力数据通过接口返回给网页与iOS。")
h2("（四）单一推进者与可复现性")
para("架构上强调“单一推进者”原则：只有运行管理器能够推进引擎步进，API命令与引擎步进进入同一把锁/队列；前端与iOS只读取状态、不直接修改库存；调度模块只输出计划、不直接扣减库存。运行快照保存契约版本、引擎版本、路网版本、完整路网/站点/OD/参数与种子，倍速仅影响墙钟推进，墙钟不决定仿真结果。v2运行服务与v1运行管理器共用同一Store与SQLite，通过同一运行槽串行化，不并发可写。")
h2("（五）技术选型理由")
para("关键技术的取舍如表4所示，选择依据权衡了课程场景下的开发效率、可验证性与可维护性。")
table(
    ["选型", "理由", "对比的备选"],
    [
        ["Python + FastAPI", "算法与数值计算生态完善；接口自动生成文档；类型校验", "Java Spring（开发慢）、Flask（缺类型校验）"],
        ["Vue 3 + TypeScript + Vite", "上手快；类型安全；热更新体验好", "React（团队更熟悉 Vue）"],
        ["Leaflet（CRS.Simple）", "自绘校园底图直接当坐标系用，不需经纬度；轻量", "高德/百度（校园内部道路不完整且需密钥）"],
        ["ECharts", "趋势图与收敛曲线开箱即用", "D3（开发成本高）"],
        ["自绘 Canvas 热力层", "需两种配色与按站点聚合，现成插件不支持", "leaflet.heat"],
        ["SwiftUI（iOS 17）", "原生 iOS 开发快，可真机安装", "微信小程序（局域网调试受限）"],
        ["离散时间步仿真", "与调度决策周期一致；可复现便于对比", "纯事件驱动（实现复杂）"],
        ["ALNS（标准库）", "适合带容量与时间窗的多车取送；时间质量可权衡", "精确求解（规模稍大难解）、遗传（参数多）"],
    ],
)
caption("表4 关键技术选型对比")
h2("（六）数据库设计")
para("持久化使用SQLite与SQLAlchemy，启用外键。v1数据表包括站点、场景、OD需求、仿真配置、运行、指标、调度任务与批次；v2新增独立的campus_flow_v2_runs结果表，一次事务保存冻结配置、选项、完整状态序列与命令。历史快照保存完整路网、站点、OD、参数与版本，不以当前站点外键破坏旧历史。主要数据表结构如表5所示。")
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
h2("（七）接口设计")
para("接口前缀为/api/v1，返回统一错误体{code, message, details}。v2运行通过POST /api/v1/v2/runs启动，状态与控制复用/api/v1/runs/{id}路径按run_id自动分流；仿真接口统一在/api/sim下提供运行配置、洞察与调度员视图；场景合并提供预览与创建两个接口；WebSocket按seq合并推送完整状态。主要接口如表6所示。")
table(
    ["方法 路径", "说明"],
    [
        ["GET /health /runtime /map /roads /stations", "健康检查、运行槽、底图路网站点"],
        ["POST /stations / PATCH /stations/{id}", "新增（仅x/y）与拖动选址"],
        ["GET/POST/PATCH/DELETE /scenarios", "场景CRUD与OD倍率管理"],
        ["POST /scenarios/merge/preview", "场景合并预览（重叠提示）"],
        ["POST /scenarios/merge", "场景合并创建（独立副本）"],
        ["GET /api/sim/config", "统一运行配置（分组、范围、默认值）"],
        ["GET /api/sim/setup /driver", "仿真装载数据与调度员任务视图"],
        ["POST /runs /api/v1/v2/runs", "创建交互运行（v1/v2）"],
        ["POST /runs/{id}/control", "暂停/继续/停止/倍速/重置（v1/v2分流）"],
        ["GET /runs/{id}/supply-demand", "站点供需估算"],
        ["POST /runs/{id}/dispatch", "手动调度（幂等）"],
        ["GET /runs /runs/{id}/metrics", "历史与逐步指标查询"],
        ["POST /batches / GET /batches/{id}", "批量实验启动与查询"],
        ["WS /ws/runs/{id}", "按seq合并推送运行状态"],
    ],
)
caption("表6 主要接口清单")

# ------------------------------------------------------------------ 四、关键模型与算法
h1("四、关键模型与算法")
h2("（一）校园地图与路网建模")
para("校园底图为4500×3163像素的概化平面图，参考学校公开的报考指南地图与OpenStreetMap道路绘制，作为自绘坐标系直接使用。路网采用NetworkX加权无向图建模，共82个节点、109条边，边长以米为单位且大于0；站点通过道路边与偏移（road_offset）接入路网，偏移为沿折线累计长度的比例[0,1]。主校区与东校区之间只有一条跨区通道，长469米，双向通行。")
para("封路时路网服务接受明确的封闭边集合，封闭原始边的所有拆分段并自动绕行，保持原route调用兼容；无替代路时返回不可达。实测关闭E036后M10到M13由266.43米绕行至349.97米，关闭全部跨校区边后返回UNREACHABLE，封路恢复后路径与原结果一致。默认启用的14个站点清单如表7所示。")
table(
    ["站点", "名称", "校区", "容量", "早7点库存"],
    [[s["id"], s["name"], "主校区" if s["campus"] == "main" else "东校区", s["capacity"], s["initial_stock"]] for s in active_stations],
)
caption(f"表7 默认启用站点清单（{_n_active}站，主{_n_main}/东{_n_east}，总容量{_slots_active}，初始{_init_active}）")
h2("（二）需求与事件建模")
para("“工作日（按课表）”场景的需求完全由站点属性推出，不写死任何站点：站点按宿舍、教学、图书馆、食堂、体育等功能区分组；课表与三餐（北京交通大学大节08:00/10:10/14:00/16:10/19:00上课）写成若干“流”，每条流描述某时段从哪类站骑到哪类站，人数=系数×全部教学楼车位数之和。早7点车大多停在宿舍区，上课前“宿舍→教学楼”系数0.8，午餐“教学→食堂/宿舍”等时段依次叠加，形成完整的潮汐曲线。")
para("每条流在时段内用三角形到达曲线（上课前约10分钟最高）离散成5分钟一段的需求率；跨校区出行按校区亲和度折算（同校区1、跨校区0.05）。除潮汐外，全天叠加零散出行（默认每小时60次，上课时段减半），保证任何时段都有人在骑车。需求强度倍数可整体放大或缩小所有OD速率。工作日场景的主要课表与三餐“流”如表8所示，其中系数乘以全部教学楼车位数之和C得到该时段的出行人数。")
table(
    ["时段", "起点类 → 终点类（系数）", "对应出行"],
    [
        ["07:00–08:00", "宿舍→食堂(0.10)、宿舍→教学(0.80)、食堂→教学(0.10)", "早餐与第一大节到课"],
        ["09:50–10:10", "教学→教学(0.20)、教学→宿舍(0.08)、宿舍→教学(0.08)", "第二大节换教室"],
        ["12:00–13:10", "教学→食堂(0.45)、教学→宿舍(0.30)、食堂→宿舍(0.30)、食堂→图书馆(0.12)", "午餐与午休"],
        ["13:30–14:00", "宿舍→教学(0.60)、食堂→教学(0.05)", "第三大节到课"],
        ["15:50–16:10", "教学→教学(0.15)、教学→体育(0.12)、教学→宿舍(0.08)", "第四大节换教室与运动"],
        ["18:00–18:25", "教学→食堂(0.45)、教学→宿舍(0.25)、体育→食堂(0.08)", "晚餐"],
        ["18:25–19:00", "食堂→图书馆(0.25)、食堂→宿舍(0.25)、宿舍→教学(0.20)", "晚课与晚自习"],
        ["20:50–22:20", "教学→宿舍(0.12)、图书馆→宿舍(0.25)、教学→宿舍(0.30)", "晚课下课与自习结束"],
    ],
)
caption("表8 工作日场景课表与三餐出行流（系数×教学楼总车位C）")
para("系统支持三类突发事件：体育馆大型活动（开始前集中到达、结束后集中散场）、考试周（晚间自习需求上升）、教学区道路施工（13:00–17:00封闭9号与5号教学楼之间的道路）。事件支持“提前公告”开关：开启时提前30分钟可见，调度可预先布局；关闭时事件发生才可见，可作为一组对比实验。")
h2("（三）离散事件仿真引擎")
para("引擎按固定步长推进时间，每步依次处理：调度车到达、骑行到达、等待重试、本步借车。借车在空站立即失败并计入失败数；有车时扣减库存、产生骑行，按道路距离与速度计算到达时间；到达满站时按道路距离选择最近可达空位站改道，无候选则进入等待并在后续步重试。调度车队参数包括车数、每车容量、行驶速度与装卸每辆车的耗时，“装、卸、候车”都是真实的执行过程。")
para("引擎维护的指标包括：请求数、借车成功/失败、首次还车成功、调度搬运量、目标偏离度、未完成骑行/等待/运输、缺车站分钟数、满站分钟数、额外骑行距离、调度成本、算法计算耗时、借车成功率、首次还车成功率与车辆利用率等，完整列表见附录B。每个阶段校验守恒不变量：总车数=库存+骑行+等待+车载库存；stock≥0且stock+reserved≤capacity。")
h2("（四）站点库存预测")
h3("1. 流体期望预测 fluid-v2")
para("fluid-v2从当前状态出发，以步为单位确定性地向前推演一个预测窗口（默认30分钟），复制当前期望库存、预留、已知骑行与等待，逐步计算每个站的“需求水位曲线”。取曲线最低点作为缺口依据，而不是用窗口总借车减总还车，从而避免“先借后还”的站被误判为不缺车。每站安全库存按泊松分布计算：S_i=max(safety_stock, Q95(Poisson(B))−B)，Q95为95%分位数，需求越大的站波动越大、留的余量越多。")
h3("2. 生灭过程最优库存 birth-death")
para("birth-death（参考Raviv & Kolka 2013）把站点库存视为生灭过程（借车−1、还车+1），用均匀化加价值迭代求每个初始库存下的期望失败次数F(x)，得到最优库存x*=argmin F(x)与“可接受库存区间”[low, high]={F≤F*+容差}：低于下限算缺口，高于上限算盈余。默认仍为fluid-v2，生灭过程作为可选对照与满站改进方法。")
h2("（五）调度决策：供需配额与多站派车")
para("调度决策分两步。第一步是供需：由StationBook维护每个站的盈余与缺口余量，所有车辆共享这本账，防止两辆车抢同一个站；每站缺口对应首次缺车时刻（送车截止）、盈余对应首次满站时刻（取车截止）。第二步是路线：为每辆车规划有序的访问列表(站点,取或送)，装卸数量在评估时按车辆载量、站点余量、预计库存逐站截断，保证任何解都满足可行性约束。")
para("系统实现五种派车方法：无调度（对照）、单段配对·贪心、单段配对·最小费用流（一趟一取一送，作为单段基线）、最近邻（多站最近邻贪心）、ALNS（自适应大邻域搜索，本项目主算法）。")
para("ALNS（参考Ropke & Pisinger 2006）以最近邻为初始解。目标函数为：未满足缺口×100 + 溢出×100 + 晚到（辆·分钟）+ 行驶（车·分钟）+ 收车时车上仍有车×100。每20次迭代按得分自适应更新算子权重，以模拟退火作为接受准则，且只使用由种子构造的随机数生成器保证可复现。行驶时间与装卸时间都按仿真步长向上取整。ALNS的破坏与修复算子如表9所示。")
table(
    ["类型", "算子", "说明"],
    [
        ["破坏", "随机移除", "随机删除若干停靠点"],
        ["破坏", "最差移除", "删除对目标函数贡献最差的停靠点"],
        ["破坏", "相关性移除", "行驶时间与截止时刻相近的停靠点一起移除"],
        ["修复", "贪心插入", "按最小增量代价逐个插入停靠点"],
        ["修复", "后悔值插入", "后悔值（regret-2）衡量不插入的代价，优先插最紧急者"],
    ],
)
caption("表9 ALNS破坏与修复算子")
para("ALNS的最优性以独立穷举算法交叉验证：在60个4站2车算例中，ALNS在种子42与7下分别有57/60、58/60达到穷举最优；最近邻40/60达到最优。ALNS的优势主要体现在满站时长，而非借车成功率。")
para("为应对“先满后取”的潮汐站点，系统支持候车装车（staging）：对预计很快会停满的站（如上课前的教学楼），调度车可提前到站等候，等车停进来再装走，最长等待时间可配置（默认15分钟）。多站路线还支持重规划：正在前往或装卸的一站被锁定，其后未开始的停靠点可替换；车上已有的载量必须在新路线中送出。规划承诺采用保守账本，同一批库存与空位不重复许给多条路线，执行侧在到站时按实际可用量截断，实现部分取送。")

# ------------------------------------------------------------------ 五、系统实现
h1("五、系统实现")
h2("（一）网页仿真控制台")
para("仿真控制台（SimPage）以全屏底图加悬浮面板组织：实时地图用站点颜色表示缺车、偏少、正常、偏满、满站，并叠加调度车位置、调度路线、封路与活动范围；运行条提供开始、暂停、倍速、单步与立即规划；关键指标以卡片展示。地图框与校园底图同比例，默认完整显示整张地图，可缩放拖动但不越界。")
para("右侧面板包含调度决策日志（每次规划的理由与ALNS收敛曲线，虚线为最近邻初始解）、站点分析（单站库存与预测）、全天趋势三部分，两侧面板可收起。")
para("站点颜色按可借库存占容量的比例分档：空站、偏少、正常、偏满、满站五档，调度车用独立标记与停靠标签区分，行驶时沿折线插值移动并显示载量；封路路段与大型活动的到场/散场范围在地图上高亮。地图框与底图同比例，最小缩放即可看到整张校园，缩放拖动不会越出边界。")
h2("（二）三种热力图与时间轴回放")
para("系统实现三种热力图：需求热力（借车加还车次数）、未满足热力（用两种颜色分别表示“借不到车”与“满站还不进”）、预测风险热力（每5分钟记录一次预测，分别显示“预计借不到车”与“预计停满溢出”）。时间窗可选最近15分钟、最近1小时与当天累计。时间轴回放支持拖回当天任意时刻，查看当时的地图状态，便于对比调度前后的热力变化。")
h2("（三）算法对比平台")
para("算法对比页（ComparePage）可选多种派车方法、目标库存方法与多个随机种子批量运行，运行时显示进度与预计剩余时间，可中途取消，同一时间只运行一个批次。统计上输出均值、样本标准差与95%置信区间，并以配对t检验（同一场景与种子下比较两个方法）与Wilcoxon符号秩检验、Holm多重比较校正给出显著性，说明结论不是单次运行的偶然结果。")
h2("（四）站点设置页")
para("站点设置页（StationsPage）支持编辑站点位置、车位数、早7点初始库存与启用状态。工作日场景的需求随站点属性自动变化：改站点的功能区、车位数或启用新站点，需求随之重算，无需手工维护OD。")
h2("（五）iOS调度员端")
para("iOS调度员端采用SwiftUI（iOS 17，XcodeGen生成工程）。手机每0.8秒轮询后端/api/sim/driver，与电脑在同一局域网即可使用。功能包括：任务列表（当前任务与后续任务，含去哪个站、装/卸多少辆、几点前到、为什么去——理由由后端根据预测生成，例如“预计08:10缺车”）、车辆状态（行驶中、等待、装卸进度）、完整校园地图（可缩放拖动，跟随调度车或查看全图，显示路线与站点状态）、新任务弹出横幅并振动提醒。算法输出由此不再是图表，而是调度员能直接执行的指令。")
h2("（六）仿真性能优化")
para("性能优化以“结果完全不变”为前提，通过先剖析、再针对热点优化，将完整一天仿真（无界面、ALNS）由272秒提速至23.7秒，速度提高约11倍，借车成功率逐位相同（0.938938…）。主要优化项如表10所示。")
table(
    ["优化项", "问题", "方法", "复杂度变化"],
    [
        ["需求率积分", "分段需求率每次积分从头逐段累加", "改前缀和加二分查找", "单次查询 O(n)→O(log n)"],
        ["封路路径缓存", "封路下反复求最短路", "以(起点,终点,封闭边集)为键缓存，不可达也缓存", "命中即复用"],
        ["目标偏离度降频", "偏离度每步都算", "只在输出时每15分钟算一次（deviation_interval_sec=900）", "整日快约一倍"],
        ["站点余量最小值", "每次追加停靠都重扫库存序列", "改为对区段取最小值，规划副本间共享", "避免重复扫描"],
        ["场景缓存", "已知事件集合不变时重复构建", "复用同一份场景，只读共享", "省去重建"],
        ["省掉无效深拷贝", "无可见活动也深拷贝场景", "无可见活动时直接返回原场景", "省去深拷贝"],
    ],
)
caption("表10 仿真性能优化项")
para("实时播放流畅度方面，原先每次调度规划都在显示线程里同步计算，仿真时间每隔十几分钟就卡一下。改为经典的生产者—消费者加缓冲模式：计算线程提前算出约1.5秒（墙钟）×倍速的仿真内容，按步存成快照放入缓冲区；展示线程按固定速度推进显示时间；前端读取状态时不加锁，直接取当前帧快照。优化后帧间最长间隔约0.56秒（120倍速）、0.24秒（600倍速），不再有秒级卡顿，且不改变仿真结果。")
para("正确性保证上，同一随机种子在优化前后各跑一次，逐项比较所有指标结果完全相同；全部自动化测试保持通过。上述两项性能数据在开发用Mac上测得，写论文时应在同一台机器、同样配置下重测一次并注明CPU、内存与Python版本。")
h2("（七）前端工程架构")
para("前端为Vue 3 + TypeScript + Vite单页应用，Pinia集中管理运行、配置与历史三类状态；地图采用Leaflet的CRS.Simple非地理坐标系，直接在组件边界进行图像坐标与Leaflet坐标的转换，天然适配自绘校园底图。趋势图与收敛曲线采用ECharts开箱即用的图表能力；三种热力图因需要双色配比与按站点聚合，采用自绘Canvas热力层实现，而非现成的leaflet.heat插件。")
para("前端支持显式Mock开关：未启动后端时以本地Mock数据驱动页面与浏览器测试，关闭Mock后走真实REST/WebSocket。状态经WebSocket按递增seq合并推送，断线可降级为GET轮询；前端只读取状态、不直接修改库存，所有写操作经幂等命令接口提交。这一设计使同一套视图逻辑既能用于Mock自测，也能直接切换到真实后端验收。")

# ------------------------------------------------------------------ 六、测试与实验
h1("六、测试与实验")
h2("（一）测试体系")
para("测试分为四层：单元测试（各成员模块）、接口测试（契约DTO）、集成测试（真实引擎+调度+路网+临时数据库）、验收测试（关闭前端Mock的端到端业务）。模块级测试可使用显式替身，系统级验收必须使用真实引擎、真实调度、真实路网与临时数据库，并关闭前端Mock。关键原则：不得删除断言或跳过失败来通过检查；测试替身仅用于模块自测；空测试集视为未验收。")
para("两轮集成后的自动化与验收结果如表11所示，均为真实集成环境下的实际结果。")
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
caption("表11 测试与验收结果汇总")
h2("（二）实验设计")
para("实验采用配对设计：同一场景与种子下，不同派车方法使用相同的请求序列，故用配对t检验与Wilcoxon符号秩检验比较借车成功率，并以Holm法校正多重比较；借车成功率以多种子均值及其95%置信区间报告，从而排除种子间需求波动的干扰。建议的实验组包括：策略对比（不调度/单段配对/最近邻/ALNS）、预测方法对比（fluid-v2与birth-death）、事件公告作用（开启/关闭）、敏感性分析（调度车数量与需求强度）与性能对比。")
para("每个(场景,方法)组对每个指标给出均值、样本标准差与有效样本数n：null值排除、不当作0；标准差为样本标准差（除以n−1），n<2时为null。配对比较以同一种子下的指标差值为样本，报告差值的95%置信区间、Holm校正后的配对t检验p值与Wilcoxon符号秩检验p值，以及“前者更好/持平/更差”的种子计数，使方法间的差异可归因于派车策略本身而非种子波动。")
h2("（三）第一轮：三策略对照实验")
para("第一轮实验采用八个独立场景（早课、上午下课、午餐、午课、下午下课、晚餐、晚课、返寝），三种策略（无调度、贪心、最小费用流），五个随机种子42～46，共8×3×5=120组，每组有效n=5，统一120分钟时长、60秒步长、每900秒触发一次调度。八个场景的时间窗口如表12所示。")
scn_rows = []
for s in scenarios:
    if s["id"] not in SCENARIO_CN:
        continue
    start = s["start_minute"]
    end = start + s["duration_min"]
    scn_rows.append([SCENARIO_CN[s["id"]], s["name"], hhmm(start), hhmm(end), s["duration_min"]])
table(["场景", "名称", "开始", "结束", "时长(分)"], scn_rows)
caption("表12 第一轮八个实验场景")
para("各场景借车成功率、调度量与调度成本如表13所示。")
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
caption("表13 第一轮120组对照实验结果（均值 ± 样本标准差，n=5）")
figure(FIG / "fig_borrow_success_rate.png", "图2 第一轮各场景借车成功率对比")
para("第一轮结果表明：无调度策略下各场景借车成功率介于40.7%～99.5%，早课、晚课等高峰场景明显偏低；贪心与最小费用流将绝大多数场景借车成功率提升至100%，但二者在多数场景重合，仅晚课成本略低，不能据此宣称最小费用流普遍更优。")
h2("（四）第二轮：有限车队多站派车对照")
para("第二轮在组合环境（A执行器+D路网与全天场景+B派车）中完成30种子配对实验。全天930分钟、每15分钟自动检查（62次）、调度车容量20；需求加压仅在实验脚本中（mult放大OD速率，base=0.1把课间零需求补为高峰倍率10%），未改D数据。420次全部完成。借车成功率均值如表14所示。")
table(
    ["配置", "不调度", "单段配对", "最近邻", "ALNS"],
    [
        ["①加压+活动+修路，1车", "84.27%", "96.08%", "97.64%", "97.20%"],
        ["①加压+活动+修路，2车", "84.27%", "98.04%", "98.40%", "98.47%"],
        ["②高峰×3，1车", "84.22%", "96.35%", "97.56%", "97.74%"],
        ["②高峰×3，2车", "84.22%", "98.77%", "99.38%", "99.43%"],
    ],
)
caption("表14 第二轮多站派车借车成功率（30种子均值）")
figure(FIG / "fig_v2_borrow_success_rate.png", "图3 第二轮四种派车方法借车成功率对比")
para("配对检验（Holm校正后，t检验与Wilcoxon一致）表明：调度相比不调度提升+11.8～+14.5个百分点；最近邻与ALNS均显著优于单段配对（+0.4～+1.6）；ALNS相比最近邻在多数配置不显著。ALNS的优势在满站时长：其满站时长268～541站·分钟，约为最近邻1282～1518的1/3～1/5，代价是调度车行驶更多（344～535车·公里对58～425车·公里）。四种派车方法在各配置下的满站时长与调度车行驶距离如表15所示。")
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
caption("表15 第二轮满站时长与调度车行驶距离（30种子均值）")
h2("（五）生灭过程最优库存对比")
para("生灭过程作为可选目标库存方法与fluid-v2按种子配对对比（360+360次）：借车成功率未优于fluid-v2（12组差值−0.11～−0.44个百分点，Holm校正后多数不显著）；但配合ALNS时满站时长下降21%～52%（541→428、268→181、505→363、268→128站·分钟）。解读为：生灭模型只看30分钟窗口且容许区间较宽，提前补车少于fluid-v2的“水位最低点+安全余量”，但对溢出的显式建模与ALNS的满站目标叠加带来明显满站改善。")
h2("（六）全天真实运行关键数据")
para("第二轮在隔离数据库上以campus数据、全天场景、930分钟、seed=42、自动调度开启实际运行，关键数据如表16所示。")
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
caption("表16 第二轮全天运行关键数据")
para("全天运行验证了有限车队、多站路线、自动调度、三类事件与封路绕行的主链路：27条路线全部为多站，最多6站，75个停靠点（29取/46送），最大载量20，取送守恒；三类事件均经历announced→active→ended；修路窗口内跨校区不可达请求被记录为失败而不中断仿真。")
h2("（七）局限与真实性说明")
bullet("需求率为课程合成参数，非实测调查结果；工作日场景由课表与站点属性生成，不代表真实骑行记录。")
bullet("路网部分边长来自在线中心线量算与底图比例估算，仅道路50（100米）与跨校区链（469米）由用户确认。")
bullet("预测模型为流体期望近似，只防缺车、未同时约束满站；需求波动仅以泊松安全余量近似。")
bullet("自动调度只给空闲车辆规划，全天运行排队队列始终为0，与“车辆全忙时排入后续路线”的字面要求存在偏差。")
bullet("考试周实际为19:00–21:00窗口调整（0.7倍率+11条附加OD），非完整全天日需求模板。")
bullet("真实事件样例均为提前30分钟预告，无真实突发封路样例（单元/Mock已覆盖突发可见性）。")
bullet("重规划与部分取送仅有服务层/单元证据，无公开HTTP/UI入口；v2历史不在实验分析页展示。")
bullet("性能数据在开发用Mac上测得，需在同一台机器重测注明环境；Python版本与基线存在环境偏差。")

# ------------------------------------------------------------------ 七、总结与展望
h1("七、总结与展望")
h2("（一）总结")
para("本文设计并实现了一个校园共享单车智能调度与可视化仿真系统。系统以课表与站点属性合成工作日潮汐需求，构建按步推进的离散事件仿真引擎，实现有限车队、多站路线与三类突发事件；在预测层提供fluid-v2流体期望预测与生灭过程最优库存两种目标库存方法；在调度层实现无调度、单段配对、最近邻与ALNS五种派车方法，并以穷举算法交叉验证最优性；在前端提供实时控制台、三种热力图回放与算法对比平台，并扩展iOS调度员端形成从仿真到执行的闭环；针对仿真热点完成约11倍的性能优化且结果逐位不变。")
para("在方法层面，本文的贡献主要体现在：以最小费用流与穷举算法双重验证保证了配对算法最优性；以fluid-v2需求水位曲线改进了对“先借后还”潮汐站点的供需估算；以多站派车模型与ALNS在有限车队下取得满站时长的显著改善；以生灭过程模型提供了最优库存的随机过程对照；以生产者—消费者缓冲模式在不改变仿真结果的前提下实现实时流畅播放。")
h2("（二）展望")
para("后续工作可从以下方面展开：一是引入真实校园骑行调查数据，替代课程合成需求率，并用机器学习方法预测需求；二是将自动调度扩展到忙碌车辆的后续路线规划，消除全天运行队列为0的偏差；三是补齐考试周全天模板与真实突发封路样例，使事件建模更完整；四是研究强化学习调度与更大规模路网上的算法比较；五是移动端接入推送通知与GPS，并加入调度员任务反馈闭环。")
para("需要强调的是，本文所构建的系统是面向课程实验的仿真原型，其需求数据、部分道路边长与运营假设均与真实运营存在差距。将本文的方法与结论迁移到真实运营场景时，必须接入经过实测核验的需求调查数据与完整的道路测距依据，并对车辆损坏维修、调度员人力成本、天气等现实约束进行补充建模，方可形成对真实运营有参考价值的结论。")
para("此外，本文在工程上强调可复现性：同一配置、种子、版本与命令序列下，仿真结果逐位一致；墙钟只影响播放节奏、不参与仿真计算；调度算法只使用由种子构造的随机数生成器。这一设计既保证了对照实验的公平性，也为后续在更大规模路网与更多元启发式上复现与扩展本文方法提供了可验证的基础。")

# ------------------------------------------------------------------ 参考文献
h1("参考文献")
for ref in [
    "[1] 交通运输部等十部门. 关于鼓励和规范互联网租赁自行车发展的指导意见[Z]. 2017.",
    "[2] Ropke S, Pisinger D. An adaptive large neighborhood search heuristic for the pickup and delivery problem with time windows[J]. Transportation Science, 2006, 40(4): 455-472.",
    "[3] Raviv T, Tzur M, Forma I A. Static repositioning in a bike-sharing system: models and solution approaches[J]. EURO Journal on Transportation and Logistics, 2013, 2(3): 187-229.",
    "[4] Raviv T, Kolka O. Optimal inventory management of a bike-sharing station[J]. IIE Transactions, 2013, 45(10): 1077-1093.",
    "[5] Ahuja R K, Magnanti T L, Orlin J B. Network Flows: Theory, Algorithms, and Applications[M]. Englewood Cliffs: Prentice Hall, 1993.",
    "[6] Schuijbroek J, Hampshire R C, van Hoeve W-J. Inventory rebalancing and vehicle routing in bike sharing systems[J]. European Journal of Operational Research, 2017, 257(3): 992-1004.",
    "[7] Contardo C, Morency C, Rousseau L-M. Balancing a dynamic public bike-sharing system[R]. Montreal: CIRRELT, 2012.",
    "[8] Ross S M. Introduction to Probability Models[M]. 11th ed. San Diego: Academic Press, 2014.",
    "[9] Hagberg A A, Schult D A, Swart P J. Exploring network structure, dynamics, and function using NetworkX[C]//Proceedings of the 7th Python in Science Conference (SciPy 2008). 2008: 11-15.",
    "[10] Tiangolo S. FastAPI Documentation[EB/OL]. https://fastapi.tiangolo.com/.",
    "[11] Vue.js 官方文档[EB/OL]. https://cn.vuejs.org/.",
    "[12] OpenStreetMap contributors. OpenStreetMap[EB/OL]. https://www.openstreetmap.org/copyright.",
    "[13] Leaflet 官方文档[EB/OL]. https://leafletjs.com/.",
    "[14] Apple Inc. SwiftUI[EB/OL]. https://developer.apple.com/xcode/swiftui/.",
]:
    p = DOC.add_paragraph()
    _spacing(p, 0, 0, 1.25)
    _set_font(p.add_run(ref), F_LATIN, F_BODY, 10.5)

# ------------------------------------------------------------------ 附录
h1("附录A 运行说明")
para("本系统为本地可运行原型。后端安装与启动依赖Python 3.12+，前端依赖Node 20+，iOS端依赖Xcode与iOS 17，具体步骤如下：", indent=False)
code_block(
    "python -m venv .venv\n"
    ".\\\\.venv\\\\Scripts\\\\python.exe -m pip install -r backend/requirements-lock.txt\n"
    ".\\\\.venv\\\\Scripts\\\\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000"
)
code_block(
    "cd frontend\n"
    "npm ci\n"
    "npm run dev"
)
para("页面访问 http://localhost:5173，API文档访问 http://localhost:8000/docs。iOS端打开ios/CampusDispatch/CampusDispatch.xcodeproj选择模拟器运行，服务器地址在设置中改为电脑局域网IP（真机需同一Wi-Fi并配置签名）。检查命令为scripts/check.ps1（常规）与scripts/check.ps1 -Acceptance（正式验收）。正式校园数据使用环境变量DATA_PROFILE=campus并指定独立的DATABASE_URL。", indent=False)

h1("附录B 指标口径")
table(
    ["指标", "口径"],
    [
        ["borrow_success_rate", "借车成功 / 借车请求，零分母为null"],
        ["first_return_success_rate", "首次还车成功 / 首次还车尝试"],
        ["shortage_station_min / full_station_min", "各站缺车/满载持续时间总和（站·分钟）"],
        ["dispatch_quantity / dispatch_cost_bike_m", "已发车量及量×原始米距离"],
        ["queue_wait_sec", "已分配路线的排队等待，pending/total另列"],
        ["utilization", "骑行车辆时间积分 /（总车数×实际已模拟时长）"],
        ["车载库存", "车辆数=停车+骑行+等待还车+车上载货，排队计划不计载货"],
        ["target_deviation", "Σ|stock+reserved_inbound−目标库存|"],
        ["algorithm_compute_ms", "调度算法计算耗时（毫秒）"],
        ["unfinished_riding / waiting / transporting", "终止时仍在途的骑行/等待/运输数量"],
    ],
)
caption("表17 指标字段口径")

h1("附录C 成员分工与实际贡献")
para("本系统由六名成员并行开发完成，成员以A～F代称，各自真实姓名与组号待团队确认后填入。各成员实际贡献范围如下，评分表（满分100）由团队确认后填写，本文不预填团队分数。最新一轮（工作日场景、热力图回放、iOS端、性能优化、站点设置与前端改版）的具体成员归属以团队确认为准。", indent=False)
table(
    ["成员", "职责", "实际贡献范围"],
    [
        ["A", "后端与仿真", "离散仿真引擎、运行管理、持久化、REST/WS；有限车队、多站路线执行与重规划、事件生效、自动调度执行、场景合并校验"],
        ["B", "预测与派车", "fluid-v2预测、供需、三策略；多站派车（单段配对/最近邻/ALNS）、生灭过程最优库存、统计实验"],
        ["C", "前端", "五页面、地图交互、REST/WS客户端；热力图回放、车辆位置、事件界面、iOS调度员端、算法对比与站点设置页"],
        ["D", "地图与数据", "底图、路网、站点、八场景；全天预设、活动/考试周/修路模板、封路绕行、地名与署名"],
        ["E", "联调与集成", "契约维护、真实集成、验收测试；全联调、功能审计、全天运行、验收与实验证据"],
        ["F", "文档与课程交付", "论文、答辩PPT、运行说明、来源索引、课程检查表"],
    ],
)
caption("表18 成员分工与实际贡献（评分待确认）")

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
    "\n"
    "class ExperimentPort(Protocol):\n"
    "    def run_batch(self, request: DTO, run_once: RunOnce,\n"
    "                  on_progress: OnProgress) -> DTO: ..."
)
para("v2在既有协议上扩展了有限车队派车接口：DispatchService.plan_routes接收含车队、事件与路网的状态视图，输出每辆车的有序停靠点计划；CampusFlowEngine接收planner回调并执行多站路线。sim模块统一运行配置（config.py）把配置翻译为snapshot、options与planner三样东西。该协议保证引擎不依赖HTTP或ORM、算法不读取未来实际事件、调度不直接修改库存。", indent=False)

h1("附录E 验收证据")
para("系统级验收在关闭前端Mock、接入真实campus后端的环境下由浏览器驱动完成。图4～图8给出部分真实证据截图（其中库存热力图、车辆位置为浏览器Mock自测证据，图注已在正文标注）。", indent=False)
figure(UIV2 / "campus-day-real-v2.png", "图4 全天运行真实状态", width_cm=13.0)
figure(UIV2 / "v2-audit-roadwork.png", "图5 修路封边与实时库存/事件", width_cm=13.0)
figure(UIV2 / "v2-audit-events.png", "图6 事件状态（活动结束/考试周生效/修路结束）", width_cm=13.0)
figure(ROOT / "docs/handoffs/C/evidence/v2/map-inventory-bands.png", "图7 库存热力图（空/半满/满三档）", width_cm=12.0)
figure(ROOT / "docs/handoffs/C/evidence/v2/run-events-heatmap.png", "图8 事件状态与热力图叠加", width_cm=12.0)

h1("附录F 默认运行参数")
para("系统统一运行配置（sim/config.py）把全部可调参数分组、给出范围与默认值，前端据此生成配置面板。默认参数如表19所示。", indent=False)
table(
    ["分组", "参数", "默认值", "范围"],
    [
        ["需求", "场景 scenario_id", "工作日（按课表）", "工作日/原八场景"],
        ["需求", "需求强度 demand.scale", "1.0×", "0.2～4.0"],
        ["需求", "零散出行 background_per_hour", "60 次/小时", "0～300"],
        ["需求", "体育馆活动 events.activity", "开", "开/关"],
        ["需求", "考试周 events.exam_week", "关", "开/关"],
        ["需求", "道路施工 events.roadwork", "开", "开/关"],
        ["需求", "事件提前公告 events.announced", "开", "开/关"],
        ["车队", "调度车数量 fleet.count", "2 辆", "1～6"],
        ["车队", "每车容量 fleet.capacity", "20 辆", "1～60"],
        ["车队", "行驶速度 fleet.speed_kmh", "10 km/h", "1～40"],
        ["车队", "装车耗时 load_sec_per_bike", "6 秒/辆", "1～120"],
        ["车队", "卸车耗时 unload_sec_per_bike", "6 秒/辆", "1～120"],
        ["调度", "调度算法 dispatch.method", "alns", "5 种方法"],
        ["调度", "目标库存 dispatch.target_method", "fluid-v2", "fluid-v2/birth-death"],
        ["调度", "检查间隔 check_interval_min", "15 分钟", "1～120"],
        ["调度", "预测窗口 horizon_min", "30 分钟", "5～180"],
        ["调度", "安全库存 safety_stock", "5 辆", "0～30"],
        ["调度", "单次取车上限 max_dispatch", "40 辆", "1～200"],
        ["调度", "ALNS迭代次数 alns_iterations", "100 次", "10～2000"],
        ["仿真", "随机种子 seed", "42", "0～2^31−1"],
        ["仿真", "仿真步长 step_sec", "60 秒", "15/30/60"],
        ["仿真", "骑行速度 ride_speed_kmh", "12 km/h", "3～30"],
        ["仿真", "播放倍速 speed", "60×", "1～600"],
    ],
)
caption("表19 默认运行参数")

h1("附录G 生灭过程最优库存模型")
para("生灭过程最优库存（birth-death）把单站库存建模为0..C的连续时间马尔可夫链，借车使状态减一、还车使状态加一，边界处请求失败。核心求解过程如下：", indent=False)
code_block(
    "F(x)  : 从库存 x 出发，窗口内期望借车失败与还车失败之和\n"
    "x*    = argmin F(x)                      # 最优目标库存\n"
    "[low, high] = { x | F(x) <= F* + tol }   # 可接受区间，tol 默认 0.3\n"
    "\n"
    "# 用均匀化 + 逆向价值迭代精确计算 F(x)：\n"
    "# 对每个状态 x 维护借车失败成本与还车失败成本，按转移速率\n"
    "# 迭代到收敛，得到每一初始库存下的期望失败次数。"
)
para("与fluid-v2“需求水位曲线最低点+泊松安全余量”的确定性期望近似不同，生灭过程显式建模借还与失败的随机过程，并给出可接受库存区间：低于下限必须补车、高于上限需要腾位。其代价是只建模30分钟窗口内的期望、容许区间较宽，提前补车少于fluid-v2，因此在本文实验中借车成功率未优于fluid-v2，但配合ALNS的满站目标时满站时长显著下降。", indent=False)

DOC.save(OUT)
print("saved", OUT, "abstract_len", len(ABSTRACT))
