# -*- coding: utf-8 -*-
"""Draw architecture & flow diagrams (PNG) with matplotlib for the README/docs."""
from __future__ import annotations

import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

C_AGENT = "#E8F0FE"
C_ENG = "#E6F4EA"
C_TOOL = "#FFF4E5"
C_DATA = "#F3E8FD"
C_EDGE = "#5F6368"


def box(ax, x, y, w, h, title, sub="", fc="#FFFFFF", fs=10.5, subfs=8.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                                linewidth=1.3, edgecolor=C_EDGE, facecolor=fc))
    if sub:
        ax.text(x + w / 2, y + h * 0.64, title, ha="center", va="center", fontsize=fs, weight="bold")
        ax.text(x + w / 2, y + h * 0.30, sub, ha="center", va="center", fontsize=subfs, color="#333333")
    else:
        ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs, weight="bold")


def arrow(ax, p1, p2, style="-|>", color="#5F6368", ls="-", lw=1.4, rad=0.0):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=12, linewidth=lw,
                                 color=color, linestyle=ls, connectionstyle=f"arc3,rad={rad}",
                                 shrinkA=2, shrinkB=2))


def architecture():
    fig, ax = plt.subplots(figsize=(13, 8.2), dpi=150)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.965, "lceda-sim-agent · 架构总览", ha="center", fontsize=16, weight="bold")
    ax.text(0.5, 0.932, "对话/CLI 驱动：工程 → 网表 → SPICE 模型 → ngspice → 指标/门禁 → 优化/容差 → 回写复验（失败回滚）",
            ha="center", fontsize=9.5, color="#444444")

    # layer labels
    for y, name in ((0.845, "Agent 接入层"), (0.60, "引擎层"), (0.355, "工具层"), (0.115, "数据与证据")):
        ax.text(0.012, y, name, rotation=90, va="center", ha="center", fontsize=10, color="#555555", weight="bold")

    # Agent layer
    box(ax, 0.05, 0.78, 0.27, 0.13, "AI 宿主 / 模型", "WorkBuddy · DeepSeek · Qwen · …\n（对话触发 / CLI）", C_AGENT)
    box(ax, 0.36, 0.78, 0.27, 0.13, "命令行 CLI", "python -m lceda_sim_agent\nsim / optimize / montecarlo / flow", C_AGENT)
    box(ax, 0.67, 0.78, 0.28, 0.13, "YAML 流程引擎 flow.py", "模板 · 审批点 · 门禁 · 回滚 · 事件日志", C_AGENT)

    # Engine layer (row of modules)
    eng = [
        (0.05, 0.55, 0.20, 0.13, "lceda.py 桥接", "lceda-pro open/invoke/save\n不直读磁盘 .eprj3"),
        (0.27, 0.55, 0.20, 0.13, "netlist.py / models.py", "Protel2 → 电路 IR\nLCSC/MPN → SPICE 模型"),
        (0.49, 0.55, 0.20, 0.13, "spice.py", "IR → ngspice 网表\n多单元展开 · wrdata"),
        (0.71, 0.55, 0.24, 0.13, "runner.py / measure.py", "ngspice 批处理 · 隐藏窗口\n指标：增益/带宽/f0/Q/失调/削顶"),
    ]
    for x, y, w, h, t, s in eng:
        box(ax, x, y, w, h, t, s, C_ENG, fs=10, subfs=8)

    # Tool layer
    tools = [
        (0.05, 0.315, 0.20, 0.13, "simrun.py 门禁", "基线/复验统一入口\n约束表达式 → passed"),
        (0.27, 0.315, 0.20, 0.13, "optimize.py", "Nelder-Mead + E96 网格\nbest_params / 轨迹"),
        (0.49, 0.315, 0.20, 0.13, "mc.py", "蒙特卡洛 + 单因素敏感度\n达标率 / p05–p95 / 最敏感"),
        (0.71, 0.315, 0.24, 0.13, "apply.py", "快照/回滚(sha256)\n回写 Value · 导出网表"),
    ]
    for x, y, w, h, t, s in tools:
        box(ax, x, y, w, h, t, s, C_TOOL, fs=10, subfs=8)

    # Data layer
    box(ax, 0.05, 0.05, 0.27, 0.13, "嘉立创EDA 工程 .eprj3", "C1/C2/C3 三个案例 · lceda-pro 4.1.140", C_DATA)
    box(ax, 0.36, 0.05, 0.27, 0.13, "cases/", "netlist · IR · mapping · spec/metrics\nopt/mc · verify · 报告", C_DATA)
    box(ax, 0.67, 0.05, 0.28, 0.13, "runs/", "sim · opt · mc · snapshots\nflows（state/events/steps）", C_DATA)

    # arrows
    arrow(ax, (0.185, 0.78), (0.185, 0.68))            # host -> bridge
    arrow(ax, (0.495, 0.78), (0.495, 0.68))            # cli -> spice layer
    arrow(ax, (0.81, 0.78), (0.81, 0.68))              # flow -> runner
    arrow(ax, (0.36, 0.845), (0.32, 0.845))            # cli <-> host
    arrow(ax, (0.67, 0.845), (0.63, 0.845))            # flow <-> cli
    for x in (0.15, 0.37, 0.59, 0.83):
        arrow(ax, (x, 0.55), (x, 0.445))
    for x in (0.15, 0.37, 0.59, 0.83):
        arrow(ax, (x, 0.315), (x, 0.18))
    # cross links
    arrow(ax, (0.27, 0.38), (0.25, 0.38), style="<|-|>")
    arrow(ax, (0.49, 0.38), (0.47, 0.38), style="<|-|>")
    arrow(ax, (0.71, 0.38), (0.69, 0.38), style="<|-|>")
    # feedback loop: verify fail -> rollback
    ax.annotate("复验不通过 / 门禁失败 → 自动回滚到快照（checksum 校验）",
                xy=(0.83, 0.45), xytext=(0.40, 0.235), fontsize=8.5, color="#B3261E",
                arrowprops=dict(arrowstyle="->", color="#B3261E", linestyle="--", lw=1.2))
    fig.tight_layout()
    out = os.path.join(DOCS, "architecture.png")
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def flow_diagram():
    fig, ax = plt.subplots(figsize=(13.5, 5.2), dpi=150)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.5, 0.94, "C2 闭环流程 c2_optimize_apply（实测 2026-12-25）", ha="center", fontsize=15, weight="bold")
    steps = [
        ("snap", "快照", "sha256 清单", "0.07 s", C_AGENT),
        ("base", "基线仿真", "f0 19793.2 · Q 9.437\ngain_20k 0.884（0/3）", "0.68 s", C_ENG),
        ("opt", "优化（E96）", "R5 75k · R7 357 · R6 169k\n目标 0.00848", "41.4 s", C_ENG),
        ("apply", "审批 → 回写", "停 waiting_approval\nresume 后改 Value 并保存", "13.1 s", C_TOOL),
        ("verify", "复验（门禁）", "重新导网表+仿真\n偏差 0.00e+00 · 3/3", "9.1 s", C_TOOL),
        ("report", "报告", "基线→优化→复验对比表\nreports/*.md", "0.01 s", C_DATA),
    ]
    n = len(steps)
    w, h, gap = 0.135, 0.40, 0.032
    x0 = (1 - (n * w + (n - 1) * gap)) / 2
    y = 0.46
    for i, (sid, title, sub, t, fc) in enumerate(steps):
        x = x0 + i * (w + gap)
        box(ax, x, y, w, h, f"{sid}\n{title}", sub + f"\n{t}", fc, fs=9.5, subfs=7.8)
        if i < n - 1:
            arrow(ax, (x + w, y + h / 2), (x + w + gap, y + h / 2))
    # approval marker
    xa = x0 + 3 * (w + gap) + w / 2
    ax.text(xa, y + h + 0.075, "审批点 approve: true", ha="center", fontsize=9, color="#B3261E", weight="bold")
    # rollback dashed path below the boxes: verify -> down -> left -> up to snap
    x_v = x0 + 4 * (w + gap) + w / 2
    x_s = x0 + w / 2
    yb = 0.30
    ax.plot([x_v, x_v], [y - 0.008, yb], color="#B3261E", linestyle="--", lw=1.4)
    ax.plot([x_v, x_s], [yb, yb], color="#B3261E", linestyle="--", lw=1.4)
    arrow(ax, (x_s, yb), (x_s, y - 0.008), color="#B3261E", ls="--", lw=1.4)
    ax.text((x_s + x_v) / 2, 0.20, "门禁失败 / 异常 → on_fail: rollback → 恢复快照（checksum_match=true）",
            ha="center", fontsize=9, color="#B3261E")
    fig.tight_layout()
    out = os.path.join(DOCS, "flow.png")
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


if __name__ == "__main__":
    print("architecture ->", architecture())
    print("flow ->", flow_diagram())
