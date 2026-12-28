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
