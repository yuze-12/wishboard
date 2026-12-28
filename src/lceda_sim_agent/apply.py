# -*- coding: utf-8 -*-
"""Snapshot / rollback / value write-back for LCEDA case projects (W5).

The authoritative LCEDA project lives in ~/Documents/LCEDA-Pro/projects/<friendly>/.
The repo copy `cases/<id>/project/` is the committed baseline snapshot; write-back
results are recorded as verify.json + netlist_verified.net (not by overwriting the baseline).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from typing import Any, Dict, List, Optional

from .lceda import Lceda
from .util import dump_json, now_stamp

PROJECTS_DIR = os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects")

_READ_JS = r"""
const comps = await eda.sch_PrimitiveComponent.getAll();
const out = [];
for (const c of comps) {
  const ref = c.getState_Designator();
  if (!ref) continue;
  const op = c.getState_OtherProperty() || {};
  out.push({ref: ref, value: (op["Value"] === undefined ? null : op["Value"]), type: op["Type"] || ""});
}
return out;
"""

_WRITE_JS = r"""
const a = __CLI__.args || {};
const changes = a.changes || {};
const comps = await eda.sch_PrimitiveComponent.getAll();
const out = {changed: [], missing: []};
const seen = {};
for (const c of comps) {
  const ref = c.getState_Designator();
  if (!ref || !(ref in changes)) continue;
  const op = Object.assign({}, c.getState_OtherProperty() || {});
  const before = op["Value"];
  op["Value"] = changes[ref];
  const ap = c.toAsync();
  await ap.setState_OtherProperty(op);
  await ap.done();
  seen[ref] = true;
  if (!out.changed.some(x => x.ref === ref)) out.changed.push({ref: ref, before: before, after: changes[ref]});
}
for (const ref of Object.keys(changes)) { if (!seen[ref]) out.missing.push(ref); }
return out;
"""


def project_dir(case: Dict[str, Any]) -> str:
    return os.path.join(PROJECTS_DIR, case["friendly"])


def eprj_path(case: Dict[str, Any]) -> str:
    return os.path.join(project_dir(case), case["friendly"] + ".eprj3")


def manifest(dirpath: str) -> Dict[str, str]:
    """sha256 per file (relative path -> hex digest)."""
    out: Dict[str, str] = {}
    for dp, _dns, fns in os.walk(dirpath):
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, dirpath).replace("\\", "/")
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def snapshot(case: Dict[str, Any], cases_dir: str, runs_dir: str, tag: str = "") -> Dict[str, Any]:
    src = project_dir(case)
    if not os.path.isdir(src):
        raise RuntimeError(f"project dir not found: {src}")
    name = case["id"] + "_" + now_stamp() + (("_" + tag) if tag else "")
    dst = os.path.join(runs_dir, "snapshots", name)
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    mf = manifest(dst)
    dump_json(os.path.join(dst, "snapshot.json"),
              {"case": case["id"], "taken": now_stamp(), "tag": tag, "files": mf})
    return {"snapshot": dst, "name": name, "files": len(mf), "manifest": mf}


def rollback(case: Dict[str, Any], snapshot_dir: str, cases_dir: str, runs_dir: str) -> Dict[str, Any]:
    """Restore the LCEDA project from a snapshot **in place**.

    We deliberately avoid deleting the project directory (shutil.rmtree): on Windows the
    directory may be watched by the editor and sandboxed environments may redirect
    deletes to the recycle bin, which can fail.  Instead we overwrite every file from the
    snapshot and remove only the extra files one by one.
    """
    if not os.path.isdir(snapshot_dir):
        raise RuntimeError(f"snapshot not found: {snapshot_dir}")
    dst = project_dir(case)
    os.makedirs(dst, exist_ok=True)
    snap_files = manifest(snapshot_dir)
    snap_files.pop("snapshot.json", None)
    for rel in snap_files:
        s = os.path.join(snapshot_dir, rel)
        d = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copy2(s, d)
    for rel in list(manifest(dst)):
        if rel == "snapshot.json" or rel in snap_files:
            continue
        try:
            os.remove(os.path.join(dst, rel))
        except OSError:
            pass
    for dp, _dns, _fns in os.walk(dst, topdown=False):
        if os.path.abspath(dp) == os.path.abspath(dst):
            continue
        try:
            if not os.listdir(dp):
                os.rmdir(dp)
        except OSError:
            pass
    cur = manifest(dst)
    cur.pop("snapshot.json", None)
    ok = (cur == snap_files)
    return {"ok": ok, "snapshot": snapshot_dir, "files": len(cur), "checksum_match": ok}


def fmt_ohm(v: float) -> str:
    v = float(v)
    if v >= 1e6:
        s = f"{v / 1e6:.6g}M"
    elif v >= 1e3:
        s = f"{v / 1e3:.6g}k"
    else:
        s = f"{v:.6g}"
    return s + "\u03a9"


def fmt_farad(v: float) -> str:
    v = float(v)
    for suf, sc in (("F", 1.0), ("mF", 1e-3), ("uF", 1e-6), ("nF", 1e-9), ("pF", 1e-12)):
        if abs(v) >= sc * 0.9995:
            return f"{v / sc:.6g}{suf}"
    return f"{v:.6g}F"


def fmt_henry(v: float) -> str:
    v = float(v)
    for suf, sc in (("H", 1.0), ("mH", 1e-3), ("uH", 1e-6), ("nH", 1e-9)):
        if abs(v) >= sc * 0.9995:
            return f"{v / sc:.6g}{suf}"
    return f"{v:.6g}H"


def value_text(kind: str, v: float) -> str:
    if kind == "R":
        return fmt_ohm(v)
    if kind == "C":
        return fmt_farad(v)
    if kind == "L":
        return fmt_henry(v)
    return f"{float(v):.6g}"


def _kind_of(ref: str, typ: str = "") -> str:
    if ref.startswith("R") or "\u7535\u963b" in typ:
        return "R"
    if ref.startswith("C") or "\u7535\u5bb9" in typ:
        return "C"
    if ref.startswith("L") or "\u7535\u611f" in typ:
        return "L"
    return "?"


def export_netlist(case: Dict[str, Any]) -> str:
    """Open the project fresh, activate the schematic page, return the Protel netlist text."""
    lc = Lceda()
    sid = lc.open(eprj_path(case), headless=True)
    try:
        lc.activate(sid, timeout_ms=120000)
        nl = lc.invoke_file(sid, "export_netlist.js", {"name": case["id"]}, timeout_ms=120000)
        return nl["text"]
    finally:
        lc.close(sid, destroy=True)


def apply_values(case: Dict[str, Any], values: Dict[str, float], cases_dir: Optional[str] = None) -> Dict[str, Any]:
    """Write component values (ref -> number) into the LCEDA project via API, save, export netlist."""
    lc = Lceda()
    sid = lc.open(eprj_path(case), headless=True)
    try:
        lc.activate(sid)
        comps = lc.invoke(sid, code=_READ_JS).get("value") or []
        info = {c["ref"]: c for c in comps}
        changes: Dict[str, str] = {}
        missing: List[str] = []
        for ref, v in (values or {}).items():
            c = info.get(ref)
            if not c:
                missing.append(ref)
                continue
            kind = _kind_of(ref, c.get("type", ""))
            if kind == "?":
                kind = "C" if abs(float(v)) < 1e-3 else "R"
            changes[ref] = value_text(kind, float(v))
        if changes:
            res = lc.invoke(sid, code=_WRITE_JS, args={"changes": changes}).get("value") or {}
            changed = res.get("changed", [])
            missing += res.get("missing", [])
        else:
            changed = []
        lc.save(sid)
        nl = lc.invoke_file(sid, "export_netlist.js", {"name": case["id"]})
        text = nl["text"]
    finally:
        lc.close(sid, destroy=True)
    return {"changed": changed, "missing": missing, "netlist_chars": len(text),
            "netlist": text}
