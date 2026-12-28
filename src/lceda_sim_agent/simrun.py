# -*- coding: utf-8 -*-
"""Run a case's ngspice simulation from either cases/<id>/netlist.net or a given netlist text.

Shared by `cli sim` (baseline) and the flow engine (baseline / verify after write-back).
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from .measure import compute_metrics
from .models import map_ir
from .netlist import build_ir, load_ir
from .runner import lib_paths, parse_wrdata, run_deck
from .spice import generate_deck
from .util import dump_json


def _constraints(spec: Dict[str, Any], metrics: Dict[str, Any]) -> List[Dict[str, Any]]:
    env: Dict[str, Any] = {"__builtins__": {}, "abs": abs, "min": min, "max": max, "round": round}
    env.update({k: v for k, v in metrics.items() if isinstance(v, (int, float))})
    cons = []
    for expr in spec.get("constraints", []):
        try:
            ok = bool(eval(expr, env))  # noqa: S307 - local spec, no builtins
        except Exception as e:  # noqa: BLE001
            ok = False
            expr = f"{expr}  # eval error: {e}"
        cons.append({"expr": expr, "passed": ok})
    return cons


def run_sim_case(case_id: str, cases_dir: str, runs_dir: str, spec_name: str = "spec.json",
                 analyses: Optional[List[str]] = None, netlist_text: Optional[str] = None,
                 tag: str = "", save: bool = False, save_name: str = "metrics.json",
                 params: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    case_dir = os.path.join(cases_dir, case_id)
    spec_path = spec_name if os.path.isabs(spec_name) else os.path.join(case_dir, spec_name)
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    ir = build_ir(case_id, netlist_text) if netlist_text is not None else load_ir(case_dir, case_id)
    device_models = spec.get("device_models") or None
    mapping = map_ir(ir, device_models=device_models)
    if params:
        from .engine import with_params
        mapping = with_params(mapping, params)
    measures = spec.get("measures", {})
    analyses = analyses or spec.get("analyses", ["ac"])
    ts = time.strftime("%Y%m%d_%H%M%S")
    run_dir = os.path.join(runs_dir, "sim", f"{case_id}_{ts}" + (("_" + tag) if tag else ""))
    os.makedirs(run_dir, exist_ok=True)
    libs = lib_paths()
    if device_models:
        tmp = os.path.join(run_dir, "design_models.lib")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            for dm in device_models.values():
                f.write((dm.get("text") or "").rstrip() + "\n")
        libs = libs + [tmp]
    sources = spec.get("sources") or None
    run_info: Dict[str, Any] = {}
    data: Dict[str, Any] = {}
    for a in analyses:
        vecs = sorted({f"v({str(v.get('vector') or 'out').lower()})"
                       for v in measures.values() if v.get("analysis") == a}) or ["v(out)"]
        cmd = spec.get("ac_cmd") if a == "ac" else (spec.get("tran_cmd") if a == "tran" else None)
        deck = generate_deck(ir, mapping, a, f"{a}.csv", vecs, sources=sources, lib_paths=libs,
                             title=case_id, cmd=cmd)
        res = run_deck(deck, run_dir, timeout=180)
        run_info[a] = {k: v for k, v in res.items() if k != "log_tail"}
        if not res.get("ok"):
            run_info[a]["log_tail"] = res.get("log_tail")
            dump_json(os.path.join(run_dir, "metrics.json"),
                      {"case": case_id, "ok": False, "analyses": run_info})
            raise RuntimeError(f"ngspice failed ({a}): {res.get('error')}")
        data[a] = parse_wrdata(os.path.join(run_dir, f"{a}.csv"))
    metrics = compute_metrics(measures, data)
    errors = metrics.pop("_errors", {})
    cons = _constraints(spec, metrics)
    passed = bool(cons and all(c["passed"] for c in cons) and not errors)
    result: Dict[str, Any] = {
        "case": case_id, "run_dir": run_dir, "analyses": run_info, "metrics": metrics,
        "errors": errors, "constraints": cons, "passed": passed,
        "params": dict(params or {}),
        "netlist_source": "text" if netlist_text is not None else "cases/netlist.net",
    }
    dump_json(os.path.join(run_dir, "metrics.json"), result)
    if save:
        dump_json(os.path.join(case_dir, save_name), result)
    return result
