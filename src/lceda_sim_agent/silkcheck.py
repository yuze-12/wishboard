# -*- coding: utf-8 -*-
"""Silkscreen-over-pad check from Gerber files (M5 丝印).

LCEDA's JS API does not expose a component's silkscreen primitives (they live inside the footprint),
so the check runs on the exported Gerber: silkscreen strokes (GTO/GBO: D01 draws with circular
apertures, D03 flashes, arcs) are tested against the solder-mask openings (GTS/GBS flashes, D03).
Any overlap means silkscreen ink lands on an exposed pad (the mask opening has no soldermask to
stop it) -> DFM warning with sample coordinates.

Pure python (no shapely needed in dfm).  Supports RS-274X with leading-zero omitted absolute
coordinates (FSLAX..Y..), mm/inch, C/R/O/P/RoundRect apertures, linear draws, arcs (G02/G03 sampled
every <=10 deg) and G36/G37 regions (bbox).
"""
from __future__ import annotations

import math
import os
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

_TOK = re.compile(r"([A-Z])([+-]?\d+)")
_ADD = re.compile(r"%ADD(\d+)([A-Za-z_][A-Za-z0-9_]*)(?:,([^%*]+))?\*%")
_FS = re.compile(r"%FS([LT])[AI]X(\d)(\d)Y(\d)(\d)\*%")

INF = float("inf")


def _aperture_extent(name: str, params: List[float], unit: float) -> Tuple[float, float]:
    """Return (w, h, radius) in mm for an aperture definition (bbox + stroke radius)."""
    n = name.upper()
    if n == "C":
        d = (params[0] if params else 0.0) * unit
        return d, d, d / 2.0
    if n in ("R", "O"):
        w = (params[0] if len(params) > 0 else 0.0) * unit
        h = (params[1] if len(params) > 1 else (params[0] if params else 0.0)) * unit
        return w, h, max(w, h) / 2.0
    if n == "P":
        d = (params[0] if params else 0.0) * unit
        return d, d, d / 2.0
    if n == "ROUNDRECT" and len(params) >= 5:
        stroke = params[0]
        xs = [abs(v) for v in params[1::2]]
        ys = [abs(v) for v in params[2::2]]
        w = (2 * max(xs) + stroke) * unit if xs else 0.0
        h = (2 * max(ys) + stroke) * unit if ys else 0.0
        return w, abs(w), max(w, h) / 2.0
    # unknown macro: conservative bbox from the largest parameter
    mx = max([abs(v) for v in params] or [0.0])
    return 2 * mx * unit, 2 * mx * unit, mx * unit


def parse_gerber(text: str) -> Optional[Dict[str, Any]]:
    """Parse one Gerber file -> {flashes, segments, bbox}.  None when no format spec is found."""
    m = _FS.search(text or "")
    if not m:
        return None
    xd, yd = int(m.group(2)), int(m.group(4))
    sx, sy = 10.0 ** (-xd), 10.0 ** (-yd)
    unit = 25.4 if "%MOIN*%" in text else 1.0

    apertures: Dict[int, Dict[str, float]] = {}
    for num, name, params_s in _ADD.findall(text):
        ps: List[float] = []
        if params_s:
            for chunk in params_s.split("X"):
                try:
                    ps.append(float(chunk))
                except ValueError:
                    pass
        w, h, r = _aperture_extent(name, ps, unit)
        apertures[int(num)] = {"w": w, "h": h, "r": r}

    body = re.sub(r"%[^%]*%", "", text)
    flashes: List[Tuple[float, float, float, float]] = []          # (x, y, w, h) mm
    segments: List[Tuple[float, float, float, float, float]] = []  # (x1, y1, x2, y2, r) mm
    bbox = [INF, INF, -INF, -INF]

    def _grow(x: float, y: float) -> None:
        if x < bbox[0]: bbox[0] = x
        if y < bbox[1]: bbox[1] = y
        if x > bbox[2]: bbox[2] = x
        if y > bbox[3]: bbox[3] = y

    cur_x = cur_y = 0.0      # mm
    raw_x = raw_y = 0        # raw ints (modal)
    ap: Optional[Dict[str, float]] = None
    interp = 1               # 1 linear, 2 cw, 3 ccw
    in_region = False
    region_pts: List[Tuple[float, float]] = []

    for cmd in body.split("*"):
        cmd = cmd.strip()
        if not cmd or cmd.startswith("G04"):
            continue
        toks = _TOK.findall(cmd)
        if not toks:
            continue
        g = None
        d = None
        nx, ny, ii, jj = raw_x, raw_y, None, None
        has_x = has_y = False
        for k, v in toks:
            if k == "G":
                g = int(v)
            elif k == "D":
                d = int(v)
            elif k == "X":
                nx = int(v); has_x = True
            elif k == "Y":
                ny = int(v); has_y = True
            elif k == "I":
                ii = int(v)
            elif k == "J":
                jj = int(v)
        if g in (1, 2, 3):
            interp = g
        elif g == 36:
            in_region = True
            region_pts = []
        elif g == 37:
            in_region = False
            if region_pts:
                xs = [p[0] for p in region_pts]; ys = [p[1] for p in region_pts]
                flashes.append((sum(xs) / len(xs), sum(ys) / len(ys), max(xs) - min(xs), max(ys) - min(ys)))
                for x, y in region_pts:
                    _grow(x, y)
            region_pts = []
        if d is None:
            continue
        if d >= 10:
            ap = apertures.get(d)
            continue
        x = nx * sx * unit
        y = ny * sy * unit
        if has_x or has_y:
            raw_x, raw_y = nx, ny
        if d == 3:  # flash
            if ap:
                flashes.append((x, y, ap["w"], ap["h"]))
                _grow(x - ap["w"] / 2, y - ap["h"] / 2)
                _grow(x + ap["w"] / 2, y + ap["h"] / 2)
            cur_x, cur_y = x, y
        elif d == 2:  # move
            cur_x, cur_y = x, y
            if in_region:
                region_pts.append((x, y))
        elif d == 1:  # draw
            if in_region:
                region_pts.append((x, y))
            elif ap:
                r = ap["r"]
                if interp in (2, 3) and ii is not None and jj is not None:
                    cx = cur_x + ii * sx * unit
                    cy = cur_y + jj * sy * unit
                    rad = math.hypot(cur_x - cx, cur_y - cy)
                    a1 = math.atan2(cur_y - cy, cur_x - cx)
                    a2 = math.atan2(y - cy, x - cx)
                    if interp == 3:  # ccw
                        delta = a2 - a1
                        while delta <= 0:
                            delta += 2 * math.pi
                    else:
                        delta = a2 - a1
                        while delta >= 0:
                            delta -= 2 * math.pi
                    steps = max(2, int(math.ceil(abs(delta) / (math.pi / 18.0))))
                    px, py = cur_x, cur_y
                    for k in range(1, steps + 1):
                        a = a1 + delta * k / steps
                        qx, qy = cx + rad * math.cos(a), cy + rad * math.sin(a)
                        segments.append((px, py, qx, qy, r))
                        _grow(qx, qy)
                        px, py = qx, qy
                else:
                    segments.append((cur_x, cur_y, x, y, r))
                    _grow(cur_x, cur_y); _grow(x, y)
            cur_x, cur_y = x, y
    return {"flashes": flashes, "segments": segments, "bbox": bbox,
            "strokes": len(segments) + len(flashes), "openings": len(flashes)}


def _seg_intersects_rect(x1: float, y1: float, x2: float, y2: float,
                         rx0: float, ry0: float, rx1: float, ry1: float) -> bool:
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rx0), (dx, rx1 - x1), (-dy, y1 - ry0), (dy, ry1 - y1)):
        if abs(p) < 1e-12:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                if t > t1:
                    return False
                if t > t0:
                    t0 = t
            else:
                if t < t0:
                    return False
                if t < t1:
                    t1 = t
    return True


def _pt_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    if L2 <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _pt_rect_dist(px: float, py: float, rx0: float, ry0: float, rx1: float, ry1: float) -> float:
    dx = max(rx0 - px, 0.0, px - rx1)
    dy = max(ry0 - py, 0.0, py - ry1)
    return math.hypot(dx, dy)


def _seg_rect_dist(x1: float, y1: float, x2: float, y2: float,
                   rx0: float, ry0: float, rx1: float, ry1: float) -> float:
    if _seg_intersects_rect(x1, y1, x2, y2, rx0, ry0, rx1, ry1):
        return 0.0
    d = min(_pt_rect_dist(x1, y1, rx0, ry0, rx1, ry1), _pt_rect_dist(x2, y2, rx0, ry0, rx1, ry1))
    for cx, cy in ((rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)):
        d = min(d, _pt_seg_dist(cx, cy, x1, y1, x2, y2))
    return d


def _overlaps(silk: Dict[str, Any], mask: Dict[str, Any], tol_mm: float = 0.02,
              max_samples: int = 6) -> Dict[str, Any]:
    openings = [(x - w / 2, y - h / 2, x + w / 2, y + h / 2) for (x, y, w, h) in mask["flashes"]]
    hits = 0
    samples: List[Tuple[float, float]] = []
    for (x1, y1, x2, y2, r) in silk["segments"]:
        hit = False
        for (rx0, ry0, rx1, ry1) in openings:
            if _seg_rect_dist(x1, y1, x2, y2, rx0, ry0, rx1, ry1) < r - tol_mm:
                hit = True
                break
        if hit:
            hits += 1
            if len(samples) < max_samples:
                samples.append((round((x1 + x2) / 2, 2), round((y1 + y2) / 2, 2)))
    for (fx, fy, fw, fh) in silk["flashes"]:
        r = max(fw, fh) / 2.0
        for (rx0, ry0, rx1, ry1) in openings:
            if _pt_rect_dist(fx, fy, rx0, ry0, rx1, ry1) < r - tol_mm:
                hits += 1
                if len(samples) < max_samples:
                    samples.append((round(fx, 2), round(fy, 2)))
                break
    return {"overlaps": hits, "samples": samples}


def analyze_zip(zip_path: str, tol_mm: float = 0.02) -> Optional[Dict[str, Any]]:
    """Check silkscreen vs solder-mask openings for top and bottom side of a Gerber zip."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()

            def _read(ext: str) -> Optional[str]:
                for n in names:
                    if os.path.splitext(n)[1].upper().lstrip(".") == ext and not n.endswith("/"):
                        try:
                            return z.read(n).decode("utf-8", errors="ignore")
                        except Exception:  # noqa: BLE001
                            return None
                return None

            out: Dict[str, Any] = {"top": None, "bottom": None, "overlaps": 0,
                                   "strokes": 0, "openings": 0, "samples": []}
            any_ok = False
            for side, silk_ext, mask_ext in (("top", "GTO", "GTS"), ("bottom", "GBO", "GBS")):
                st, mt = _read(silk_ext), _read(mask_ext)
                if not st or not mt:
                    continue
                silk = parse_gerber(st)
                mask = parse_gerber(mt)
                if silk is None or mask is None:
                    continue
                any_ok = True
                ov = _overlaps(silk, mask, tol_mm=tol_mm)
                side_res = {"strokes": silk["strokes"], "segments": len(silk["segments"]),
                            "flashes": len(silk["flashes"]), "openings": len(mask["flashes"]),
                            "overlaps": ov["overlaps"], "samples": ov["samples"]}
                out[side] = side_res
                out["overlaps"] += ov["overlaps"]
                out["strokes"] += silk["strokes"]
                out["openings"] += len(mask["flashes"])
                if len(out["samples"]) < 6:
                    out["samples"] += ov["samples"][: 6 - len(out["samples"])]
            return out if any_ok else None
    except Exception:  # noqa: BLE001
        return None


def analyze_fab_dir(fab_dir: str, tol_mm: float = 0.02) -> Optional[Dict[str, Any]]:
    """Find the Gerber zip under <fab_dir>/gerber and analyze it."""
    import glob
    for z in sorted(glob.glob(os.path.join(fab_dir, "gerber", "*.zip"))):
        r = analyze_zip(z, tol_mm=tol_mm)
        if r is not None:
            return r
    return None