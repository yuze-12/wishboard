# -*- coding: utf-8 -*-
"""Technical report rendering (Markdown + a small Markdown -> HTML converter for the web UI)."""
from __future__ import annotations

import csv
import html
import os
import re
from typing import Any, Dict, List, Optional


def parse_bom(csv_path: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    if not os.path.isfile(csv_path):
        return rows
    with open(csv_path, encoding="utf-8", errors="replace", newline="") as f:
        text = f.read()
    # LCEDA BOM export may be UTF-16 or UTF-8 with BOM
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    if "\t" not in text and ";" in text:
        delim = ";"
    else:
        delim = "\t"
    rd = csv.reader(text.splitlines(), delimiter=delim)
    all_rows = [r for r in rd if any(c.strip() for c in r)]
    if not all_rows:
        return rows
    head = [c.strip() for c in all_rows[0]]
    for r in all_rows[1:]:
        if len(r) < 2 or not r[0].strip():
            continue
        rows.append({head[i]: (r[i].strip() if i < len(r) else "") for i in range(len(head))})
    return rows


def fmt_metric(key: str, v: Any) -> str:
    if v is None or not isinstance(v, (int, float)):
        return "—"
    k = key.lower()
    if any(t in k for t in ("f0", "fc_3db", "bw3db", "freq")):
        if abs(v) >= 1e6:
            return f"{v / 1e6:.4g} MHz"
        if abs(v) >= 1e3:
            return f"{v / 1e3:.4g} kHz"
        return f"{v:.4g} Hz"
    if "clip" in k:
        return f"{v:.4f}"
    if "q" == k:
        return f"{v:.3f}"
    if any(t in k for t in ("gain", "vout_pp", "vout_offset", "vout_max", "vout_min", "offset")):
        return f"{v:.4f}"
    return f"{v:.4g}"


def target_items(case: str, params: Dict[str, float]) -> List[Dict[str, Any]]:
    """Rows of the key-metrics table: label, target text, key, pass rule."""
    p = params or {}
    if case == "c1_ne5532_amp":
        g = p.get("gain", 4.0)
        return [
            {"key": "gain_1k", "label": "1 kHz 增益", "target": f"{g:.3g} V/V（±5%）", "target_val": g, "tol": 0.05},
            {"key": "bw3db", "label": "−3 dB 带宽", "target": f"≥ {p.get('bw_min', 200e3) / 1e3:.4g} kHz", "target_val": p.get("bw_min", 200e3), "mode": "min"},
            {"key": "vout_pp", "label": "输出峰峰值", "target": f"{p.get('vout_pp', 8.0):.4g} V（±5%）", "target_val": p.get("vout_pp", 8.0), "tol": 0.05},
            {"key": "vout_offset", "label": "输出直流失调", "target": f"绝对值 ≤ {p.get('offset_max', 0.05) * 1e3:.4g} mV", "target_val": p.get("offset_max", 0.05), "mode": "absmax"},
            {"key": "vout_clip", "label": "削顶比例", "target": "≤ 0.001", "target_val": 0.001, "mode": "max"},
        ]
    if case == "c2_bpf_20k":
        return [
            {"key": "f0", "label": "中心频率 f0", "target": f"{p.get('f0', 20000):.6g} Hz（±1%）", "target_val": p.get("f0", 20000), "tol": 0.01},
            {"key": "q", "label": "品质因数 Q", "target": f"{p.get('q', 10):.4g}（±5%）", "target_val": p.get("q", 10), "tol": 0.05},
            {"key": "gain_20k", "label": "中心增益", "target": f"{p.get('gain', 1.0):.4g} V/V（±2%）", "target_val": p.get("gain", 1.0), "tol": 0.02},
        ]
    if case == "c3_sk_lpf_1k":
        return [
            {"key": "fc_3db", "label": "−3 dB 截止频率", "target": f"{p.get('fc', 648.4):.6g} Hz（±5%）", "target_val": p.get("fc", 648.4), "tol": 0.05},
            {"key": "gain_100", "label": "通带增益（100 Hz）", "target": f"{p.get('gain', 1.0):.4g} V/V（±5%）", "target_val": p.get("gain", 1.0), "tol": 0.05},
        ]
    return []


def row_passed(item: Dict[str, Any], v: Any) -> Optional[bool]:
    if v is None or not isinstance(v, (int, float)):
        return None
    tv = item.get("target_val")
    mode = item.get("mode")
    if mode == "min":
        return v >= tv
    if mode == "max":
        return v <= tv
    if mode == "absmax":
        return abs(v) <= tv
    tol = item.get("tol", 0.05)
    return abs(v - tv) <= abs(tv) * tol + 1e-15


def _icon(ok: Optional[bool]) -> str:
    if ok is None:
        return "—"
    return "✅ 通过" if ok else "❌ 未过"


def render(info: Dict[str, Any]) -> str:
    L: List[str] = []
    title = info.get("title") or "电路设计技术报告"
    L += [f"# 技术报告：{title}", ""]
    L += [f"> **需求原文**：{info.get('requirement', '')}", ">"]
    meta = [f"运行 `{info.get('run_id', '')}`", f"时间 {info.get('generated', '')}",
            f"案例 `{info.get('case', '')}`"]
    if info.get("source") == "design":
        meta.append(f"方案设计：{info.get('model') or 'LLM'}（AI 自由设计）")
    elif info.get("source") == "template_cache":
        meta.append("方案来源：模板缓存（复用已确认设计）")
    elif info.get("model"):
        meta.append(f"指标提炼：{info['model']}" + ("（LLM）" if info.get("source") == "llm" else "（规则解析）"))
    else:
        meta.append("指标提炼：规则解析")
    L += ["> " + " ｜ ".join(meta), ""]

    # 1. key metrics
    L += ["## 1. 技术指标（AI 提炼 → 实测）", ""]
    items = info.get("items") or []
    base = info.get("base_metrics") or {}
    after = info.get("after_metrics") or {}
    has_after = bool(after) and bool(info.get("optimized"))
    if not items and base:
        L += ["| 指标 | 实测 |", "|---|---|"]
        for k, v in base.items():
            L.append(f"| `{k}` | {fmt_metric(k, v)} |")
    else:
        head = "| 指标 | 目标 | 基线实测 | " + ("优化后实测 | " if has_after else "") + "判定 |"
        sep = "|---|---|---|" + ("---|" if has_after else "") + "---|"
        L += [head, sep]
        for it in items:
            k = it["key"]
            b = base.get(k)
            okb = row_passed(it, b)
            if has_after:
                a = after.get(k)
                oka = row_passed(it, a)
                L.append(f"| {it['label']}（`{k}`） | {it['target']} | {fmt_metric(k, b)} | {fmt_metric(k, a)} | {_icon(oka)} |")
            else:
                L.append(f"| {it['label']}（`{k}`） | {it['target']} | {fmt_metric(k, b)} | {_icon(okb)} |")
    L.append("")
    cons = info.get("constraints") or []
    if cons:
        L.append(f"**约束门禁**（`spec.json`，{sum(1 for c in cons if c.get('passed'))}/{len(cons)} 通过）：")
        for c in cons:
            L.append(f"- {'✅' if c.get('passed') else '❌'} `{c.get('expr')}`")
        L.append("")

    # 2. scheme
    L += ["## 2. 电路方案", "", info.get("description") or "", ""]
    if info.get("topology"):
        L += [f"- **拓扑**：{info['topology']}", ""]

    # 3. sim & optimization
    L += ["## 3. 仿真与优化", ""]
    bpass = info.get("base_passed")
    L.append(f"- **基线仿真**：{'全部约束通过' if bpass else '未全部通过'}"
             + (f"（{sum(1 for c in info.get('base_constraints', []) if c.get('passed'))}/{len(info.get('base_constraints', []))}）" if info.get("base_constraints") else ""))
    opt = info.get("opt")
    if opt:
        bp = opt.get("best_params") or {}
        basep = opt.get("base_params") or {}
        pairs = []
        for k, v in bp.items():
            pairs.append(f"{k} {basep.get(k, '?')} → **{v:g}**")
        L.append(f"- **优化迭代**：{'；'.join(pairs)}（E96 标准值）；目标函数 {opt.get('objective', 0):.4g}"
                 + (f"（连续最优 {((opt.get('continuous_best') or {}).get('objective', 0)):.4g}）" if opt.get("continuous_best") else "")
                 + f"；评估 {opt.get('evaluations', '?')} 次，耗时 {opt.get('seconds', 0):.1f} s")
        L.append(f"- **优化后**：{'全部约束通过' if opt.get('spec_passed') else '仍有约束未过'}（{sum(1 for c in opt.get('spec_constraints', []) if c.get('passed'))}/{len(opt.get('spec_constraints', []))}）")
    else:
        if info.get("source") == "design":
            L.append("- **优化**：AI 自由设计已直接满足约束（未启用优化器）")
        else:
            L.append("- **优化**：该模板无需调参（基线即达标）或未启用优化")
    L.append("")
    charts = info.get("charts") or {}
    for key, cap in (("bode", "AC 频响（Bode）"), ("bode_after", "优化后 AC 频响"), ("tran", "瞬态响应"),
                     ("compare", "优化前后对比（相对目标误差）"), ("trace", "优化迭代轨迹")):
        if charts.get(key):
            L += [f"![{cap}]({charts[key]})", ""]
    if info.get("base_run_dir"):
        L += [f"> 仿真原始数据：`{info['base_run_dir']}`（netlist.cir、ngspice.log、ac.csv、tran.csv）", ""]

    # 4. schematic
    if info.get("schematic"):
        L += ["## 4. 原理图", "", f"![原理图]({info['schematic']})", ""]

    # 5. BOM
    bom = info.get("bom") or []
    if bom:
        L += ["## 5. BOM（物料清单）", "",
              "| 序号 | 数量 | 位号 | 值 | 封装 | 制造商型号 | 立创编号 |", "|---|---|---|---|---|---|---|"]
        for r in bom:
            L.append(f"| {r.get('No.', '')} | {r.get('Quantity', '')} | {r.get('Designator', '')} | "
                     f"{r.get('Value', '') or r.get('Comment', '')} | {r.get('Footprint', '')} | "
                     f"{r.get('Manufacturer Part', '')} | {r.get('Supplier Part', '')} |")
        if info.get("bom_note"):
            L += ["", f"> {info['bom_note']}"]
        L.append("")

    # 5b. M7 cost estimate (only when a free-form design stage produced one)
    est = info.get("estimate") or {}
    if est.get("bom_cost_rmb") is not None:
        s = (f"> 成本估算：BOM 约 **{float(est.get('bom_cost_rmb') or 0):.2f} 元**"
             f"（{est.get('bom_cost_note') or '估算'}）；器件面积约 {est.get('area_mm2', '?')} mm²")
        if est.get("max_resistor_power_w"):
            s += (f"；电阻最坏功耗约 {float(est['max_resistor_power_w']) * 1000:.0f} mW"
                  f"（{est.get('max_resistor_power_ref') or '?'}，已按 50% 降额核对）")
        L += [s, ""]

    # 6. cautions
    cautions = info.get("cautions") or []
    if cautions:
        L += ["## 6. 实物阶段注意事项", ""]
        L += [f"- {c}" for c in cautions]
        L.append("")

    # 7. verify + pcb (after approval)
    ver = info.get("verify")
    if ver:
        changed = ver.get("changed") or []
        changed_txt = ", ".join(f"{c.get('ref')} {c.get('before')} → {c.get('after')}" for c in changed) or "（无需回写）"
        L += ["## 7. 回写与复验", "",
              f"- 回写原理图：{changed_txt}",
              f"- 复验（重新导出网表 + 仿真）：{'全部通过' if ver.get('passed') else '未全部通过'}；"
              f"与优化预测最大偏差 **{ver.get('max_deviation', 0):.2e}**（容差 {ver.get('tolerance', 0.01):.2f}）", ""]
    pcb = info.get("pcb")
    if pcb and not pcb.get("skipped"):
        board = pcb.get("board") or {}
        L += ["## 8. PCB 与制造文件", "",
              f"- 板框：{float(board.get('width_mm') or 0):.1f} × {float(board.get('height_mm') or 0):.1f} mm；器件 {pcb.get('components')} 个",
              f"- 自动布线：{pcb.get('autoroute')}，{pcb.get('route_ms')} ms，{pcb.get('writeback')}",
              f"- DRC：{'通过' if pcb.get('drc_passed') else '未通过'}（违规 {pcb.get('drc_total')}）",
              ]
        if pcb.get("error"):
            L.append(f"- 失败原因：{pcb.get('error')}")
        if pcb.get("power_nets"):
            obs = pcb.get("power_widths") or {}
            obs_txt = "、".join(f"{k} {float(v):g} mil" for k, v in obs.items()) or "（未统计）"
            plan = pcb.get("power_width_plan") or {}
            cur = pcb.get("power_currents") or {}
            if plan:
                tgt = "、".join(f"{k} {float(v):g} mil" + (f"（估 {float(cur[k]) * 1000:.0f} mA）"
                                                          if k in cur else "") for k, v in plan.items())
            else:
                tgt = f"{pcb.get('power_width_mil')} mil"
            L.append(f"- 电源网络加粗：{'、'.join(pcb['power_nets'])} 目标 {tgt}"
                     f"（实测线宽：{obs_txt}）")
        pour = pcb.get("pour")
        if pour:
            st = pour.get("stats") or {}
            if pour.get("skipped"):
                L.append(f"- 铺铜：跳过（{pour.get('reason', '')}）")
            elif pour.get("error"):
                L.append(f"- 铺铜：失败（{pour.get('error')}）")
            else:
                L.append(f"- 铺铜：GND 铺铜 {st.get('pour_area_mm2', 0)} mm²（覆盖率 {float(st.get('coverage') or 0) * 100:.0f}%），"
                         f"缝合过孔 {len(pour.get('created_vias') or [])} 个，"
                         f"DRC {'通过' if pour.get('drc_passed') else '未通过'}"
                         + ("（已回滚）" if pour.get("rolled_back") else ""))
        L += [f"- 制造包：`{pcb.get('fab_zip') or ''}`"]
        man = pcb.get("fab_manifest") or []
        if man:
            L += ["", "| 文件 | 说明 | 大小 |", "|---|---|---|"]
            for it in man:
                L.append(f"| `{it.get('rel')}` | {it.get('label')} | {_human_size(it.get('bytes'))} |")
            L += ["", f"> 打板：把 `gerber/` 下的 Gerber zip 直接上传嘉立创下单；`BOM.xlsx` 与 `positions.csv` 用于 SMT 贴片。"]
        if pcb.get("board_png"):
            L += ["", f"![PCB 板图]({pcb['board_png']})", ""]
        if not man:
            for f in pcb.get("files") or []:
                L.append(f"  - `{f}`")
        L.append("")

    # 9. pre-order DFM self check
    dfm = info.get("dfm")
    if dfm:
        s = dfm.get("summary") or {}
        icon = {"pass": "✅", "warn": "⚠️", "fail": "❌", "info": "ℹ️"}
        L += ["## 9. 下单前自检（DFM）", "",
              f"- 结果：**通过 {s.get('pass', 0)} 项 · 提醒 {s.get('warn', 0)} 项 · 阻断 {s.get('fail', 0)} 项**"
              f"（说明 {s.get('info', 0)} 项；规则：{dfm.get('rules', {}).get('process', '')}）",
              f"- 自检明细：`fab/dfm_report.md` / `fab/dfm_report.json`", "",
              "| 类别 | 检查项 | 结果 | 说明 |", "|---|---|---|---|"]
        for c in dfm.get("checks") or []:
            L.append(f"| {c.get('category', '')} | {c.get('label', '')} | {icon.get(c.get('status'), '')} {c.get('status', '')} | {c.get('detail', '')} |")
        L.append("")

    # conclusion
    L += ["## 结论与下一步", ""]
    after_pass = info.get("after_passed")
    if has_after:
        final_ok = bool(after_pass)
    else:
        final_ok = bool(bpass)
    pcb_done = bool(pcb) and not pcb.get("skipped")
    if pcb_done:
        L.append(f"- 结论：**{'全部指标达标' if final_ok else '仍有指标未达标'}**；已完成回写、复验、PCB 出板与制造包归档（Gerber / BOM / 贴片坐标 / 网表 / 原理图 / 报告）。")
        if dfm:
            s = dfm.get("summary") or {}
            if s.get("fail"):
                L.append(f"- 下单前自检：**有 {s['fail']} 项阻断**，请先按第 9 节修正再下单。")
            elif s.get("warn"):
                L.append(f"- 下单前自检：无阻断项，{s.get('warn')} 项提醒建议复核（见第 9 节）。")
            else:
                L.append("- 下单前自检：全部通过，可直接上传 Gerber 下单。")
    elif ver:
        L.append(f"- 结论：**{'全部指标达标' if final_ok else '仍有指标未达标'}**；已完成回写与复验。"
                 + ("该案例尚未定义 PCB 布局，未出板。" if pcb and pcb.get("skipped") else ""))
    elif final_ok:
        L.append("- 结论：**全部指标达标**。请核对上方数据与图表；确认后回写原理图并进入 PCB 设计。")
    else:
        L.append("- 结论：**仍有指标未达标**（见上表 ❌ 项）。可调整指标或修改电路后重新运行。")
    L += ["- 下一步：确认报告 → 回写原理图 → 复验 → PCB 布局/自动布线/DRC → 导出制造包（Gerber/BOM/坐标/网表/原理图/报告）。", ""]
    return "\n".join(L) + "\n"


def _human_size(n) -> str:
    try:
        n = int(n or 0)
    except Exception:  # noqa: BLE001
        return ""
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.2f} MB"


# --------------------------------------------------------------------------- markdown -> html
def _inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", lambda m: f'<img alt="{m.group(1)}" src="{m.group(2)}">', s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{m.group(2)}" target="_blank">{m.group(1)}</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def md_to_html(md: str, asset_prefix: str = "") -> str:
    if asset_prefix:
        md = md.replace("](assets/", f"]({asset_prefix}assets/")
    lines = md.splitlines()
    out: List[str] = []
    i = 0
    in_code = False
    code: List[str] = []
    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("```"):
            if in_code:
                out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
                code, in_code = [], False
            else:
                in_code = True
            i += 1
            continue
        if in_code:
            code.append(ln)
            i += 1
            continue
        s = ln.strip()
        if not s:
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in s.strip("|").split("|")]
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append('<table><thead><tr>' + "".join(f"<th>{_inline(c)}</th>" for c in header) + "</tr></thead><tbody>")
            for r in rows:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table>")
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if s.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append("<blockquote>" + "<br>".join(_inline(q) for q in quote if q) + "</blockquote>")
            continue
        if re.match(r"^\s*[-*]\s+", ln):
            out.append("<ul>")
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                out.append("<li>" + _inline(re.sub(r"^\s*[-*]\s+", "", lines[i])) + "</li>")
                i += 1
            out.append("</ul>")
            continue
        out.append("<p>" + _inline(s) + "</p>")
        i += 1
    if in_code:
        out.append("<pre><code>" + html.escape("\n".join(code)) + "</code></pre>")
    return "\n".join(out)
