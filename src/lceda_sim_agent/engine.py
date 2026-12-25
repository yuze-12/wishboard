# -*- coding: utf-8 -*-
"""Evaluate a design (IR + mapping) at given component values: ngspice in a temp dir -> metrics."""
from __future__ import annotations

import copy
import json
import os
import tempfile
from typing import Any, Dict, Iterable, List, Optional

from .measure import compute_metrics
from .runner import lib_paths, parse_wrdata, run_deck, SimError
from .spice import generate_deck

PASSIVE_KINDS = ("R", "C", "L")


def load_bundle(cases_dir: str, case_id: str, spec_name: str = "spec.json"):
    """Load (case, spec, ir, mapping) for a case directory."""
    from .models import map_ir
    from .netlist import load_ir

    case_dir = os.path.join(cases_dir, case_id)
    with open(os.path.join(case_dir, "case.json"), encoding="utf-8") as f:
        case = json.load(f)
    with open(os.path.join(case_dir, spec_name), encoding="utf-8") as f:
        spec = json.load(f)
    ir = load_ir(case_dir, case_id)
    mapping = map_ir(ir)
    return case, spec, ir, mapping


def with_params(mapping: Dict[str, Any], params: Dict[str, float]) -> Dict[str, Any]:
    """Return a copy of mapping with passive component values overridden by ref (e.g. {'R5': 71500})."""
    if not params:
        return mapping
    m = copy.deepcopy(mapping)
    for it in m.get("items", []):
        ref = it.get("ref")
        if ref in params:
            if it.get("kind") not in PASSIVE_KINDS:
                raise ValueError(f"cannot override {ref}: kind {it.get('kind')!r} is not passive")
            it["value"] = float(params[ref])
    return m


def vectors_for(measures: Dict[str, Any], analysis: str) -> List[str]:
    vecs = sorted({f"v({str(v.get('vector') or 'out').lower()})"
                   for v in measures.values() if v.get("analysis") == analysis})
    return vecs or ["v(out)"]


def evaluate(ir: Dict[str, Any], mapping: Dict[str, Any], measures: Dict[str, Any],
             analyses: Iterable[str], params: Optional[Dict[str, float]] = None,
             timeout: float = 60, ac_cmd: Optional[str] = None) -> Dict[str, Any]:
    """Run the given analyses (in a temp dir) and return the metrics dict (no '_errors' key).

    ac_cmd overrides the default AC sweep command (e.g. 'ac dec 2000 1000 200000' for a narrow band-pass).
    """
    m = with_params(mapping, params) if params else mapping
    data: Dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as td:
        for a in analyses:
            cmd = ac_cmd if (a == "ac" and ac_cmd) else None
            deck = generate_deck(ir, m, a, f"{a}.csv", vectors_for(measures, a),
                                 lib_paths=lib_paths(), title="eval", cmd=cmd)
            res = run_deck(deck, td, timeout=timeout)
            if not res.get("ok"):
                raise SimError(f"ngspice failed ({a}): {res.get('error')}")
            data[a] = parse_wrdata(os.path.join(td, f"{a}.csv"))
    metrics = compute_metrics(measures, data)
    errs = metrics.pop("_errors", None)
    if errs:
        raise SimError(f"metric errors: {errs}")
    return metrics
