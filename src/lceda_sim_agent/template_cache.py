# -*- coding: utf-8 -*-
"""Design template cache: accepted free-form designs -> reusable templates.

Flow:
  - after a free-form design run finishes, the Web UI asks the user "效果如何？"; when the user
    approves ("可用"), agentflow calls `save_from_state()` -> the design is distilled into a
    template (requirement text, keywords, numeric targets, full design JSON, case id, spec) and
    stored in designs_cache/<tpl_id>.json.
  - next time a similar requirement arrives, `match()` finds the closest accepted template:
      * identical numeric targets  -> `reuse()` runs the cached case directly (no LLM, no rebuild)
      * similar but different nums -> designflow gets the cached design as a seed and adapts it
      * "free redesign" (force)    -> cache is ignored, design starts from scratch
  - templates never lock the user in: they are only a fast starting point.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from .util import dump_json, now_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DIR = os.path.join(ROOT, "designs_cache")

_STOP = {"一个", "设计", "要求", "以及", "或者", "可以", "需要", "进行", "实现", "使用", "采用", "然后", "并且"}


def _dir() -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    return CACHE_DIR


def _slug(text: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", text or "").strip("_").lower()
    return s[:32] or "design"


def _tokens(text: str) -> set:
    s = str(text or "").lower()
    toks = set(re.findall(r"[a-z][a-z0-9_]+", s))
    toks |= set(re.findall(r"\d+(?:\.\d+)?", s))
    for seg in re.findall(r"[\u4e00-\u9fff]+", s):
        if len(seg) == 1:
            toks.add(seg)
        for i in range(len(seg) - 1):
            toks.add(seg[i:i + 2])
    return {t for t in toks if t not in _STOP}


def _numbers(text: str) -> List[str]:
    out = []
    for x in re.findall(r"\d+(?:\.\d+)?", str(text or "")):
        try:
            out.append(f"{float(x):g}")
        except ValueError:
            out.append(x)
    return sorted(out)


def _write(t: Dict[str, Any]) -> None:
    dump_json(os.path.join(_dir(), t["id"] + ".json"), t)


def list_templates() -> List[Dict[str, Any]]:
    base = _dir()
    rows = []
    for fn in sorted(os.listdir(base)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(base, fn), encoding="utf-8") as f:
                t = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        if t.get("id"):
            rows.append({k: t.get(k) for k in ("id", "title", "requirement", "case", "uses", "created", "last_used")})
    rows.sort(key=lambda x: str(x.get("last_used") or ""), reverse=True)
    return rows


def _load_all() -> List[Dict[str, Any]]:
    base = _dir()
    out = []
    for fn in sorted(os.listdir(base)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(base, fn), encoding="utf-8") as f:
                t = json.load(f)
            if t.get("id"):
                out.append(t)
        except Exception:  # noqa: BLE001
            continue
    return out


def _find_by_case(case: str) -> Optional[Dict[str, Any]]:
    for t in _load_all():
        if t.get("case") == case:
            return t
    return None


def get_by_id(tid: str) -> Optional[Dict[str, Any]]:
    for t in _load_all():
        if t.get("id") == tid:
            return t
    return None


def _read_layout(cases_dir: str, case: str) -> Optional[Dict[str, Any]]:
    """Layout (component positions) saved by a successful PCB run of this case -> template field."""
    try:
        lp = os.path.join(cases_dir, case, "layout.json")
        if not os.path.isfile(lp):
            return None
        with open(lp, encoding="utf-8") as f:
            lj = json.load(f)
        pos = lj.get("positions") or {}
        if not pos:
            return None
        return {"positions": pos, "board": lj.get("board")}
    except Exception:  # noqa: BLE001
        return None


def update_layout(case: str, positions: Dict[str, Any], board: Optional[Dict[str, Any]] = None) -> bool:
    """Store the validated PCB layout of `case` into its template (关键器件锁定布局随模板复用)."""
    t = _find_by_case(case)
    if not t or not positions:
        return False
    t["layout"] = {"positions": positions, "board": board}
    t["layout_updated"] = now_stamp()
    _write(t)
    return True


def save_from_state(state: Dict[str, Any], cases_dir: str) -> Optional[Dict[str, Any]]:
    """Distil an approved design run (state from agentflow) into a cached template."""
    case = state.get("case")
    d = state.get("design") or {}
    if not case or not d:
        return None
    req = state.get("requirement") or ""
    existing = _find_by_case(case)
    if existing:
        existing["requirement"] = req
        existing["keywords"] = sorted(_tokens(req + " " + str(existing.get("title") or "")))[:80]
        existing["numbers"] = _numbers(req)
        existing["uses"] = int(existing.get("uses") or 0) + 1
        existing["last_used"] = now_stamp()
        lay = _read_layout(cases_dir, case)
        if lay:
            existing["layout"] = lay
        _write(existing)
        return existing
    spec = {}
    try:
        with open(os.path.join(cases_dir, case, "spec.json"), encoding="utf-8") as f:
            spec = json.load(f)
    except Exception:  # noqa: BLE001
        pass
    digest = hashlib.sha1((req + "|" + case).encode("utf-8")).hexdigest()[:6]
    tid = f"tpl_{_slug(state.get('title') or case)}_{digest}"
    design = {k: d.get(k) for k in ("name", "title", "description", "cautions", "requirements",
                                    "parts", "nets", "sources", "measures", "constraints") if d.get(k) is not None}
    t = {
        "id": tid, "title": state.get("title") or d.get("title") or case, "requirement": req,
        "case": case, "keywords": sorted(_tokens(req + " " + str(state.get("title") or "")))[:80],
        "numbers": _numbers(req), "design": design, "spec": spec,
        "model": state.get("model"), "created": now_stamp(), "last_used": now_stamp(), "uses": 1,
        "accepted": True,
    }
    lay = _read_layout(cases_dir, case)
    if lay:
        t["layout"] = lay
    _write(t)
    return t


def score(requirement: str, tpl: Dict[str, Any]) -> float:
    """Dice similarity between the requirement and the template's original requirement (+title)."""
    a = _tokens(requirement)
    b = _tokens(str(tpl.get("requirement") or "") + " " + str(tpl.get("title") or ""))
    if not a or not b:
        return 0.0
    return 2.0 * len(a & b) / (len(a) + len(b))


def match(requirement: str, min_score: float = 0.55) -> Tuple[Optional[Dict[str, Any]], float]:
    best, best_s = None, 0.0
    for t in _load_all():
        s = score(requirement, t)
        if s > best_s:
            best, best_s = t, s
    if best is not None and best_s >= min_score:
        return best, round(best_s, 3)
    return None, round(best_s, 3)


def same_targets(requirement: str, tpl: Dict[str, Any]) -> bool:
    """True when the numeric targets in the new requirement are identical to the cached one."""
    return _numbers(requirement) == list(tpl.get("numbers") or [])


def seed_design(tpl: Dict[str, Any]) -> Dict[str, Any]:
    """Cached design as a designflow seed (parts stripped of lcsc so changed values re-resolve)."""
    d = dict(tpl.get("design") or {})
    spec = tpl.get("spec") or {}
    d["analyses"] = spec.get("analyses") or d.get("analyses") or ["ac", "tran"]
    if spec.get("ac_cmd"):
        d["ac_cmd"] = spec["ac_cmd"]
    if spec.get("tran_cmd"):
        d["tran_cmd"] = spec["tran_cmd"]
    if spec.get("device_models"):
        d["models"] = {ref: dm for ref, dm in spec["device_models"].items()}
    parts = []
    for p in (d.get("parts") or []):
        q = {k: p.get(k) for k in ("ref", "kind", "value", "package", "search", "model") if p.get(k) not in (None, "")}
        parts.append(q)
    d["parts"] = parts
    return d


def reuse(tpl: Dict[str, Any], cases_dir: str, runs_dir: str) -> Optional[Dict[str, Any]]:
    """Run the cached case as-is (no LLM, no rebuild) if its files still exist and simulation passes."""
    case = tpl.get("case")
    if not case:
        return None
    case_dir = os.path.join(os.path.abspath(cases_dir), case)
    spec_path = os.path.abspath(os.path.join(case_dir, "spec.json"))
    for fn in ("case.json", "spec.json", "netlist.net"):
        if not os.path.isfile(os.path.join(case_dir, fn)):
            return None
    try:
        from .simrun import run_sim_case
        res = run_sim_case(case, cases_dir, runs_dir, spec_name=spec_path, tag="tpl_reuse")
    except Exception:  # noqa: BLE001
        return None
    if not res.get("passed"):
        return None
    tpl["uses"] = int(tpl.get("uses") or 0) + 1
    tpl["last_used"] = now_stamp()
    _write(tpl)
    d = tpl.get("design") or {}
    return {
        "case": case, "title": tpl.get("title") or d.get("title") or case,
        "description": d.get("description") or "", "cautions": d.get("cautions") or [],
        "requirements": d.get("requirements") or {}, "spec_path": spec_path,
        "model": tpl.get("model"), "iterations": [], "reused": True, "template": tpl["id"],
        "parts": d.get("parts") or [], "nets": d.get("nets") or {}, "sources": d.get("sources") or [],
        "measures": d.get("measures") or {}, "constraints": d.get("constraints") or [], "seconds": 0.0,
        "design_warnings": d.get("design_warnings") or [], "estimate": d.get("estimate") or {},
    }
