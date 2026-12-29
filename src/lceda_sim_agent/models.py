# -*- coding: utf-8 -*-
"""Component -> SPICE model mapping (LCSC part / MPN / footprint based).

Explicit rules first, then conservative heuristics. Anything not recognised is
reported in `unmapped` (never silently dropped).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .netlist import parse_value

# 8-pin dual op-amp pinout (standard: 1=OUTA 2=INA- 3=INA+ 4=V- 5=INB+ 6=INB- 7=OUTB 8=V+)
DUAL_OPAMP_PINS = {
    "A": {"out": "1", "inn": "2", "inp": "3"},
    "B": {"inp": "5", "inn": "6", "out": "7"},
    "vcc": "8",
    "vee": "4",
}
# single op-amp pinout (1/5 offset-null, 2=IN- 3=IN+ 4=V- 6=OUT 7=V+)
SINGLE_OPAMP_PINS = {"inn": "2", "inp": "3", "vee": "4", "out": "6", "vcc": "7"}

# LCSC id -> op-amp model name
OPAMP_BY_LCSC = {
    "C7426": "NE5532",
    "C2058448": "NE5532",
    "C9900016784": "NE5532",
    "C529228": "TL072",
}
OPAMP_DUAL_BY_MPN = ("NE5532", "TL072", "TL082", "LM358", "LM2904")
OPAMP_SINGLE_BY_MPN = ("OP07",)


def map_component(c: Dict[str, Any], device_models: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Map one IR component. Returns a dict with `kind` ('unmapped' if unknown).

    device_models: optional {ref: {"model": name, "pins": [pin, ...], "text": ".subckt ..."}} from a
    design spec; a ref listed there is simulated as a subcircuit X-instance (nodes in `pins` order).
    """
    ref = c.get("ref", "")
    lcsc = c.get("lcsc", "")
    mpn = c.get("mpn", "") or ""
    fp = c.get("footprint", "") or ""
    desc = c.get("description", "") or ""
    val_raw = c.get("value", "") or ""
    up = (mpn or val_raw).upper()

    item: Dict[str, Any] = {
        "ref": ref, "lcsc": lcsc, "mpn": mpn, "value_raw": val_raw,
        "footprint": fp, "kind": "unmapped", "model": "", "value": None,
    }

    dm = (device_models or {}).get(ref)
    if dm and dm.get("model") and dm.get("pins"):
        item.update(kind="subckt", model=str(dm["model"]), pin_order=[str(x) for x in dm["pins"]])
        return item

    # --- op-amps -----------------------------------------------------------
    if lcsc in OPAMP_BY_LCSC or any(up.startswith(p) for p in OPAMP_DUAL_BY_MPN):
        item.update(kind="opamp_dual", model=OPAMP_BY_LCSC.get(lcsc) or _dual_model(mpn),
                    pins=DUAL_OPAMP_PINS)
        return item
    if any(up.startswith(p) for p in OPAMP_SINGLE_BY_MPN):
        item.update(kind="opamp_single", model="OP07", pins=SINGLE_OPAMP_PINS)
        return item

    # --- passives ----------------------------------------------------------
    if fp.upper().startswith("R") or "\u7535\u963b" in desc or ref.startswith("R"):
        v = parse_value(val_raw)
        if v is not None:
            item.update(kind="R", model="R", value=v)
            return item
    if fp.upper().startswith("C") or "\u5bb9\u503c" in desc or ref.startswith("C"):
        v = parse_value(val_raw)
        if v is not None:
            item.update(kind="C", model="C", value=v)
            return item
    if fp.upper().startswith("L") or "\u7535\u611f" in desc or ref.startswith("L"):
        v = parse_value(val_raw)
        if v is not None:
            item.update(kind="L", model="L", value=v)
            return item

    # --- discretes ---------------------------------------------------------
    if ref.startswith("D") or fp.upper().startswith("D") or "\u4e8c\u6781\u7ba1" in desc:
        item.update(kind="diode", model="DIDEAL", pins={"a": "1", "k": "2"})
        return item
    if ref.startswith("Q") or fp.upper().startswith("SOT") or "\u4e09\u6781\u7ba1" in desc or "\u6676\u4f53\u7ba1" in desc:
        item.update(kind="bjt", model="QNPN", pins={"c": "1", "b": "2", "e": "3"})
        return item

    return item


def _dual_model(mpn: str) -> str:
    up = mpn.upper()
    if up.startswith("TL07") or up.startswith("TL08"):
        return "TL072"
    if up.startswith("LM358") or up.startswith("LM2904"):
        return "NE5532"
    return "NE5532"


def map_ir(ir: Dict[str, Any], device_models: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Map every component of an IR; returns items, counts, unmapped list and notes."""
    items: List[Dict[str, Any]] = []
    unmapped: List[Dict[str, str]] = []
    notes: List[str] = []
    for c in ir.get("components", []):
        it = map_component(c, device_models)
        items.append(it)
        if it["kind"] == "unmapped":
            unmapped.append({"ref": it["ref"], "mpn": it["mpn"], "lcsc": it["lcsc"],
                             "value": it["value_raw"], "footprint": it["footprint"]})
        elif it["kind"] == "opamp_dual":
            nets = c.get("pins", {})
            b_pins = [DUAL_OPAMP_PINS["B"][k] for k in ("inp", "inn", "out")]
            if not any(nets.get(p) for p in b_pins):
                notes.append(f"{it['ref']}: unit B (pins 5/6/7) not connected -> skipped in simulation")
    return {
        "case": ir.get("case", ""),
        "mapped": len(items) - len(unmapped),
        "total": len(items),
        "unmapped": unmapped,
        "notes": notes,
        "items": items,
    }
