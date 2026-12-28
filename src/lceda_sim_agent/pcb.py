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
import os
import shutil
import time
import zipfile
from typing import Any, Dict, List, Optional

from . import apply as ap
from .lceda import Lceda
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
                     footprint_map: Optional[Dict[str, str]] = None, log=print) -> Dict[str, Any]:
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
        "stages": {"footprint": None, "auto": None, "route": None, "export": None}, "board": None,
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
                "spread": float(spread)}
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
        route = lc.invoke_file(sid, "pcb_route.js", {"timeout_s": int(timeout_s), "rules": {}, "skip_nets": []},
                               timeout_ms=(int(timeout_s) + 120) * 1000)
        res["stages"]["route"] = route
        res["drc_passed"] = bool(route.get("drc_passed"))
        log(f"[route] autoroute={route.get('autoroute')} route_ms={route.get('route_ms')} "
            f"drc_passed={route.get('drc_passed')} drc_total={route.get('drc_total')} {route.get('writeback', '')}")
        if not route.get("drc_passed") and layout != "none" and not width_mm and not height_mm:
            retry_spread = round(float(spread) * 1.6, 2)
            log(f"[auto] DRC failed ({route.get('drc_total')} violations); retry with spread={retry_spread} ...")
            args2 = dict(args)
            args2["spread"] = retry_spread
            auto2 = lc.invoke_file(sid, "pcb_auto.js", args2, timeout_ms=240000)
            res["stages"]["auto_retry"] = auto2
            res["board"] = auto2.get("board")
            log(f"[auto] retry components={auto2.get('count')} layout={auto2.get('layout')} "
                f"board={auto2.get('board', {}).get('width_mm'):.1f}x{auto2.get('board', {}).get('height_mm'):.1f} mm")
            route2 = lc.invoke_file(sid, "pcb_route.js", {"timeout_s": int(timeout_s), "rules": {}, "skip_nets": []},
                                    timeout_ms=(int(timeout_s) + 120) * 1000)
            res["stages"]["route"] = route2
            res["drc_passed"] = bool(route2.get("drc_passed"))
            log(f"[route] retry autoroute={route2.get('autoroute')} route_ms={route2.get('route_ms')} "
                f"drc_passed={route2.get('drc_passed')} drc_total={route2.get('drc_total')} {route2.get('writeback', '')}")
        log("[export] gerber / BOM / pick&place / screenshot ...")
        exp = lc.invoke_file(sid, "pcb_export.js", {"out_dir": out_dir.replace("\\", "/"), "name": name,
                                                    "step": bool(step)}, timeout_ms=300000)
        res["stages"]["export"] = exp
        log(f"[export] ok={exp.get('ok')}")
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
