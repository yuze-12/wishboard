# -*- coding: utf-8 -*-
"""GND copper pour planner (M5).

LCEDA's own plane rebuild (`pcb_PrimitivePour.rebuildCopperRegionsByLayer` / `rebuildAllCopperRegions`)
returns no fills in headless mode, so the pour polygon is computed here from the geometry dump
(`pcb_inspect.js`) with shapely: board rectangle (inset by edge clearance) minus clearances around
all other-net copper (pads / vias / tracks on the pour layer + through-hole pads & NPTH holes).
The result is written back by `pcb_pour.js` as one solid copper Fill primitive per polygon
(`pcb_PrimitiveFill.create(layer, complexPolygon, net, 0, 10, false)`, nonzero fill with holes).

A bottom-layer GND pour is only useful if it actually connects to the GND net: if the board has
no GND via / through-hole GND pad, we add 1-2 GND stitching vias on a top-layer GND track
(picked where a via keeps clearance to every other-net object).  The JS stage re-runs DRC and
rolls the whole pour back if anything fails, so a failed pour never dirties the board.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

MIL_PER_MM = 1000.0 / 25.4
MM_PER_MIL = 0.0254


def _area_mm2(g) -> float:
    return float(g.area) * MM_PER_MIL * MM_PER_MIL


def _ring(coords) -> List[Any]:
    """Shapely ring -> LCEDA free-form 'L' path source.  Must be CLOSED (repeat the first point),
    otherwise pcb_PrimitiveFill.create throws on an open path."""
    pts: List[Tuple[float, float]] = []
    for x, y in coords:
        p = (round(float(x), 3), round(float(y), 3))
        if not pts or p != pts[-1]:
            pts.append(p)
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    arr: List[Any] = [pts[0][0], pts[0][1], "L"]
    for x, y in pts[1:]:
        arr += [x, y]
    return arr


def _pad_box(p: Dict[str, Any]):
    from shapely.geometry import box
    w, h = float(p["w"]), float(p["h"])
    if abs(float(p.get("rotation") or 0)) % 180.0 > 1e-6:
        w, h = h, w
    return box(p["x"] - w / 2, p["y"] - h / 2, p["x"] + w / 2, p["y"] + h / 2)


def plan_pour(insp: Dict[str, Any], net: str = "GND", layer: int = 2,
              clearance_mm: float = 0.3, edge_mm: float = 0.35, min_area_mm2: float = 0.8,
              via_diameter_mil: float = 24.0, via_hole_mil: float = 12.0,
              max_vias: int = 2, max_polygons: int = 4) -> Dict[str, Any]:
    """Plan a GND pour on `layer` from a pcb_inspect.js dump.  Returns {ok, reason, fills, vias, stats}."""
    try:
        from shapely.geometry import LineString, Point, Polygon, MultiPolygon, box
        from shapely.geometry.polygon import orient
        from shapely.ops import unary_union
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": f"shapely not available: {e}", "fills": [], "vias": [], "stats": {}}

    board = insp.get("board")
    if not board:
        return {"ok": False, "reason": "no board outline", "fills": [], "vias": [], "stats": {}}
    net_up = str(net or "").upper()
    clr = float(clearance_mm) * MIL_PER_MM
    edge = float(edge_mm) * MIL_PER_MM
    x0, y0, x1, y1 = float(board["x0"]), float(board["y0"]), float(board["x1"]), float(board["y1"])
    region = box(x0 + edge, y0 + edge, x1 - edge, y1 - edge)
    if region.is_empty or region.area <= 0:
        return {"ok": False, "reason": "board too small for pour", "fills": [], "vias": [], "stats": {}}

    obs = []
    for p in insp.get("pads") or []:
        if str(p.get("net") or "").upper() == net_up:
            continue
        if int(p.get("layer") or 0) not in (int(layer), 12):
            continue
        obs.append(_pad_box(p).buffer(clr, join_style=1, quad_segs=4))
    for v in insp.get("vias") or []:
        if str(v.get("net") or "").upper() == net_up:
            continue
        obs.append(Point(v["x"], v["y"]).buffer(float(v["diameter"]) / 2 + clr, quad_segs=10))
    for l in insp.get("lines") or []:
        if int(l.get("layer") or 0) != int(layer):
            continue
        if str(l.get("net") or "").upper() == net_up:
            continue
        rr = float(l.get("width") or 10) / 2 + clr
        obs.append(LineString([(l["x1"], l["y1"]), (l["x2"], l["y2"])]).buffer(rr, quad_segs=8))
    obs_union = unary_union(obs) if obs else None
    geom = region.difference(obs_union) if obs_union is not None else region

    # ---- GND copper that exists already on the pour layer (a polygon touching it is connected)
    conn = []
    for p in insp.get("pads") or []:
        if str(p.get("net") or "").upper() != net_up:
            continue
        if int(p.get("layer") or 0) not in (int(layer), 12):
            continue
        conn.append(_pad_box(p))
    for v in insp.get("vias") or []:
        if str(v.get("net") or "").upper() == net_up:
            conn.append(Point(v["x"], v["y"]).buffer(float(v["diameter"]) / 2, quad_segs=8))
    for l in insp.get("lines") or []:
        if int(l.get("layer") or 0) == int(layer) and str(l.get("net") or "").upper() == net_up:
            conn.append(LineString([(l["x1"], l["y1"]), (l["x2"], l["y2"])]).buffer(
                float(l.get("width") or 10) / 2, quad_segs=6))
    conn_union = unary_union(conn) if conn else None

    polys_all = []
    if isinstance(geom, Polygon):
        geom = MultiPolygon([geom])
    for g in getattr(geom, "geoms", []):
        if _area_mm2(g) >= float(min_area_mm2):
            polys_all.append(orient(g, 1.0))       # exterior CCW, holes CW (nonzero winding)
    polys_all.sort(key=lambda g: -g.area)
    dropped_islands = 0
    if conn_union is not None:
        # only keep polygon(s) that touch existing GND copper on this layer (isolated islands -> DRC No Connection)
        polys = [g for g in polys_all if g.intersects(conn_union)]
        dropped_islands = len(polys_all) - len(polys)
    else:
        polys = list(polys_all)                    # will be tied to GND by the stitching via(s) below
    if not polys:
        return {"ok": False, "reason": "no connected pour polygon (GND copper on pour layer is unreachable)",
                "fills": [], "vias": [], "stats": {"islands_dropped": dropped_islands}}
    polys = polys[:int(max_polygons)]

    # ---- stitching vias (only needed when nothing on the pour layer is already GND)
    vias: List[Dict[str, Any]] = []
    rv = float(via_diameter_mil) / 2.0
    stitch_note = "existing GND copper on layer"
    if not conn:
        from shapely.prepared import prep
        prepared = [prep(g) for g in polys]
        # candidates: points on top-layer GND tracks (inside the pour)
        cand_pts: List[Tuple[float, float]] = []
        for l in insp.get("lines") or []:
            if int(l.get("layer") or 0) != 1 or str(l.get("net") or "").upper() != net_up:
                continue
            xa, ya, xb, yb = float(l["x1"]), float(l["y1"]), float(l["x2"]), float(l["y2"])
            for t in (0.5, 0.25, 0.75):
                cand_pts.append((xa + (xb - xa) * t, ya + (yb - ya) * t))
        if not cand_pts:
            return {"ok": False, "reason": "GND pour would be unconnected: no GND via/pad on layer and no GND track to stitch to",
                    "fills": [], "vias": [], "stats": {"islands_dropped": dropped_islands}}
        picked: List[Tuple[float, float]] = []
        for (px, py) in cand_pts:
            if len(picked) >= int(max_vias):
                break
            pt = Point(px, py)
            if not any(pp.contains(pt) for pp in prepared):
                continue
            disk = pt.buffer(rv, quad_segs=8)
            if not region.contains(disk):
                continue
            if obs_union is not None and disk.intersects(obs_union):
                continue
            if any(((px - qx) ** 2 + (py - qy) ** 2) ** 0.5 < 100.0 for qx, qy in picked):  # >= 2.54 mm apart
                continue
            picked.append((px, py))
        if not picked:
            return {"ok": False, "reason": "GND pour would be unconnected: no free spot for a GND stitching via",
                    "fills": [], "vias": [], "stats": {"islands_dropped": dropped_islands}}
        vias = [{"x": round(px, 3), "y": round(py, 3), "hole": float(via_hole_mil), "diameter": float(via_diameter_mil)}
                for px, py in picked]
        stitch_note = f"{len(vias)} stitching via(s) on top GND track"

    fills = []
    for g in polys:
        outer = _ring(g.exterior.coords)
        holes = [_ring(r.coords) for r in g.interiors]
        fills.append({"outer": outer, "holes": holes})

    pour_area = sum(_area_mm2(g) for g in polys)
    board_area = (x1 - x0) * (y1 - y0) * MM_PER_MIL * MM_PER_MIL
    stats = {
        "layer": int(layer), "net": str(net), "clearance_mm": clearance_mm, "edge_mm": edge_mm,
        "board_area_mm2": round(board_area, 1), "pour_area_mm2": round(pour_area, 1),
        "coverage": round(pour_area / board_area, 3) if board_area else 0,
        "polygons": len(fills), "holes": sum(len(f["holes"]) for f in fills),
        "points": sum(len(f["outer"]) + sum(len(h) for h in f["holes"]) for f in fills),
        "islands_dropped": dropped_islands, "stitch": stitch_note,
    }
    return {"ok": True, "reason": "", "fills": fills, "vias": vias, "stats": stats}