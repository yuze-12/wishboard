# -*- coding: utf-8 -*-
"""Tolerance Monte Carlo + one-at-a-time sensitivity (W4).

mc_spec.json
------------
{
  "case": "c3_sk_lpf_1k",
  "spec": "spec.json",
  "analyses": ["ac"],
  "params": {"R1": {"tol": 0.01}, "R2": {"tol": 0.01}, "C1": {"tol": 0.05}, "C2": {"tol": 0.05}},
  "n": 60, "seed": 7, "dist": "uniform",
  "constraints": ["fc_3db >= 615 and fc_3db <= 680", "gain_100 >= 0.95 and gain_100 <= 1.05"]
}
"""
from __future__ import annotations

import json
import math
import os
import random
import time
from typing import Any, Dict, List, Optional

import numpy as np

from . import engine
from .util import dump_json, now_stamp

_SAFE = {"abs": abs, "min": min, "max": max, "sqrt": math.sqrt}


def _check(expr: str, metrics: Dict[str, Any]) -> bool:
    env: Dict[str, Any] = {"__builtins__": {}}
    env.update(_SAFE)
    env.update({k: v for k, v in metrics.items() if isinstance(v, (int, float))})
    return bool(eval(expr, env))  # noqa: S307 - local spec, no builtins


def _sample(rng: random.Random, nominal: float, tol: float, dist: str) -> float:
    if dist == "gauss":
        sigma = abs(nominal) * tol / 3.0
        v = rng.gauss(nominal, sigma)
        return min(nominal + 3 * sigma, max(nominal - 3 * sigma, v))
    return nominal * (1.0 + rng.uniform(-tol, tol))


def _stats(vals: List[float]) -> Dict[str, float]:
    arr = np.asarray(vals, dtype=float)
    p05, p50, p95 = np.percentile(arr, [5, 50, 95])
    return {"mean": float(arr.mean()), "std": float(arr.std(ddof=1)) if len(arr) > 1 else 0.0,
            "min": float(arr.min()), "max": float(arr.max()),
            "p05": float(p05), "p50": float(p50), "p95": float(p95)}


def run_mc(case_id: str, cases_dir: str, runs_dir: str, spec_path: Optional[str] = None,
           n: Optional[int] = None, seed: Optional[int] = None, log=print,
           save: bool = True) -> Dict[str, Any]:
    mc_path = spec_path or os.path.join(cases_dir, case_id, "mc_spec.json")
    with open(mc_path, encoding="utf-8") as f:
        mcs = json.load(f)
    case, spec, ir, mapping = engine.load_bundle(cases_dir, case_id, mcs.get("spec", "spec.json"))
    measures = spec["measures"]
    analyses = mcs.get("analyses") or spec.get("analyses", ["ac"])
    params = mcs["params"]
    pnames = list(params)
    items = {it["ref"]: it for it in mapping["items"]}
    nominals: Dict[str, float] = {}
    for p in pnames:
        meta = params[p] or {}
        if "nominal" in meta:
            nominals[p] = float(meta["nominal"])
        elif p in items and items[p].get("value") is not None:
            nominals[p] = float(items[p]["value"])
        else:
            raise ValueError(f"mc spec: no nominal value for {p}")
    n = int(n if n is not None else mcs.get("n", 60))
    seed = int(seed if seed is not None else mcs.get("seed", 1))
    dist = str(mcs.get("dist", "uniform"))
    cons = list(mcs.get("constraints") or spec.get("constraints") or [])
    name = mcs.get("name") or case_id + "_mc"
    ac_cmd = mcs.get("ac_cmd") or spec.get("ac_cmd")
    t0 = time.time()

    # --- one-at-a-time sensitivity: relative metric change per relative param change
    base_m = engine.evaluate(ir, mapping, measures, analyses, ac_cmd=ac_cmd)
    oat: Dict[str, Dict[str, float]] = {}
    for p in pnames:
        tol = float(params[p].get("tol", 0.0))
        if tol <= 0:
            continue
        hi = dict(nominals); hi[p] = nominals[p] * (1.0 + tol)
        lo = dict(nominals); lo[p] = nominals[p] * (1.0 - tol)
        mh = engine.evaluate(ir, mapping, measures, analyses, hi, ac_cmd=ac_cmd)
        ml = engine.evaluate(ir, mapping, measures, analyses, lo, ac_cmd=ac_cmd)
        sens = {}
        for k, v0 in base_m.items():
            if isinstance(v0, (int, float)) and v0 not in (0, None):
                sens[k] = (mh[k] - ml[k]) / (2.0 * tol * v0)
        oat[p] = sens
    most_sensitive: Dict[str, List[Dict[str, Any]]] = {}
    for k in base_m:
        if not isinstance(base_m.get(k), (int, float)):
            continue
        ranked = sorted(((p, abs(s[k]), s[k]) for p, s in oat.items() if k in s), key=lambda x: -x[1])
        most_sensitive[k] = [{"ref": p, "abs_sens": round(a, 4), "sens": round(v, 4)} for p, a, v in ranked[:3]]

    # --- Monte Carlo
    rng = random.Random(seed)
    samples: List[Dict[str, Any]] = []
    for i in range(n):
        x = {p: _sample(rng, nominals[p], float(params[p].get("tol", 0.0)),
                        str(params[p].get("dist", dist))) for p in pnames}
        try:
            m = engine.evaluate(ir, mapping, measures, analyses, x, ac_cmd=ac_cmd)
            bad = [c for c in cons if not _check(c, m)]
            row = {"sample": i, "params": x, "metrics": m, "violations": bad, "ok": not bad}
        except Exception as e:  # noqa: BLE001
            row = {"sample": i, "params": x, "metrics": {}, "violations": [f"sim error: {e}"], "ok": False}
        samples.append(row)

    passed = sum(1 for s in samples if s["ok"])
    yield_frac = passed / n if n else 0.0
    keys: List[str] = []
    for s in samples:
        for k in s["metrics"]:
            if k not in keys:
                keys.append(k)
    stats: Dict[str, Dict[str, float]] = {}
    for k in keys:
        vals = [float(s["metrics"][k]) for s in samples
                if isinstance(s["metrics"].get(k), (int, float)) and not math.isnan(float(s["metrics"][k]))]
        if vals:
            stats[k] = _stats(vals)
    fails = [{"sample": s["sample"],
              "params": {k: float(f"{v:.6g}") for k, v in s["params"].items()},
              "violations": s["violations"],
              "metrics": {k: (float(f"{v:.6g}") if isinstance(v, (int, float)) else v) for k, v in s["metrics"].items()}}
             for s in samples if not s["ok"]]

    ts = now_stamp()
    out_dir = os.path.join(runs_dir, "mc", f"{case_id}_{ts}")
    os.makedirs(out_dir, exist_ok=True)
    result: Dict[str, Any] = {
        "kind": "mc", "case": case_id, "name": name, "dir": out_dir,
        "analyses": analyses, "n": n, "seed": seed, "dist": dist,
        "params": {p: {"nominal": nominals[p], "tol": float(params[p].get("tol", 0.0)),
                       "dist": str(params[p].get("dist", dist))} for p in pnames},
        "constraints": cons,
        "passed": passed, "failed": n - passed,
        "yield_frac": yield_frac, "yield_pct": round(100.0 * yield_frac, 2),
        "nominal_metrics": base_m,
        "stats": stats,
        "sensitivity": oat,
        "most_sensitive": most_sensitive,
        "fails": fails[:20],
        "seconds": round(time.time() - t0, 2),
    }

    # markdown report
    lines = [f"# 容差蒙特卡洛：{name}", "",
             f"- 电路：`{case_id}` · 分析 {analyses} · 样本 {n} · 随机种子 {seed} · 分布 {dist}",
             f"- **达标率：{result['yield_pct']}%**（{passed}/{n} 通过）", "",
             "## 参数容差", "", "| 位号 | 标称值 | 容差 | 分布 |", "|---|---|---|---|"]
    for p in pnames:
        lines.append(f"| {p} | {nominals[p]:.6g} | ±{float(params[p].get('tol', 0)) * 100:.3g}% | "
                     f"{params[p].get('dist', dist)} |")
    if cons:
        lines += ["", "## 约束（全部满足才算通过）", ""] + [f"- `{c}`" for c in cons]
    if stats:
        lines += ["", "## 指标统计", "", "| 指标 | 均值 | 标准差 | 最小 | p05 | p50 | p95 | 最大 |",
                  "|---|---|---|---|---|---|---|---|"]
        for k, s in stats.items():
            lines.append(f"| {k} | {s['mean']:.6g} | {s['std']:.4g} | {s['min']:.6g} | {s['p05']:.6g} | "
                         f"{s['p50']:.6g} | {s['p95']:.6g} | {s['max']:.6g} |")
    if most_sensitive:
        lines += ["", "## 最敏感器件（单因素敏感度 = 指标相对变化 / 参数相对变化）", ""]
        for k, arr in most_sensitive.items():
            if not arr:
                continue
            txt = "、".join(f"`{a['ref']}` ({a['sens']:+.3f})" for a in arr)
            lines.append(f"- **{k}**：{txt}")
    if fails:
        lines += ["", f"## 失败样本（前 {min(10, len(fails))} / 共 {len(fails)} 个）", ""]
        for f in fails[:10]:
            vs = "; ".join(f["violations"])
            ps = ", ".join(f"{k}={v:.6g}" for k, v in f["params"].items())
            lines.append(f"- 样本 {f['sample']}: {vs}  |  {ps}")
    lines += ["", "_由 lceda-sim-agent montecarlo 生成_"]
    report_path = os.path.join(out_dir, "mc.md")
    with open(report_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    result["report"] = report_path

    dump_json(os.path.join(out_dir, "mc.json"), result)
    if save:
        dump_json(os.path.join(cases_dir, case_id, "mc.json"), result)
        with open(os.path.join(cases_dir, case_id, "mc.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    log("montecarlo %s: yield %.2f%% (%d/%d) in %.1fs; report=%s" % (
        name, result["yield_pct"], passed, n, result["seconds"], report_path))
    return result
