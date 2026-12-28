# -*- coding: utf-8 -*-
"""Dark-themed charts for the technical report (matplotlib, Agg backend)."""
from __future__ import annotations

import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .runner import parse_wrdata

BG = "#0e1626"
PANEL = "#111c30"
GRID = "#1e2f4d"
FG = "#cbd5e1"
MUTED = "#7c8aa5"
CYAN = "#22d3ee"
AMBER = "#fbbf24"
GREEN = "#34d399"
RED = "#f87171"
VIOLET = "#a78bfa"


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "figure.facecolor": BG, "axes.facecolor": PANEL, "savefig.facecolor": BG,
        "axes.edgecolor": GRID, "axes.labelcolor": FG, "text.color": FG,
        "xtick.color": MUTED, "ytick.color": MUTED, "grid.color": GRID,
        "grid.alpha": 0.6, "font.size": 9.5,
        "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
        "axes.unicode_minus": False,
    })
    return plt


def _fmt_freq(f: float) -> str:
    if f >= 1e6:
        return f"{f / 1e6:.3g} MHz"
    if f >= 1e3:
        return f"{f / 1e3:.3g} kHz"
    return f"{f:.3g} Hz"


def bode_chart(ac_csv: str, out_png: str, title: str = "AC 频响（Bode）",
               markers: Optional[Sequence[Tuple[float, str]]] = None,
               fmin: Optional[float] = None, fmax: Optional[float] = None) -> str:
    plt = _plt()
    f, vecs = parse_wrdata(ac_csv)
    y = vecs.get("v(out)")
    if y is None:
        y = next(iter(vecs.values()))
    mag = 20.0 * np.log10(np.maximum(np.abs(y), 1e-12))
    ph = np.degrees(np.unwrap(np.angle(y)))
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.2, 5.4), sharex=True,
                                   gridspec_kw={"height_ratios": [1.6, 1]})
    ax1.semilogx(f, mag, color=CYAN, lw=2.0, label="|V(out)| dB")
    ax1.set_ylabel("增益 (dB)")
    ax1.grid(True, which="both")
    top = float(np.nanmax(mag))
    bot = float(np.nanmin(mag))
    ax1.set_ylim(top=top + max(3.0, 0.14 * (top - bot)))
    ax1.set_title(title, color=FG, fontsize=11.5, loc="left")
    ax2.semilogx(f, ph, color=VIOLET, lw=1.6, label="相位")
    ax2.set_ylabel("相位 (°)")
    ax2.set_xlabel("频率 (Hz)")
    ax2.grid(True, which="both")
    for ax in (ax1, ax2):
        if fmin:
            ax.set_xlim(left=float(fmin))
        if fmax:
            ax.set_xlim(right=float(fmax))
    for freq, label in (markers or []):
        for ax in (ax1, ax2):
            ax.axvline(freq, color=AMBER, ls="--", lw=1.0, alpha=0.85)
        val = float(np.interp(math.log10(freq), np.log10(f), mag))
        ax1.annotate(f"{label}\n{_fmt_freq(freq)} · {val:.2f} dB", xy=(freq, val),
                     xytext=(8, 6), textcoords="offset points", color=AMBER, fontsize=8,
                     va="bottom", arrowprops=dict(arrowstyle="-", color=AMBER, lw=0.8))
    fig.tight_layout()
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def tran_chart(tran_csv: str, out_png: str, title: str = "瞬态响应",
               window: Optional[Sequence[float]] = None) -> str:
    plt = _plt()
    t, vecs = parse_wrdata(tran_csv)
    y = vecs.get("v(out)")
    if y is None:
        y = next(iter(vecs.values()))
    fig, ax = plt.subplots(figsize=(8.2, 3.4))
    ax.plot(t * 1e3, y, color=CYAN, lw=1.8, label="V(out)")
    if window:
        ax.axvspan(window[0] * 1e3, window[1] * 1e3, color=AMBER, alpha=0.08)
        ax.text(window[0] * 1e3, ax.get_ylim()[1] * 0.92 if ax.get_ylim()[1] else 0.9,
                " 测量窗口", color=AMBER, fontsize=8, va="top")
    ax.set_xlabel("时间 (ms)")
    ax.set_ylabel("电压 (V)")
    ax.set_title(title, color=FG, fontsize=11.5, loc="left")
    ax.grid(True)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def compare_chart(before: Dict[str, Any], after: Optional[Dict[str, Any]],
                  items: Sequence[Dict[str, Any]], out_png: str,
                  title: str = "优化前后对比（相对目标误差）") -> str:
    """items: [{key, label, target, unit}] -> grouped horizontal bars of % error vs target."""
    plt = _plt()
    rows = [it for it in items if isinstance(before.get(it["key"]), (int, float))]
    if not rows:
        rows = [{"key": k, "label": k, "target": None, "unit": ""}
                for k, v in before.items() if isinstance(v, (int, float))][:4]
    labels = [it["label"] for it in rows]
    n = len(rows)
    y = np.arange(n)
    h = 0.36

    def err(v, it):
        if v is None or not isinstance(v, (int, float)):
            return 0.0
        tv = it.get("target")
        if not tv:
            return 0.0
        mode = it.get("mode")
        if mode == "min":
            return 0.0 if v >= tv else (v - tv) / abs(tv) * 100.0
        if mode == "max":
            return 0.0 if v <= tv else (v - tv) / abs(tv) * 100.0
        if mode == "absmax":
            return 0.0 if abs(v) <= tv else (abs(v) - tv) / abs(tv) * 100.0
        return (v - tv) / abs(tv) * 100.0

    eb = [err(before.get(it["key"]), it) for it in rows]
    ea = [err((after or {}).get(it["key"]), it) for it in rows] if after else None
    fig, ax = plt.subplots(figsize=(8.2, 0.9 + 0.62 * n))
    ax.axvline(0, color=GRID, lw=1.2)
    ax.barh(y + (h / 2 if after else 0), eb, height=h, color=AMBER, alpha=0.9, label="优化前")
    if after:
        ax.barh(y - h / 2, ea, height=h, color=CYAN, alpha=0.95, label="优化后")
    for i, it in enumerate(rows):
        b = before.get(it["key"])
        if isinstance(b, (int, float)):
            ax.text(eb[i] + (1.2 if eb[i] >= 0 else -1.2), y[i] + (h / 2 if after else 0),
                    f"{b:.4g}{it.get('unit', '')}", va="center",
                    ha="left" if eb[i] >= 0 else "right", color=AMBER, fontsize=7.6)
        if after:
            a = after.get(it["key"])
            if isinstance(a, (int, float)):
                ax.text(ea[i] + (1.2 if ea[i] >= 0 else -1.2), y[i] - h / 2,
                        f"{a:.4g}{it.get('unit', '')}", va="center",
                        ha="left" if ea[i] >= 0 else "right", color=CYAN, fontsize=7.6)
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    lim = max(5.0, max([abs(x) for x in eb + (ea or [])] + [0]) * 1.55)
    ax.set_xlim(-lim, lim)
    ax.set_xlabel("相对目标误差 (%)")
    ax.set_title(title, color=FG, fontsize=11.5, loc="left")
    ax.grid(True, axis="x")
    ax.legend(loc="lower right", facecolor=PANEL, edgecolor=GRID, labelcolor=FG, fontsize=8)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def trace_chart(trace: Sequence[Dict[str, Any]], out_png: str, title: str = "优化迭代轨迹") -> str:
    plt = _plt()
    pts = [(i, float(r.get("score", r.get("objective", 0) or 0))) for i, r in enumerate(trace or [])]
    fig, ax = plt.subplots(figsize=(8.2, 3.2))
    if pts:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=CYAN, lw=1.8, marker="o", ms=3.5, mfc=PANEL, mec=CYAN, label="目标函数")
        best_i = min(range(len(ys)), key=lambda i: ys[i])
        ax.scatter([xs[best_i]], [ys[best_i]], color=GREEN, s=46, zorder=5, label="当前最优")
        ax.annotate(f"best {ys[best_i]:.4g}", xy=(xs[best_i], ys[best_i]), xytext=(8, 10),
                    textcoords="offset points", color=GREEN, fontsize=8)
    ax.set_xlabel("迭代 / 采样序号")
    ax.set_ylabel("目标函数值（越小越好）")
    ax.set_title(title, color=FG, fontsize=11.5, loc="left")
    ax.grid(True)
    ax.legend(loc="upper right", facecolor=PANEL, edgecolor=GRID, labelcolor=FG, fontsize=8)
    fig.tight_layout()
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png


def mc_hist_chart(values: Iterable[float], out_png: str, title: str,
                  lo: Optional[float] = None, hi: Optional[float] = None,
                  xlabel: str = "") -> str:
    plt = _plt()
    vals = [float(v) for v in values]
    fig, ax = plt.subplots(figsize=(8.2, 3.0))
    ax.hist(vals, bins=min(20, max(5, len(vals) // 3)), color=CYAN, alpha=0.75, edgecolor=BG)
    if lo is not None:
        ax.axvline(lo, color=AMBER, ls="--", lw=1.2)
    if hi is not None:
        ax.axvline(hi, color=AMBER, ls="--", lw=1.2)
    ax.set_xlabel(xlabel or "指标值")
    ax.set_ylabel("样本数")
    ax.set_title(title, color=FG, fontsize=11.5, loc="left")
    ax.grid(True, axis="y")
    fig.tight_layout()
    fig.savefig(out_png, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_png
