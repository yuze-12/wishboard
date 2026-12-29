# -*- coding: utf-8 -*-
"""PCB build for LCEDA case projects.

Pipeline (each stage runs inside the JLCEDA Pro editor via lceda-pro invoke):
  prep   : open PCB document, draw board outline (30x20 mm ... from case.json board), import schematic changes
  place  : move components to the layout in case.json board.positions_mil
  route  : clear routing -> ultra-fast autoroute -> DRC (check + detailed violations)
  export : Gerber zip, BOM (xlsx), pick&place (csv), optional STEP, PCB screenshot (png)

Outputs go to cases/<id>/fab/ and cases/<id>/pcb.json; the LCEDA project dir is mirrored back
into cases/<id>/project/ so the repository contains the finished board.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import time
import zipfile
from typing import Any, Dict, List, Optional

from . import apply as ap
from .lceda import Lceda


def ipc2221_width_mil(current_a: float, delta_t_c: float = 10.0, copper_oz: float = 1.0,
                      external: bool = True) -> float:
    """Trace width (mil) for a current per IPC-2221: A[mil^2] = (I/(k*dT^0.44))^(1/0.725),
    width = A/t with k=0.048 (external) / 0.024 (internal), t[mil] = 1.378*copper_oz.
    Rounded up to whole mil and clamped to [12, 100] mil (power nets stay above signal width
    and below a sane upper bound for a 2-layer board)."""
    if current_a is None or current_a <= 0:
        return 12.0
    k = 0.048 if external else 0.024
    area = (float(current_a) / (k * (float(delta_t_c) ** 0.44))) ** (1.0 / 0.725)
    width = area / (1.378 * float(copper_oz))
    return float(min(100.0, max(12.0, math.ceil(width))))
from .util import dump_json


def _mil(mm: float) -> int:
    return int(round(float(mm) * 1000.0 / 25.4))


def _zip_fab(fab_dir: str, name: str, files: List[str], ts: str) -> str:
    out = os.path.join(fab_dir, f"{name}_pcb_fab_{ts}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            p = os.path.join(fab_dir, rel)
            if os.path.isfile(p):
                z.write(p, rel)
    return out


def _safe_name(name: str) -> str:
    import re
    s = re.sub(r"[^0-9A-Za-z_\-]+", "_", name).strip("_")
    return s or "project"


def resolve_project(project: str) -> str:
    """Accept a .eprj3 path, a project directory, or a project name under ~/Documents/LCEDA-Pro/projects."""
    p = os.path.abspath(os.path.expanduser(project))
    if os.path.isfile(p) and p.lower().endswith(".eprj3"):
        return p
    if os.path.isdir(p):
        cands = [os.path.join(p, f) for f in os.listdir(p) if f.lower().endswith(".eprj3")]
        if not cands:
            raise RuntimeError(f"no .eprj3 in directory: {p}")
        base = os.path.basename(p.rstrip("\\/")) + ".eprj3"
        for c in cands:
            if os.path.basename(c) == base:
                return c
        return sorted(cands)[0]
    alt = os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects", project)
    if os.path.isdir(alt):
        return resolve_project(alt)
    raise RuntimeError(f"project not found: {project}")


def _finish(res: Dict[str, Any], out_dir: str, name: str, ts: str, t0: float, log=print) -> Dict[str, Any]:
    """Collect exported files, verdict, pcb.json (+ fab zip when there are files)."""
    for rel in ("gerber/" + name + "-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png", "3D.step"):
        if os.path.isfile(os.path.join(out_dir, rel)):
            res["files"].append(rel)
    res["seconds"] = round(time.time() - t0, 1)
    res["passed"] = bool(res["error"] is None and res["drc_passed"] is True and res["files"])
    dump_json(os.path.join(out_dir, "pcb.json"), res)
    if res["files"]:
        res["fab_zip"] = _zip_fab(out_dir, name, res["files"] + ["pcb.json"], ts)
        for fn in os.listdir(out_dir):
            if fn.startswith(name + "_pcb_fab_") and fn.endswith(".zip") and fn != os.path.basename(res["fab_zip"]):
                try:
                    os.remove(os.path.join(out_dir, fn))
                except OSError:
                    pass
        dump_json(os.path.join(out_dir, "pcb.json"), res)
    return res


_FAB_LABELS = {
    "BOM.xlsx": "BOM 物料清单（xlsx，可直接上传立创下单）",
    "positions.csv": "贴片坐标（CSV，SMT 贴片用）",
    "pcb.png": "PCB 预览图",
    "3D.step": "3D STEP 模型",
    "netlist.net": "网表（Protel 2.0）",
    "schematic.png": "原理图 PNG",
    "report.md": "技术报告（Markdown）",
    "pcb.json": "PCB 构建记录（JSON）",
    "dfm_report.json": "下单前自检结果（JSON）",
    "dfm_report.md": "下单前自检报告（Markdown）",
}


def _fab_label(rel: str) -> str:
    if rel.startswith("gerber/"):
        return "Gerber 光绘压缩包（打板文件）"
    return _FAB_LABELS.get(os.path.basename(rel), os.path.basename(rel))


def _write_fab_zip(run_dir: str, case_id: str, dst: str) -> str:
    zip_path = os.path.join(run_dir, f"{_safe_name(case_id)}_fab_package.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _dirs, files in os.walk(dst):
            for fn in sorted(files):
                p = os.path.join(root, fn)
                z.write(p, os.path.relpath(p, dst).replace("\\", "/"))
    return zip_path


def _refresh_fab_zip(run_dir: str, case_id: str, res: Dict[str, Any], dst: str, manifest: List[Dict[str, Any]],
                     log=print) -> Dict[str, Any]:
    res = dict(res)
    res["fab_dir"] = dst
    res["fab_manifest"] = manifest
    res["fab_zip"] = _write_fab_zip(run_dir, case_id, dst)
    res["fab_bytes"] = os.path.getsize(res["fab_zip"])
    dump_json(os.path.join(dst, "fab_manifest.json"),
              {"case": case_id, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "files": manifest})
    dump_json(os.path.join(dst, "pcb.json"), res)
    dump_json(os.path.join(run_dir, "pcb.json"), res)
    log(f"[fab] {len(manifest)} files -> {res['fab_zip']} ({res['fab_bytes']} bytes)")
    return res


def _write_fab_readme(dst: str, case_id: str, res: Dict[str, Any], manifest: List[Dict[str, Any]]) -> int:
    board = res.get("board") or {}
    route = (res.get("stages") or {}).get("route") or (res.get("steps") or {}).get("route") or {}
    lines = [
        f"制造包 · {case_id}",
        f"生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"板框: {float(board.get('width_mm') or 0):.1f} x {float(board.get('height_mm') or 0):.1f} mm",
        f"器件数: {res.get('components') or '?'}",
        f"自动布线: {res.get('autoroute') or route.get('autoroute')}",
        f"DRC: {'通过' if res.get('drc_passed') else '未通过'}（违规 {res.get('drc_total', route.get('drc_total'))}）",
        "",
        "文件说明:",
    ]
    for m in manifest:
        lines.append(f"  - {m['rel']}: {m['label']} ({m['bytes']} bytes)")
    lines += ["",
              "打样说明: gerber/ 下的 Gerber zip 直接上传嘉立创下单；BOM.xlsx 与 positions.csv 用于 SMT 贴片；",
              "netlist.net / schematic.png / report.md 为设计与验证记录。", ""]
    readme = os.path.join(dst, "制造说明.txt")
    with open(readme, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    return os.path.getsize(readme)


def pack_fab(run_dir: str, case_id: str, res: Dict[str, Any], cases_dir: Optional[str] = None,
             report_md: Optional[str] = None, schematic_png: Optional[str] = None, log=print) -> Dict[str, Any]:
    """Archive the manufacturing outputs into <run_dir>/fab and bundle one delivery zip.

    Contents: Gerber zip, BOM (xlsx), pick&place (csv), pcb.png, netlist.net, schematic.png,
    report.md, pcb.json, 制造说明.txt, fab_manifest.json.  Updates res["fab_dir"], res["fab_zip"],
    res["fab_manifest"] and writes <run_dir>/pcb.json.
    """
    src = res.get("fab_dir") or ""
    run_dir = os.path.abspath(run_dir)
    dst = os.path.join(run_dir, "fab")
    if os.path.abspath(dst) != os.path.abspath(src) and os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(os.path.join(dst, "gerber"), exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    def add(src_path: Optional[str], rel: str) -> bool:
        if not src_path or not os.path.isfile(src_path):
            return False
        target = os.path.join(dst, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.abspath(src_path) != os.path.abspath(target):
            shutil.copyfile(src_path, target)
        manifest.append({"rel": rel, "label": _fab_label(rel), "bytes": os.path.getsize(target)})
        return True

    for rel in res.get("files") or []:
        add(os.path.join(src, rel), rel)
    if cases_dir and case_id:
        add(os.path.join(cases_dir, case_id, "netlist.net"), "netlist.net")
    add(schematic_png, "schematic.png")
    add(report_md, "report.md")
    readme_bytes = _write_fab_readme(dst, case_id, res, manifest)
    manifest.append({"rel": "制造说明.txt", "label": "制造说明（板框 / DRC / 文件清单）", "bytes": readme_bytes})
    res2 = dict(res)
    res2["fab_src"] = src
    out = _refresh_fab_zip(run_dir, case_id, res2, dst, manifest, log)
    return out


def attach_fab_report(run_dir: str, case_id: str, res: Dict[str, Any], report_md: str, log=print) -> Dict[str, Any]:
    """Copy the final report into the archived fab dir and rebuild the package zip."""
    run_dir = os.path.abspath(run_dir)
    dst = os.path.abspath(res.get("fab_dir") or os.path.join(run_dir, "fab"))
    target = os.path.join(dst, "report.md")
    if not (os.path.isfile(report_md) and os.path.isdir(dst)):
        return res
    shutil.copyfile(report_md, target)
    known = {m.get("rel") for m in (res.get("fab_manifest") or [])}
    manifest = [m for m in (res.get("fab_manifest") or []) if m.get("rel") not in ("report.md", "制造说明.txt")]
    manifest.append({"rel": "report.md", "label": _fab_label("report.md"), "bytes": os.path.getsize(target)})
    # pick up files written into fab/ after packing (e.g. dfm_report.json / dfm_report.md)
    for fn in sorted(os.listdir(dst)):
        rel = fn.replace("\\", "/")
        if rel in known or rel in ("fab_manifest.json", "制造说明.txt", "pcb.json", "report.md"):
            continue
        p = os.path.join(dst, fn)
        if os.path.isfile(p):
            manifest.append({"rel": rel, "label": _fab_label(rel), "bytes": os.path.getsize(p)})
    manifest.sort(key=lambda m: (0 if m["rel"].startswith("gerber/") else 1, m["rel"]))
    readme_bytes = _write_fab_readme(dst, case_id, res, manifest)
    manifest.append({"rel": "制造说明.txt", "label": "制造说明（板框 / DRC / 文件清单）", "bytes": readme_bytes})
    return _refresh_fab_zip(run_dir, case_id, res, dst, manifest, log)


def _footprint_block_message(fr: Dict[str, Any]) -> Optional[str]:
    """Human-readable message when some parts still have no footprint after auto assignment."""
    unres = fr.get("unresolved") or []
    fails = fr.get("failed") or []
    if not unres and not fails:
        return None
    parts: List[str] = []
    for it in unres:
        ref = it.get("ref") or "?"
        cat = it.get("category") or "未知类别"
        val = it.get("value") or "空"
        pins = len(it.get("pins") or [])
        parts.append(f"{ref}（{cat}，值={val}，{pins} 脚）")
    for it in fails:
        parts.append(f"{it.get('ref') or '?'}（替换失败：{it.get('error')}）")
    return (f"auto footprint: {len(unres) + len(fails)} 个器件无法自动配封装，已停止出板（未改 PCB）："
            + "、".join(parts)
            + "。请给这些器件补充值/封装，或用 footprint_map 指定立创编号（如 R7=C25804）后重试。")


def pcb_from_project(project: str, out_dir: Optional[str] = None, width_mm: Optional[float] = None,
                     height_mm: Optional[float] = None, layout: str = "auto", margin_mm: float = 1.5,
                     min_w_mm: float = 20.0, min_h_mm: float = 15.0, replace_outline: bool = True,
                     timeout_s: int = 180, step: bool = False, spread: float = 1.35,
                     auto_footprint: bool = True, default_package: str = "0603",
                     footprint_map: Optional[Dict[str, str]] = None,
                     route_rules: Optional[Dict[str, Any]] = None, route_retries: int = 3,
                     layout_rules: bool = True, locked_positions: Optional[Dict[str, Any]] = None,
                     mounting_holes: bool = True, mounting_hole_mm: float = 3.0,
                     mounting_inset_mm: float = 2.5, pour: bool = True, pour_net: str = "GND",
                     pour_layer: int = 2, power_width_mil: float = 24.0, power_neck_mil: float = 10.0,
                     power_currents: Optional[Dict[str, float]] = None,
                     log=print) -> Dict[str, Any]:
    """Generic PCB pipeline for ANY JLCEDA Pro project (no case.json / board layout needed).

    auto footprint -> sync schematic -> auto layout (LCEDA engine) -> board outline from component
    bbox (+margin) -> autoroute -> DRC -> Gerber/BOM/Pick&Place/png -> zip.  Outputs go to
    runs/pcb/<name>_<ts>/ (or out_dir) and are NOT written back into the repo cases.
    auto_footprint replaces schematic parts that have no footprint with a matching library device
    (by LCSC id, else by ref prefix + value + package + pin-count); the project is backed up into
    <out_dir>/project_backup first because the replacement is written to the schematic.
    footprint_map overrides the match for specific refs ({"R7": "C25804"}).  If any part still has
    no footprint after the stage, the pipeline stops before touching the PCB (footprint_blocked)
    and lists those refs in res["footprint"]["unresolved"] / res["error"].
    """
    eprj = resolve_project(project)
    raw_name = os.path.splitext(os.path.basename(eprj))[0]
    name = _safe_name(raw_name)
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.abspath(out_dir or os.path.join("runs", "pcb", f"{name}_{ts}"))
    os.makedirs(os.path.join(out_dir, "gerber"), exist_ok=True)
    res: Dict[str, Any] = {
        "name": name, "title": raw_name, "project": eprj, "ts": ts, "out_dir": out_dir,
        "stages": {"footprint": None, "auto": None, "route": None, "pour": None, "export": None}, "board": None,
        "files": [], "fab_zip": None, "drc_passed": None, "passed": False, "error": None, "seconds": 0.0,
        "footprint": None, "project_backup": None, "footprint_blocked": False,
    }
    t0 = time.time()
    if auto_footprint:
        try:
            backup = os.path.join(out_dir, "project_backup")
            shutil.copytree(os.path.dirname(eprj), backup, dirs_exist_ok=True)
            res["project_backup"] = backup
        except Exception as e:  # noqa: BLE001
            log(f"[footprint] backup skipped: {e}")
    lc = Lceda()
    sid = None
    try:
        sid = lc.open(eprj, headless=True)
        if auto_footprint:
            log("[footprint] check schematic parts for missing footprints ...")
            try:
                fargs: Dict[str, Any] = {"dry_run": False, "default_package": default_package}
                if footprint_map:
                    fargs["explicit"] = {str(k): str(v) for k, v in footprint_map.items()}
                fr = lc.invoke_file(sid, "sch_footprint.js", fargs, timeout_ms=300000)
                res["footprint"] = fr
                res["stages"]["footprint"] = fr
                assigned = fr.get("assigned") or []
                log(f"[footprint] parts={fr.get('total_parts')} kept={fr.get('kept')} assigned={len(assigned)} "
                    f"unresolved={len(fr.get('unresolved') or [])} failed={len(fr.get('failed') or [])}")
                for it in assigned:
                    t = it.get("target") or {}
                    log(f"[footprint]   {it.get('ref')}: {t.get('name')} [{t.get('fp')}] "
                        f"({t.get('lcsc')}) net_ok={it.get('net_ok')}")
                for it in (fr.get("unresolved") or []):
                    log(f"[footprint]   unresolved {it.get('ref')}: value={it.get('value')!r} "
                        f"pkg={it.get('package')!r} pins={it.get('pins')}")
                for it in (fr.get("failed") or []):
                    log(f"[footprint]   failed {it.get('ref')}: {it.get('error')}")
                msg = _footprint_block_message(fr)
                if msg:
                    res["footprint_blocked"] = True
                    res["error"] = msg
                    log("[footprint] BLOCKED: " + msg)
            except Exception as e:  # noqa: BLE001
                res["footprint"] = {"error": f"{type(e).__name__}: {e}"}
                log("[footprint] skipped: " + res["footprint"]["error"])
        if res.get("footprint_blocked"):
            return _finish(res, out_dir, name, ts, t0, log)
        log("[auto] sync schematic -> auto layout -> board outline ...")
        args = {"margin_mil": round(float(margin_mm) * 1000.0 / 25.4, 1),
                "min_w_mil": round(float(min_w_mm) * 1000.0 / 25.4, 1),
                "min_h_mil": round(float(min_h_mm) * 1000.0 / 25.4, 1),
                "layout": (layout != "none"), "replace_outline": bool(replace_outline),
                "spread": float(spread), "layout_rules": bool(layout_rules),
                "locked": locked_positions or {}}
        if width_mm:
            args["width_mil"] = round(float(width_mm) * 1000.0 / 25.4, 1)
        if height_mm:
            args["height_mil"] = round(float(height_mm) * 1000.0 / 25.4, 1)
        auto = lc.invoke_file(sid, "pcb_auto.js", args, timeout_ms=240000)
        res["stages"]["auto"] = auto
        res["board"] = auto.get("board")
        log(f"[auto] components={auto.get('count')} layout={auto.get('layout')} ({auto.get('layout_ms')} ms) "
            f"board={auto.get('board', {}).get('width_mm'):.1f}x{auto.get('board', {}).get('height_mm'):.1f} mm")
        log("[route] autoroute + DRC ...")
        # per-net power width from estimated rail currents (IPC-2221, 10 C rise, 1 oz external);
        # nets without a current estimate fall back to power_width_mil (fixed default 24 mil).
        pw_by_net: Dict[str, float] = {}
        for _net, _ia in (power_currents or {}).items():
            try:
                _ia_f = float(_ia)
            except Exception:  # noqa: BLE001
                continue
            if str(_net).strip() and _ia_f > 0:
                pw_by_net[str(_net).strip()] = ipc2221_width_mil(_ia_f)
        rargs = {"timeout_s": int(timeout_s), "rules": dict(route_rules or {}), "skip_nets": [],
                 "power_width_mil": float(power_width_mil or 0), "power_neck_mil": float(power_neck_mil or 10),
                 "power_widths": pw_by_net}
        route = lc.invoke_file(sid, "pcb_route.js", rargs, timeout_ms=(int(timeout_s) + 120) * 1000)
        best = {"auto": auto, "route": route, "spread": float(spread)}
        attempts = [{"spread": float(spread), "drc_passed": bool(route.get("drc_passed")),
                     "drc_total": route.get("drc_total")}]
        log(f"[route] autoroute={route.get('autoroute')} route_ms={route.get('route_ms')} "
            f"power_nets={route.get('power_nets')} plan={route.get('power_widths_plan')} "
            f"width={route.get('power_width_mil')} currents={power_currents or {}} "
            f"drc_passed={route.get('drc_passed')} drc_total={route.get('drc_total')} {route.get('writeback', '')}")
        # retry matrix: spread x {1, 1.35} with layout rules, final attempt without rules (spread x 1.6);
        # keep the layout/route with the fewest DRC violations.
        if not route.get("drc_passed") and layout != "none" and not width_mm and not height_mm:
            plan = [(round(float(spread) * 1.35, 2), bool(layout_rules)),
                    (round(float(spread) * 1.6, 2), False)][:max(0, int(route_retries) - 1)]
            for rs, use_rules in plan:
                log(f"[auto] DRC failed ({route.get('drc_total')} violations); retry #{len(attempts)} with spread={rs} layout_rules={use_rules} ...")
                args_i = dict(args)
                args_i["spread"] = rs
                args_i["layout_rules"] = use_rules
                if not use_rules:
                    args_i["locked"] = {}   # final fallback: free re-layout without locked positions
                auto_i = lc.invoke_file(sid, "pcb_auto.js", args_i, timeout_ms=240000)
                route_i = lc.invoke_file(sid, "pcb_route.js", rargs, timeout_ms=(int(timeout_s) + 120) * 1000)
                attempts.append({"spread": rs, "layout_rules": use_rules,
                                 "drc_passed": bool(route_i.get("drc_passed")),
                                 "drc_total": route_i.get("drc_total")})
                log(f"[route] retry spread={rs} layout_rules={use_rules} autoroute={route_i.get('autoroute')} "
                    f"route_ms={route_i.get('route_ms')} drc_passed={route_i.get('drc_passed')} "
                    f"drc_total={route_i.get('drc_total')} {route_i.get('writeback', '')}")
                if route_i.get("drc_passed") or (route_i.get("drc_total") or 99999) < (best["route"].get("drc_total") or 99999):
                    best = {"auto": auto_i, "route": route_i, "spread": rs}
                if best["route"].get("drc_passed"):
                    break
        res["stages"]["auto"] = best["auto"]
        res["stages"]["route"] = best["route"]
        res["stages"]["attempts"] = attempts
        res["board"] = best["auto"].get("board")
        res["drc_passed"] = bool(best["route"].get("drc_passed"))
        log(f"[route] selected spread={best['spread']} drc_passed={res['drc_passed']} "
            f"drc_total={best['route'].get('drc_total')}")
        # optional NPTH mounting holes at free corners (DRC-checked, rolled back on failure)
        if mounting_holes and res["drc_passed"]:
            try:
                mh = lc.invoke_file(sid, "pcb_mounting_holes.js",
                                    {"hole_mm": float(mounting_hole_mm), "inset_mm": float(mounting_inset_mm)},
                                    timeout_ms=120000)
                res["stages"]["mounting_holes"] = mh
                created = mh.get("created") or []
                log(f"[mounting_holes] created={len(created)} skipped={mh.get('skipped')} drc_after={mh.get('drc_after')}")
            except Exception as e:  # noqa: BLE001
                res["stages"]["mounting_holes"] = {"error": f"{type(e).__name__}: {e}"}
                log("[mounting_holes] skipped: " + res["stages"]["mounting_holes"]["error"])
        # M5 GND pour: shapely polygon -> solid Fill + stitching via(s), DRC-checked (rolled back on failure)
        if pour and res["drc_passed"]:
            try:
                from .pour import plan_pour
                insp0 = lc.invoke_file(sid, "pcb_inspect.js", timeout_ms=120000)
                plan = plan_pour(insp0, net=pour_net, layer=int(pour_layer))
                if plan.get("ok") and plan.get("fills"):
                    pr = lc.invoke_file(sid, "pcb_pour.js",
                                        {"net": pour_net, "layer": int(pour_layer), "fills": plan["fills"],
                                         "vias": plan.get("vias") or [], "rollback_on_fail": True},
                                        timeout_ms=120000)
                    pr["stats"] = plan.get("stats")
                    res["stages"]["pour"] = pr
                    st = plan.get("stats") or {}
                    log(f"[pour] fills={len(pr.get('created_fills') or [])} vias={len(pr.get('created_vias') or [])} "
                        f"coverage={st.get('coverage')} drc_passed={pr.get('drc_passed')} "
                        f"drc_total={pr.get('drc_total')} rolled_back={pr.get('rolled_back')} "
                        + (f"errors={pr.get('errors')}" if pr.get("errors") else ""))
                    if pr.get("drc_passed") is False:
                        log("[pour] DRC failed after pour -> rolled back: "
                            + json.dumps((pr.get("drc_violations") or [])[:4], ensure_ascii=False))
                else:
                    res["stages"]["pour"] = {"skipped": True, "reason": plan.get("reason") or "no polygon",
                                             "stats": plan.get("stats")}
                    log(f"[pour] skipped: {res['stages']['pour']['reason']}")
            except Exception as e:  # noqa: BLE001
                res["stages"]["pour"] = {"error": f"{type(e).__name__}: {e}"}
                log("[pour] skipped: " + res["stages"]["pour"]["error"])
        log("[export] gerber / BOM / pick&place / screenshot ...")
        exp = lc.invoke_file(sid, "pcb_export.js", {"out_dir": out_dir.replace("\\", "/"), "name": name,
                                                    "step": bool(step)}, timeout_ms=300000)
        res["stages"]["export"] = exp
        log(f"[export] ok={exp.get('ok')}")
        # geometry dump for the pre-order DFM self check (read-only, same session)
        try:
            insp = lc.invoke_file(sid, "pcb_inspect.js", timeout_ms=120000)
            res["inspect"] = insp
            # M6 check: what widths did the power nets actually end up with?
            try:
                rsel = res["stages"].get("route") or {}
                pn = rsel.get("power_nets") or []
                if pn and insp.get("lines"):
                    obs: Dict[str, float] = {}
                    for ln in insp["lines"]:
                        if ln.get("net") in pn:
                            obs[ln["net"]] = max(obs.get(ln["net"], 0.0), float(ln.get("width") or 0))
                    rsel["power_widths"] = obs
                    log(f"[route] power widths (mil): {obs}")
            except Exception as e:  # noqa: BLE001
                log(f"[route] power width check skipped: {e}")
            log(f"[inspect] components={insp.get('counts', {}).get('components')} pads={insp.get('counts', {}).get('pads')} "
                f"vias={insp.get('counts', {}).get('vias')} lines={insp.get('counts', {}).get('lines')} "
                f"pours={insp.get('pours')} fills={insp.get('fills')}")
        except Exception as e:  # noqa: BLE001
            res["inspect"] = {"error": f"{type(e).__name__}: {e}"}
            log("[inspect] skipped: " + res["inspect"]["error"])
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
        log("[error] " + res["error"])
    finally:
        if sid:
            lc.close(sid, destroy=True)

    return _finish(res, out_dir, name, ts, t0, log)


def pcb_build(case_id: str, cases_dir: str, runs_dir: str, stages: Optional[List[str]] = None,
              out_dir: Optional[str] = None, timeout_s: int = 180, step: bool = False,
              force: bool = False, mirror: bool = True, log=print) -> Dict[str, Any]:
    cdir = os.path.join(cases_dir, case_id)
    case = json.load(open(os.path.join(cdir, "case.json"), encoding="utf-8"))
    board = case.get("board") or {}
    if not board.get("width_mm") or not board.get("height_mm"):
        raise RuntimeError("case.json has no board layout (add board.width_mm / height_mm / positions_mil)")
    positions = board.get("positions_mil") or {}
    if not positions:
        raise RuntimeError("case.json board.positions_mil is empty")
    stages = [s.strip() for s in (stages or ["prep", "place", "route", "export"]) if s.strip()]
    unknown = [s for s in stages if s not in ("prep", "place", "route", "export")]
    if unknown:
        raise RuntimeError(f"unknown pcb stage(s): {unknown} (allowed: prep, place, route, export)")

    eprj = ap.eprj_path(case)
    if not os.path.exists(eprj):
        raise RuntimeError(f"project not found: {eprj} (run `build {case_id}` first)")

    fab_dir = os.path.abspath(out_dir or os.path.join(cdir, "fab"))
    os.makedirs(os.path.join(fab_dir, "gerber"), exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    res: Dict[str, Any] = {
        "case": case_id, "ts": ts, "project": eprj, "stages": stages,
        "board": {"width_mm": float(board["width_mm"]), "height_mm": float(board["height_mm"]),
                  "width_mil": _mil(board["width_mm"]), "height_mil": _mil(board["height_mm"])},
        "steps": {}, "fab_dir": fab_dir, "files": [], "fab_zip": None,
        "passed": False, "error": None,
    }
    t0 = time.time()
    lc = Lceda()
    sid = None
    try:
        sid = lc.open(eprj, headless=True)
        if "prep" in stages:
            log("[prep] open PCB, outline, import schematic changes ...")
            r = lc.invoke_file(sid, "pcb_prep.js", {"width_mil": res["board"]["width_mil"],
                                                     "height_mil": res["board"]["height_mil"],
                                                     "force": bool(force)}, timeout_ms=240000)
            res["steps"]["prep"] = r
            log(f"[prep] components={r.get('count')} refs={','.join(r.get('refs') or [])}")
        if "place" in stages:
            log("[place] move components to layout ...")
            r = lc.invoke_file(sid, "pcb_place.js", {"positions": positions}, timeout_ms=180000)
            res["steps"]["place"] = r
            log(f"[place] placed={len(r.get('placed') or [])} missing={r.get('missing')} unplaced={r.get('unplaced')}")
        if "route" in stages:
            log("[route] autoroute + DRC ...")
            r = lc.invoke_file(sid, "pcb_route.js", {"timeout_s": int(timeout_s),
                                                      "rules": board.get("rules") or {},
                                                      "skip_nets": board.get("skip_nets") or []},
                               timeout_ms=(int(timeout_s) + 120) * 1000)
            res["steps"]["route"] = r
            log(f"[route] autoroute={r.get('autoroute')} route_ms={r.get('route_ms')} "
                f"drc_passed={r.get('drc_passed')} drc_total={r.get('drc_total')} {r.get('writeback', '')}")
        if "export" in stages:
            log("[export] gerber / BOM / pick&place / screenshot ...")
            r = lc.invoke_file(sid, "pcb_export.js", {"out_dir": fab_dir.replace("\\", "/"),
                                                       "name": case_id, "step": bool(step)},
                               timeout_ms=300000)
            res["steps"]["export"] = r
            log(f"[export] ok={r.get('ok')} bytes={r.get('gerber_bytes')}")
        try:
            res["inspect"] = lc.invoke_file(sid, "pcb_inspect.js", timeout_ms=120000)
        except Exception as e:  # noqa: BLE001
            res["inspect"] = {"error": f"{type(e).__name__}: {e}"}
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"
        log("[error] " + res["error"])
    finally:
        if sid:
            lc.close(sid, destroy=True)

    # --- collect files / verdict / package ------------------------------------
    exp = res["steps"].get("export") or {}
    for rel in ("gerber/" + case_id + "-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png", "3D.step"):
        if os.path.isfile(os.path.join(fab_dir, rel)):
            res["files"].append(rel)
    route = res["steps"].get("route")
    drc_ok = bool(route.get("drc_passed")) if route else None
    export_ok = bool(res["files"]) if "export" in stages else None
    res["drc_passed"] = drc_ok
    res["seconds"] = round(time.time() - t0, 1)
    res["passed"] = bool(res["error"] is None and (drc_ok is not False) and (export_ok is not False))

    if "export" in stages and res["files"]:
        dump_json(os.path.join(fab_dir, "pcb.json"), res)
        res["fab_zip"] = _zip_fab(fab_dir, case_id, res["files"] + ["pcb.json"], ts)
        # keep only the newest fab zip
        for fn in os.listdir(fab_dir):
            if fn.startswith(case_id + "_pcb_fab_") and fn.endswith(".zip") and fn != os.path.basename(res["fab_zip"]):
                try:
                    os.remove(os.path.join(fab_dir, fn))
                except OSError:
                    pass
    dump_json(os.path.join(fab_dir, "pcb.json"), res)
    dump_json(os.path.join(cdir, "pcb.json"), res)

    # mirror the live LCEDA project (schematic + PCB) back into the repo
    if mirror and res["error"] is None:
        src = ap.project_dir(case)
        dst = os.path.join(cdir, "project")
        if os.path.isdir(src):
            try:
                shutil.copytree(src, dst, dirs_exist_ok=True)
                log(f"[mirror] {dst}")
            except Exception as e:  # noqa: BLE001
                log(f"[mirror] skipped: {e}")
    return res
