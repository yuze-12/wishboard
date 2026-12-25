# -*- coding: utf-8 -*-
"""Metric functions on simulation data (W3).

AC metrics (complex vector y(f)):
  gain_at(freq) | db_at(freq) | phase_at(freq)
  peak_gain(band) | peak_db(band) | peak_freq(band) | bw3db(band) | q(band) | fc_3db(band)
TRAN metrics (real vector y(t), optional "window":[t0,t1], default last 20%):
  mean | rms | pp | amplitude | min | max | clip_frac(level) | value_at(t)
"""
from __future__ import annotations

import math
from typing import Any, Dict

import numpy as np


def _window(t, spec):
    w = spec.get("window")
    if w:
        return float(w[0]), float(w[1])
    t0, t1 = float(t[0]), float(t[-1])
    return t1 - 0.2 * (t1 - t0), t1


def _band(f, spec):
    b = spec.get("band")
    if b:
        return float(b[0]), float(b[1])
    return float(f[0]), float(f[-1])


def _ac_interp(f, y, freq):
    """Interpolate complex response y(f) at a scalar frequency on a log-f axis."""
    lf = np.log10(np.maximum(np.asarray(f, dtype=float), 1e-30))
    x = math.log10(max(float(freq), 1e-30))
    yy = np.asarray(y)
    return complex(np.interp(x, lf, yy.real), np.interp(x, lf, yy.imag))


def eval_metric(scale, vecs, spec):
    fn = spec.get("fn")
    vec = str(spec.get("vector", "")).lower()
    key = vec if vec in vecs else (f"v({vec})" if f"v({vec})" in vecs else None)
    if key is None:
        raise KeyError(f"vector {vec!r} not in result ({list(vecs)})")
    y = vecs[key]
    a = spec.get("analysis")

    if a == "ac":
        f = np.asarray(scale, dtype=float)
        y = np.asarray(y)
        mag = np.abs(y)
        lo, hi = _band(f, spec)
        mask = (f >= lo) & (f <= hi)
        if fn == "gain_at":
            return float(abs(_ac_interp(f, y, float(spec["freq"]))))
        if fn == "db_at":
            return float(20 * math.log10(max(abs(_ac_interp(f, y, float(spec["freq"]))), 1e-30)))
        if fn == "phase_at":
            return float(math.degrees(np.angle(_ac_interp(f, y, float(spec["freq"])))))
        if not mask.any():
            raise ValueError(f"empty band {lo}..{hi}")
        fm, mm = f[mask], mag[mask]
        ip = int(np.argmax(mm))
        pk, fpk = float(mm[ip]), float(fm[ip])
        if fn == "peak_gain":
            return pk
        if fn == "peak_db":
            return float(20 * math.log10(max(pk, 1e-30)))
        if fn in ("peak_freq", "f0"):
            return fpk
        if fn in ("bw3db", "q", "fc_3db"):
            half = pk / math.sqrt(2.0)
            i, j = ip, ip
            while i > 0 and mm[i - 1] >= half:
                i -= 1
            while j < len(mm) - 1 and mm[j + 1] >= half:
                j += 1
            if fn == "fc_3db":
                # first -3 dB crossing above the peak (low-pass corner); log-f interpolation
                if j >= len(mm) - 1:
                    return float("nan")
                y0, y1 = mm[j], mm[j + 1]
                t = (y0 - half) / (y0 - y1) if y0 != y1 else 0.0
                return float(fm[j] * (fm[j + 1] / fm[j]) ** t)
            bw = float(fm[j] - fm[i]) if j > i else float("nan")
            if fn == "bw3db":
                return bw
            return float(fpk / bw) if bw > 0 else float("nan")
        raise ValueError(f"unknown ac fn {fn!r}")

    if a == "tran":
        t = np.asarray(scale, dtype=float)
        y = np.asarray(y, dtype=float)
        if fn == "value_at":
            return float(np.interp(float(spec["t"]), t, y))
        t0, t1 = _window(t, spec)
        m = (t >= t0) & (t <= t1)
        if not m.any():
            raise ValueError(f"empty window {t0}..{t1}")
        seg = y[m]
        if fn == "mean":
            return float(seg.mean())
        if fn == "rms":
            return float(np.sqrt(np.mean(seg ** 2)))
        if fn == "pp":
            return float(seg.max() - seg.min())
        if fn == "amplitude":
            return float((seg.max() - seg.min()) / 2.0)
        if fn == "min":
            return float(seg.min())
        if fn == "max":
            return float(seg.max())
        if fn == "clip_frac":
            level = float(spec["level"])
            return float(np.mean(np.abs(seg) >= level))
        raise ValueError(f"unknown tran fn {fn!r}")

    raise ValueError(f"unsupported analysis {a!r}")


def compute_metrics(measures: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    errors: Dict[str, str] = {}
    for name, spec in (measures or {}).items():
        a = spec.get("analysis")
        if a not in data:
            errors[name] = f"analysis {a} not in run"
            continue
        scale, vecs = data[a]
        try:
            out[name] = eval_metric(scale, vecs, spec)
        except Exception as e:  # noqa: BLE001
            out[name] = None
            errors[name] = str(e)
    if errors:
        out["_errors"] = errors
    return out
