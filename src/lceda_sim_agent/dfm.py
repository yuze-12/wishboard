# -*- coding: utf-8 -*-
"""Pre-order DFM / manufacturability self-check (M1 + M3).

Deterministic rules only (no LLM):
  - manufacturing files: Gerber layer completeness, drill files, non-empty sizes
  - BOM (xlsx): every row has designator / footprint / LCSC supplier part
  - pick & place (positions.csv, UTF-16 tab separated): refs match BOM, coords numeric
  - netlist.net: component blocks match BOM designator count
  - geometry (from js/pcb_inspect.js): board size, trace width, via hole/ring, hole size,
    copper-to-edge clearance, component rotation (0/90/180/270), copper pour presence,
    mounting holes, silkscreen check availability
  - DRC verdict from the PCB step

Thresholds default to JLC 1-2 layer standard process (IPC-2221/2222 baseline) and can be
overridden via rules dict.  Output: fab/dfm_report.json, fab/dfm_report.md, run_dir/dfm_report.json.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from .util import dump_json

MIL2MM = 0.0254

DEFAULT_RULES: Dict[str, Any] = {
    "process": "JLC 1-2 layer standard (IPC-2221/2222 baseline)",
    "board_min_mm": [10.0, 10.0],
    "min_trace_mm": 0.15,          # 6 mil
    "min_clearance_mm": 0.15,
    "min_via_hole_mm": 0.30,
    "min_via_ring_mm": 0.10,
    "min_hole_mm": 0.30,
    "min_edge_clearance_mm": 0.30,
    "require_copper_pour": False,
    "expected_copper_layers": 2,
    "silk_tol_mm": 0.02,           # overlap tolerance for the Gerber silkscreen-vs-mask-opening check
    "silk_overlap_fail": False,    # True -> silkscreen-over-pad blocks the order (fail); default warn
}

_XL_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


# --------------------------------------------------------------------------- file parsers
def read_xlsx_rows(path: str) -> List[Dict[str, str]]:
    """Minimal xlsx reader (sharedStrings + first worksheet) -> list of row dicts keyed by header."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        shared: List[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(_XL_NS + "si"):
                shared.append("".join(t.text or "" for t in si.iter(_XL_NS + "t")))
        sheet = next((n for n in names if n.startswith("xl/worksheets/sheet")), None)
        if not sheet:
            return []
        root = ET.fromstring(z.read(sheet))
        grid: List[Dict[str, str]] = []
        for row in root.iter(_XL_NS + "row"):
            vals: Dict[str, str] = {}
            for c in row.findall(_XL_NS + "c"):
                ref = c.get("r") or ""
                m = re.match(r"([A-Z]+)", ref)
                if not m:
                    continue
                col = m.group(1)
                t = c.get("t")
                v = c.find(_XL_NS + "v")
                if t == "s" and v is not None and v.text is not None:
                    try:
                        val = shared[int(v.text)]
                    except Exception:  # noqa: BLE001
                        val = ""
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(_XL_NS + "t"))
                else:
                    val = v.text if (v is not None and v.text is not None) else ""
                vals[col] = val.strip()
            if any(vals.values()):
                grid.append(vals)
        if not grid:
            return []
        header_cells = grid[0]
        header = {col: name for col, name in header_cells.items()}
        out: List[Dict[str, str]] = []
        for row in grid[1:]:
            rec = {header.get(col, col): val for col, val in row.items()}
            if any(rec.values()):
                out.append(rec)
        return out


def read_positions(path: str) -> List[Dict[str, str]]:
    """Read LCEDA positions.csv (UTF-16 LE, tab separated, quoted fields)."""
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-16", "utf-8-sig", "utf-8", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except Exception:  # noqa: BLE001
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    text = text.lstrip("\ufeff")
    rows = list(csv.reader(io.StringIO(text), delimiter="\t", quotechar='"'))
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    out: List[Dict[str, str]] = []
    for r in rows[1:]:
        if not any(str(x).strip() for x in r):
            continue
        out.append({header[i]: (r[i].strip() if i < len(r) else "") for i in range(len(header))})
    return out


def gerber_entries(zip_path: str) -> Dict[str, int]:
    """Map upper-case extension -> uncompressed size for a Gerber zip."""
    out: Dict[str, int] = {}
    with zipfile.ZipFile(zip_path) as z:
        for i in z.infolist():
            if i.is_dir():
                continue
            ext = os.path.splitext(i.filename)[1].upper().lstrip(".")
            out[ext] = out.get(ext, 0) + i.file_size
    return out


def _split_refs(s: str) -> List[str]:
    return [x.strip() for x in re.split(r"[,;\s]+", s or "") if x.strip()]


def _fmt_mm(v: float) -> str:
    return f"{v:.2f} mm"


# --------------------------------------------------------------------------- geometry helpers
def _pad_bbox(p: Dict[str, Any]) -> Tuple[float, float, float, float]:
    w, h = float(p.get("w") or 0), float(p.get("h") or 0)
    rot = float(p.get("rotation") or 0) % 180
    if abs(rot - 90) < 1:
        w, h = h, w
    x, y = float(p.get("x") or 0), float(p.get("y") or 0)
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _dist_to_rect_edges(x0: float, y0: float, x1: float, y1: float,
                        bx0: float, by0: float, bx1: float, by1: float) -> float:
    """Minimum distance from a rect to the board outline (negative = outside/overlapping edge)."""
    return min(x0 - bx0, bx1 - x1, y0 - by0, by1 - y1)


def _geom_checks(insp: Dict[str, Any], rules: Dict[str, Any], add) -> None:
    board = insp.get("board") or {}
    bw, bh = float(board.get("width_mm") or 0), float(board.get("height_mm") or 0)
    min_bw, min_bh = (rules.get("board_min_mm") or [10.0, 10.0])[:2]
    if not board:
        add("board_outline", "板框", "fail", "PCB 未找到板框（Board Outline 层无闭合轮廓）", "几何/工艺")
        return
    if bw >= min_bw and bh >= min_bh:
        add("board_size", "板框尺寸", "pass", f"{bw:.1f} × {bh:.1f} mm（工艺下限 {min_bw:g}×{min_bh:g} mm）", "几何/工艺")
    else:
        add("board_size", "板框尺寸", "fail", f"{bw:.1f} × {bh:.1f} mm 小于工艺下限 {min_bw:g}×{min_bh:g} mm", "几何/工艺")

    bx0, by0, bx1, by1 = (float(board.get("x0") or 0), float(board.get("y0") or 0),
                          float(board.get("x1") or 0), float(board.get("y1") or 0))
    pads = insp.get("pads") or []
    vias = insp.get("vias") or []
    lines = insp.get("lines") or []
    comps = insp.get("components") or []

    # trace width
    widths = [float(l.get("width") or 0) * MIL2MM for l in lines if float(l.get("width") or 0) > 0]
    if widths:
        mw = min(widths)
        if mw >= rules["min_trace_mm"] - 1e-6:
            add("min_trace", "最小线宽", "pass", f"{_fmt_mm(mw)}（{len(widths)} 段走线，工艺下限 {rules['min_trace_mm']:g} mm）", "几何/工艺")
        else:
            add("min_trace", "最小线宽", "fail", f"{_fmt_mm(mw)} 小于工艺下限 {rules['min_trace_mm']:g} mm（{sum(1 for w in widths if w < rules['min_trace_mm'])} 段）", "几何/工艺")
    else:
        add("min_trace", "最小线宽", "warn", "未读取到铜走线（可能未布线或 API 未返回）", "几何/工艺")

    # via hole / ring
    if vias:
        min_hole = min(float(v.get("hole") or 0) * MIL2MM for v in vias)
        min_diam = min(float(v.get("diameter") or 0) * MIL2MM for v in vias)
        min_ring = min((float(v.get("diameter") or 0) - float(v.get("hole") or 0)) / 2.0 * MIL2MM for v in vias)
        st = "pass"
        det = f"{len(vias)} 个过孔：最小孔径 {_fmt_mm(min_hole)}、最小外径 {_fmt_mm(min_diam)}、最小环宽 {_fmt_mm(min_ring)}"
        if min_hole < rules["min_via_hole_mm"] - 1e-6 or min_ring < rules["min_via_ring_mm"] - 1e-6:
            st = "fail"
            det += f"（下限：孔径 {rules['min_via_hole_mm']:g} mm、环宽 {rules['min_via_ring_mm']:g} mm）"
        add("via_size", "过孔孔径 / 环宽", st, det, "几何/工艺")
    else:
        add("via_size", "过孔孔径 / 环宽", "info", "本板无过孔（单层走线或全部直连）", "几何/工艺")

    # pad holes (THT)
    hole_pads = [p for p in pads if p.get("hole")]
    if hole_pads:
        min_ph = min(float(p["hole"]) * MIL2MM for p in hole_pads)
        st = "pass" if min_ph >= rules["min_hole_mm"] - 1e-6 else "fail"
        add("pad_hole", "插件焊盘孔径", st, f"最小孔径 {_fmt_mm(min_ph)}（{len(hole_pads)} 个插件焊盘）", "几何/工艺")

    # copper to board edge
    min_edge = None
    edge_item = ""
    for p in pads:
        x0, y0, x1, y1 = _pad_bbox(p)
        d = _dist_to_rect_edges(x0, y0, x1, y1, bx0, by0, bx1, by1) * MIL2MM
        if min_edge is None or d < min_edge:
            min_edge, edge_item = d, f"{p.get('ref') or '?'} 焊盘 {p.get('num')}"
    for v in vias:
        r = float(v.get("diameter") or 0) / 2.0
        d = min(float(v["x"]) - r - bx0, bx1 - float(v["x"]) - r,
                float(v["y"]) - r - by0, by1 - float(v["y"]) - r) * MIL2MM
        if min_edge is None or d < min_edge:
            min_edge, edge_item = d, f"过孔({v.get('net')})"
    for l in lines:
        r = float(l.get("width") or 0) / 2.0
        lx0, lx1 = sorted([float(l["x1"]), float(l["x2"])])
        ly0, ly1 = sorted([float(l["y1"]), float(l["y2"])])
        d = _dist_to_rect_edges(lx0 - r, ly0 - r, lx1 + r, ly1 + r, bx0, by0, bx1, by1) * MIL2MM
        if min_edge is None or d < min_edge:
            min_edge, edge_item = d, f"走线({l.get('net')})"
    if min_edge is not None:
        st = "pass" if min_edge >= rules["min_edge_clearance_mm"] - 1e-6 else "fail"
        add("copper_edge", "铜皮/焊盘到板边距离", st,
            f"最小 {_fmt_mm(min_edge)}（{edge_item}；下限 {rules['min_edge_clearance_mm']:g} mm）", "几何/工艺")

    # component rotations (pick & place friendliness): allow 0/90/180/270 with float tolerance
    def _rot_bad(r: float) -> bool:
        m = float(r) % 90.0
        return min(m, 90.0 - m) > 0.5
    bad_rot = [c for c in comps if _rot_bad(c.get("rotation") or 0)]
    if bad_rot:
        add("rotation", "器件贴片角度", "warn",
            "非 0/90/180/270° 的器件：" + "、".join(f"{c.get('ref')}={c.get('rotation')}°" for c in bad_rot[:8]), "可装配性")
    elif comps:
        add("rotation", "器件贴片角度", "pass", f"{len(comps)} 个器件均为 0/90/180/270°（贴片友好）", "可装配性")

    # copper pour (pour regions + solid copper fills written by the M5 pour stage)
    pours = int(insp.get("pours") or 0) + int(insp.get("fills") or 0)
    if pours > 0:
        add("copper_pour", "GND 铺铜", "pass", f"检测到 {pours} 个铺铜/铜皮区域", "几何/工艺")
    else:
        st = "fail" if rules.get("require_copper_pour") else "warn"
        add("copper_pour", "GND 铺铜", st, "未铺铜：GND 目前靠走线连接，建议铺铜 + 热焊盘（降低回流阻抗 / 改善焊接）", "几何/工艺")

    # mounting holes (non-plated pad without net/ref)
    npth = [p for p in pads if p.get("hole") and not p.get("net") and not p.get("ref")]
    if npth:
        add("mounting_holes", "安装孔", "pass", f"检测到 {len(npth)} 个无网络金属化/非金属化孔", "可装配性")
    else:
        add("mounting_holes", "安装孔", "warn", "未检测到安装孔（如需螺丝固定，请在机械层/板框内添加）", "可装配性")

    # silkscreen: evaluated on the Gerber (GTO vs GTS) in `evaluate` (silkcheck.py); nothing here.


# --------------------------------------------------------------------------- main evaluator
def evaluate(fab_dir: str, case_id: str, pcb_res: Dict[str, Any], cases_dir: Optional[str] = None,
             rules: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rl = dict(DEFAULT_RULES)
    if rules:
        rl.update(rules)
    checks: List[Dict[str, Any]] = []

    def add(cid: str, label: str, status: str, detail: str, category: str) -> None:
        checks.append({"id": cid, "label": label, "status": status, "detail": detail, "category": category})

    fab_dir = fab_dir or ""
    files = pcb_res.get("files") or []

    # --- 1. DRC verdict
    if pcb_res.get("drc_passed") is True:
        add("drc", "DRC 电气规则检查", "pass", f"通过（违规 0）", "电气/DRC")
    elif pcb_res.get("drc_passed") is False:
        add("drc", "DRC 电气规则检查", "fail", f"未通过（违规 {pcb_res.get('drc_total')} 条）", "电气/DRC")
    else:
        add("drc", "DRC 电气规则检查", "warn", "未取得 DRC 结果", "电气/DRC")

    # --- 2. Gerber package
    gerber_rel = next((f for f in files if f.startswith("gerber/") and f.lower().endswith(".zip")), None)
    gerber_zip_path: Optional[str] = None
    if not gerber_rel:
        add("gerber", "Gerber 光绘文件", "fail", "制造包中缺少 gerber/*.zip", "制造文件")
    else:
        gp = os.path.join(fab_dir, gerber_rel)
        if not os.path.isfile(gp):
            add("gerber", "Gerber 光绘文件", "fail", f"找不到 {gerber_rel}", "制造文件")
        else:
            gerber_zip_path = gp
            try:
                ent = gerber_entries(gp)
                need = {"GTL": "顶层铜", "GBL": "底层铜", "GTS": "顶层阻焊", "GBS": "底层阻焊",
                        "GTO": "顶层丝印", "GKO": "板框"}
                missing = [f"{k}({v})" for k, v in need.items() if not ent.get(k)]
                drills = {k: v for k, v in ent.items() if k in ("DRL", "TXT", "XLN") and v > 0}
                if not drills:
                    missing.append("钻孔文件(.DRL/.TXT)")
                if missing:
                    add("gerber", "Gerber 光绘文件", "fail", f"缺少或为空：{'、'.join(missing)}（共 {len(ent)} 个条目）", "制造文件")
                else:
                    layers_txt = "、".join(sorted(k for k in ent if k not in ("JSON", "TXT")))
                    add("gerber", "Gerber 光绘文件", "pass",
                        f"层齐全（{layers_txt}；{len(drills)} 个钻孔文件，共 {len(ent)} 个条目）", "制造文件")
            except Exception as e:  # noqa: BLE001
                add("gerber", "Gerber 光绘文件", "fail", f"Gerber zip 解析失败：{e}", "制造文件")

    # --- 3. BOM xlsx
    bom_rows: List[Dict[str, str]] = []
    bom_path = os.path.join(fab_dir, "BOM.xlsx")
    if not os.path.isfile(bom_path):
        add("bom", "BOM 物料清单", "fail", "制造包中缺少 BOM.xlsx", "BOM/坐标")
    else:
        try:
            bom_rows = read_xlsx_rows(bom_path)
            if not bom_rows:
                add("bom", "BOM 物料清单", "fail", "BOM.xlsx 为空", "BOM/坐标")
            else:
                bad_ref = [r for r in bom_rows if not (r.get("Designator") or "").strip()]
                bad_fp = [r for r in bom_rows if not (r.get("Footprint") or "").strip()]
                bad_lcsc = [r for r in bom_rows if not (r.get("Supplier Part") or "").strip()]
                if bad_ref or bad_fp or bad_lcsc:
                    det = []
                    if bad_ref:
                        det.append(f"{len(bad_ref)} 行缺位号")
                    if bad_fp:
                        det.append(f"{len(bad_fp)} 行缺封装")
                    if bad_lcsc:
                        det.append(f"{len(bad_lcsc)} 行缺立创料号：" + "、".join((r.get("Designator") or "?") for r in bad_lcsc[:6]))
                    add("bom", "BOM 物料清单", "fail", "；".join(det) + f"（共 {len(bom_rows)} 行）", "BOM/坐标")
                else:
                    add("bom", "BOM 物料清单", "pass", f"{len(bom_rows)} 行，位号/封装/立创料号齐全", "BOM/坐标")
        except Exception as e:  # noqa: BLE001
            add("bom", "BOM 物料清单", "fail", f"BOM.xlsx 解析失败：{e}", "BOM/坐标")

    bom_refs: List[str] = []
    for r in bom_rows:
        bom_refs.extend(_split_refs(r.get("Designator") or ""))

    # --- 4. pick & place positions.csv
    pos_rows: List[Dict[str, str]] = []
    pos_path = os.path.join(fab_dir, "positions.csv")
    if not os.path.isfile(pos_path):
        add("pnp", "贴片坐标", "fail", "制造包中缺少 positions.csv", "BOM/坐标")
    else:
        try:
            pos_rows = read_positions(pos_path)
            if not pos_rows:
                add("pnp", "贴片坐标", "fail", "positions.csv 为空", "BOM/坐标")
            else:
                num_re = r"^-?\d+(\.\d+)?\s*(mm|mil)?$"
                bad = [r for r in pos_rows if not (r.get("Designator") or "").strip()
                       or not re.match(num_re, (r.get("Mid X") or "").strip(), re.I)
                       or not re.match(num_re, (r.get("Mid Y") or "").strip(), re.I)]
                if bad:
                    add("pnp", "贴片坐标", "fail", f"{len(bad)} 行缺位号或坐标非数值", "BOM/坐标")
                else:
                    add("pnp", "贴片坐标", "pass", f"{len(pos_rows)} 行，位号/坐标完整", "BOM/坐标")
        except Exception as e:  # noqa: BLE001
            add("pnp", "贴片坐标", "fail", f"positions.csv 解析失败：{e}", "BOM/坐标")

    # --- 5. BOM <-> positions consistency
    if bom_refs and pos_rows:
        pnp_refs = [r.get("Designator", "").strip() for r in pos_rows if (r.get("Designator") or "").strip()]
        missing_in_pnp = sorted(set(bom_refs) - set(pnp_refs))
        missing_in_bom = sorted(set(pnp_refs) - set(bom_refs))
        if missing_in_pnp or missing_in_bom:
            parts = []
            if missing_in_pnp:
                parts.append("BOM 有但坐标缺：" + "、".join(missing_in_pnp[:8]))
            if missing_in_bom:
                parts.append("坐标有但 BOM 缺：" + "、".join(missing_in_bom[:8]))
            add("bom_pnp_match", "BOM ↔ 贴片坐标位号一致", "fail", "；".join(parts), "BOM/坐标")
        else:
            add("bom_pnp_match", "BOM ↔ 贴片坐标位号一致", "pass", f"{len(bom_refs)} 个位号一一对应", "BOM/坐标")

    # --- 6. netlist consistency
    nl_path = os.path.join(fab_dir, "netlist.net")
    if not os.path.isfile(nl_path):
        add("netlist", "网表", "warn", "制造包中缺少 netlist.net（不影响下单，但缺少设计记录）", "制造文件")
    else:
        try:
            txt = open(nl_path, encoding="utf-8", errors="replace").read()
            blocks = sum(1 for ln in txt.splitlines() if ln.strip() == "[")
            if blocks == 0:
                add("netlist", "网表", "fail", "netlist.net 中未解析到器件块", "制造文件")
            elif bom_refs and blocks != len(bom_refs):
                add("netlist", "网表", "warn", f"网表器件 {blocks} 个，与 BOM 位号 {len(bom_refs)} 个不一致（可能含多单元/合并位号）", "制造文件")
            else:
                add("netlist", "网表", "pass", f"{blocks} 个器件块，与 BOM 一致", "制造文件")
        except Exception as e:  # noqa: BLE001
            add("netlist", "网表", "warn", f"netlist.net 读取失败：{e}", "制造文件")

    # --- 7. other deliverables
    for rel, label in (("schematic.png", "原理图 PNG"), ("report.md", "技术报告"), ("pcb.png", "PCB 板图")):
        p = os.path.join(fab_dir, rel)
        if os.path.isfile(p) and os.path.getsize(p) > 0:
            add("file_" + rel.split(".")[0], label, "pass", f"{os.path.getsize(p)} bytes", "制造文件")
        else:
            add("file_" + rel.split(".")[0], label, "warn", f"制造包中缺少 {rel}", "制造文件")

    # --- 8. geometry (if the PCB step dumped geometry)
    insp = pcb_res.get("inspect") or {}
    if insp:
        _geom_checks(insp, rl, add)
    else:
        add("geometry", "PCB 几何检查", "warn", "未取得 PCB 几何数据（旧运行记录或未执行 pcb_inspect），几何类检查已跳过", "几何/工艺")

    # --- 8b. silkscreen over pad (from the Gerber: GTO/GBO strokes vs GTS/GBS mask openings)
    silk = None
    if gerber_zip_path:
        try:
            from . import silkcheck
            silk = silkcheck.analyze_zip(gerber_zip_path, tol_mm=float(rl.get("silk_tol_mm", 0.02)))
        except Exception:  # noqa: BLE001
            silk = None
    if silk is not None:
        n = int(silk.get("overlaps") or 0)
        if n == 0:
            add("silkscreen", "丝印压焊盘", "pass",
                f"丝印未压焊盘（GTO 丝印图元 {silk.get('strokes', 0)} 个 / GTS 阻焊开窗 {silk.get('openings', 0)} 个，0 处重叠）",
                "可装配性")
        else:
            st = "fail" if rl.get("silk_overlap_fail") else "warn"
            samp = "、".join(f"({x:.1f},{y:.1f})mm" for x, y in (silk.get("samples") or [])[:5])
            add("silkscreen", "丝印压焊盘", st,
                f"丝印与阻焊开窗重叠 {n} 处（例：{samp}）：丝印可能印到焊盘上，建议在封装里把位号丝印外移/缩短",
                "可装配性")
    else:
        add("silkscreen", "丝印压焊盘", "info",
            "未能解析 Gerber 的 GTO/GTS，丝印压焊盘未自动检查；请在下单页 Gerber 预览复核", "可装配性")

    # --- 9. process assumptions (always info)
    add("assume_process", "工艺假设", "info",
        f"按 {rl.get('process')} 评估：默认 2 层板、板厚 1.6 mm、无阻抗/层叠特殊要求；如选其他工艺请以板厂能力表为准", "工艺假设")

    summary = {"pass": 0, "warn": 0, "fail": 0, "info": 0}
    for c in checks:
        summary[c["status"]] = summary.get(c["status"], 0) + 1
    summary["blocked"] = summary["fail"] > 0
    return {
        "case": case_id, "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "rules": rl, "summary": summary, "checks": checks,
    }


# --------------------------------------------------------------------------- writers
def to_markdown(rep: Dict[str, Any]) -> str:
    s = rep.get("summary") or {}
    icon = {"pass": "✅", "warn": "⚠️", "fail": "❌", "info": "ℹ️"}
    lines = [
        f"# 下单前自检报告（DFM） · {rep.get('case')}",
        "",
        f"> 生成时间：{rep.get('generated')} ｜ 规则：{rep.get('rules', {}).get('process')}",
        f"> 结果：通过 {s.get('pass', 0)} 项 · 提醒 {s.get('warn', 0)} 项 · 阻断 {s.get('fail', 0)} 项 · 说明 {s.get('info', 0)} 项",
        "",
        "| 类别 | 检查项 | 结果 | 说明 |",
        "|---|---|---|---|",
    ]
    st_txt = {"pass": "✅ 通过", "warn": "⚠️ 提醒", "fail": "❌ 阻断", "info": "ℹ️ 说明"}
    for c in rep.get("checks") or []:
        lines.append(f"| {c.get('category', '')} | {c.get('label', '')} | {st_txt.get(c.get('status'), c.get('status'))} | {c.get('detail', '')} |")
    lines.append("")
    return "\n".join(lines)


def write_report(rep: Dict[str, Any], fab_dir: str, run_dir: Optional[str] = None) -> None:
    os.makedirs(fab_dir, exist_ok=True)
    dump_json(os.path.join(fab_dir, "dfm_report.json"), rep)
    with open(os.path.join(fab_dir, "dfm_report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(to_markdown(rep))
    if run_dir:
        dump_json(os.path.join(run_dir, "dfm_report.json"), rep)


def run_checks(run_dir: str, case_id: str, pcb_res: Dict[str, Any], cases_dir: Optional[str] = None,
               rules: Optional[Dict[str, Any]] = None, log=print) -> Dict[str, Any]:
    """Evaluate DFM checks, write fab/dfm_report.{json,md} + run_dir/dfm_report.json, return report."""
    fab_dir = pcb_res.get("fab_dir") or os.path.join(run_dir, "fab")
    rep = evaluate(fab_dir, case_id, pcb_res, cases_dir=cases_dir, rules=rules)
    write_report(rep, fab_dir, run_dir)
    s = rep["summary"]
    log(f"[dfm] 下单前自检：通过 {s['pass']} · 提醒 {s['warn']} · 阻断 {s['fail']} · 说明 {s['info']}")
    for c in rep["checks"]:
        if c["status"] in ("fail", "warn"):
            log(f"[dfm]   {c['status'].upper()} {c['label']}: {c['detail']}")
    return rep
