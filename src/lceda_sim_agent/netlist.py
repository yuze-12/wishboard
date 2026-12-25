# -*- coding: utf-8 -*-
"""Protel 2.0 netlist (exported by lceda-pro) -> circuit IR."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

_SUFFIX = {
    "p": 1e-12, "n": 1e-9, "u": 1e-6, "\u00b5": 1e-6, "m": 1e-3,
    "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "R": 1.0, "r": 1.0, "": 1.0,
}


def parse_value(text: Optional[str]) -> Optional[float]:
    """Parse values like '10kOhm', '100nF', '47R', '4.7uH' into base units."""
    if text is None:
        return None
    t = str(text).strip().replace(" ", "")
    if not t:
        return None
    t = t.replace("\u03a9", "").replace("ohm", "").replace("OHM", "")
    m = re.match(r"^([0-9]*\.?[0-9]+(?:[eE][-+]?\d+)?)\s*([pnu\u00b5mkKMGRr]?)", t)
    if not m:
        return None
    num = float(m.group(1))
    return num * _SUFFIX.get(m.group(2) or "", 1.0)


def _split_blocks(head: str) -> List[List[str]]:
    """Split the component section into blocks delimited by lines that are exactly '[' and ']'."""
    blocks: List[List[str]] = []
    cur: Optional[List[str]] = None
    for line in head.splitlines():
        s = line.strip()
        if s == "[":
            cur = []
        elif s == "]" and cur is not None:
            blocks.append(cur)
            cur = None
        elif cur is not None:
            cur.append(line.rstrip("\r"))
    return blocks


def _parse_components(head: str) -> List[Dict[str, str]]:
    comps: List[Dict[str, str]] = []
    for raw in _split_blocks(head):
        lines = list(raw)
        while lines and lines[-1].strip() in ("", "*"):
            lines.pop()
        kv: Dict[str, str] = {}
        i = 0
        while i < len(lines):
            key = lines[i].strip()
            val = lines[i + 1].strip() if i + 1 < len(lines) else ""
            if key:
                kv[key] = val
            i += 2
        ref = kv.get("DESIGNATOR") or kv.get("Designator")
        if not ref:
            continue
        comps.append({
            "ref": ref,
            "mpn": kv.get("Manufacturer Part") or kv.get("PARTTYPE") or "",
            "lcsc": kv.get("Supplier Part") or "",
            "footprint": kv.get("FOOTPRINT") or kv.get("Supplier Footprint") or "",
            "value": kv.get("Value") or "",
            "parttype": kv.get("PARTTYPE") or "",
            "description": kv.get("DESCRIPTION") or kv.get("LCSC Part Name") or "",
        })
    return comps


def _parse_nets(tail: str) -> Dict[str, List[Dict[str, str]]]:
    nets: Dict[str, List[Dict[str, str]]] = {}
    for m in re.finditer(r"\(\s*\r?\n([^\r\n]+)\r?\n([\s\S]*?)\r?\n\)", tail):
        name = m.group(1).strip()
        pins: List[Dict[str, str]] = []
        for line in m.group(2).splitlines():
            tok = line.strip().split()
            if not tok or "-" not in tok[0]:
                continue
            ref, pin = tok[0].rsplit("-", 1)
            pins.append({
                "ref": ref,
                "pin": pin,
                "pin_name": tok[1] if len(tok) > 1 else "",
                "type": tok[2] if len(tok) > 2 else "",
            })
        nets[name] = pins
    return nets


def parse_protel(text: str) -> Dict[str, Any]:
    """Parse a Protel 2.0 netlist into {components, nets}."""
    idx = text.rfind("]")
    if idx < 0:
        raise ValueError("netlist has no component section terminator ']'")
    # keep the final ']' so the last component block is terminated properly
    return {
        "components": _parse_components(text[: idx + 1]),
        "nets": _parse_nets(text[idx + 1:]),
    }


def build_ir(case_id: str, text: str) -> Dict[str, Any]:
    """Build the circuit IR: components with their pin->net map plus nets."""
    p = parse_protel(text)
    pin_map: Dict[str, Dict[str, str]] = {}
    for net, pins in p["nets"].items():
        for x in pins:
            pin_map.setdefault(x["ref"], {})[x["pin"]] = net
    comps = []
    for c in p["components"]:
        cc = dict(c)
        cc["pins"] = pin_map.get(c["ref"], {})
        comps.append(cc)
    return {"case": case_id, "components": comps, "nets": p["nets"]}


def load_ir(case_dir: str, case_id: str) -> Dict[str, Any]:
    path = os.path.join(case_dir, "netlist.net")
    with open(path, encoding="utf-8") as f:
        return build_ir(case_id, f.read())
