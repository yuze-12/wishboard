# -*- coding: utf-8 -*-
"""Design optimisation: Nelder-Mead (continuous) + E96 grid search (W4).

opt_spec.json
-------------
{
  "case": "c2_bpf_20k",
  "spec": "spec.json",                      # measures/constraints source
  "analyses": ["ac"],
  "params": {                               # component refs (passive R/C/L) and bounds
    "R5": {"init": 80000, "min": 50000, "max": 120000, "e96": true}
  },
  "objective": "abs(f0 - 20000)/20000 + abs(q - 10)/10 + abs(gain_20k - 1.0)/1.0",   # minimise
  "constraints": [],                        # penalty expressions: must be <= 0
  "max_iter": 150
}

Optimiser: scipy Nelder-Mead on log10(params) when scipy is available; otherwise a bounded
pattern search with step halving. The continuous optimum is then snapped to the E96 series and
refined by a coordinate search on the E96 grid (final `best_params` are E96 values).
"""
from __future__ import annotations

import json
import math
import os
import random
import time
from typing import Any, Dict, List, Optional

from . import engine
from .util import dump_json

E96 = [
    1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30,
    1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74,
    1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
    2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09,
    3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
    4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49,
    5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
    7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76,
]
_SAFE = {"abs": abs, "min": min, "max": max, "sqrt": math.sqrt}


def _expr(expr: str, metrics: Dict[str, Any]) -> float:
    env: Dict[str, Any] = {"__builtins__": {}}
    env.update(_SAFE)
    env.update({k: (float("nan") if v is None else v) for k, v in metrics.items() if not str(k).startswith("_")})
    return float(eval(expr, env))  # noqa: S307 - local spec, no builtins


def _decade(v: float) -> float:
    return 10.0 ** math.floor(math.log10(v))


def e96_index(v: float) -> int:
    """Index of the E96 value (1.00..9.76) closest to v in log space."""
    x = float(v) / _decade(v)
    return min(range(len(E96)), key=lambda i: abs(math.log(E96[i] / x)))


def e96_snap(v: float) -> float:
    """Nearest E96 standard value (in the same decade)."""
    if v <= 0:
        return v
    return float(f"{E96[e96_index(v)] * _decade(v):.6g}")


def e96_neighbors(v: float, k: int = 2) -> List[float]:
    """E96 values within k series steps of v (crossing decade boundaries)."""
    if v <= 0:
        return []
    base = _decade(v)
    i = e96_index(v)
    out = set()
    for j in range(i - k, i + k + 1):
        d, idx = divmod(j, len(E96))
        out.add(float(f"{E96[idx] * base * (10.0 ** d):.6g}"))
    return sorted(out)


def e96_range(lo: float, hi: float) -> List[float]:
    """All E96 standard values inside [lo, hi]."""
    if not math.isfinite(lo):
        lo = 1e-2
    if not math.isfinite(hi):
        hi = 1e9
    lo = max(lo, 1e-2)
    hi = min(hi, 1e9)
    out = set()
    d = math.floor(math.log10(lo))
    while True:
        base = 10.0 ** d
        if base > hi * 1.0001:
            break
        for e in E96:
            v = float(f"{e * base:.6g}")
            if lo * 0.9999 <= v <= hi * 1.0001:
                out.add(v)
        d += 1
    return sorted(out)


def run_optimize(case_id: str, cases_dir: str, runs_dir: str, spec_path: Optional[str] = None,
                 max_iter: Optional[int] = None, log=print, save: bool = True) -> Dict[str, Any]:
    opt_path = spec_path or os.path.join(cases_dir, case_id, "opt_spec.json")
    with open(opt_path, encoding="utf-8") as f:
        opt = json.load(f)
    case, spec, ir, mapping = engine.load_bundle(cases_dir, case_id, opt.get("spec", "spec.json"))
    measures = spec["measures"]
    analyses = opt.get("analyses") or spec.get("analyses", ["ac"])
    pnames = list(opt["params"])
    x = {p: float(opt["params"][p]["init"]) for p in pnames}
    bounds = {p: (float(opt["params"][p].get("min", 1e-12)), float(opt["params"][p].get("max", 1e12)))
              for p in pnames}
    obj_expr = opt["objective"]
    cons = list(opt.get("constraints") or [])
    ac_cmd = opt.get("ac_cmd") or spec.get("ac_cmd")
    max_iter = int(max_iter or opt.get("max_iter", 150))
    tol = float(opt.get("tol", 1e-12))
    name = opt.get("name") or case_id + "_opt"
    t0 = time.time()
    cache: Dict[Any, Dict[str, Any]] = {}

    def evaluate(params: Dict[str, float]) -> Dict[str, Any]:
        key = tuple(round(float(params[p]), 9) for p in pnames)
        if key in cache:
            return cache[key]
        try:
            m = engine.evaluate(ir, mapping, measures, analyses, params, ac_cmd=ac_cmd)
            obj = _expr(obj_expr, m)
            viol = sum(max(0.0, _expr(c, m)) for c in cons)
            if math.isnan(obj) or math.isinf(obj):
                obj = 1e9
            out = {"score": obj + 1e6 * viol, "objective": obj, "violation": viol, "metrics": m, "ok": True}
        except Exception as e:  # noqa: BLE001
            out = {"score": float("inf"), "objective": float("inf"), "violation": float("inf"),
                   "metrics": {}, "ok": False, "error": str(e)}
        cache[key] = out
        return out

    trace: List[Dict[str, Any]] = []
    cur = evaluate(x)
    trace.append({"iter": 0, "params": dict(x), "score": cur["score"], "objective": cur["objective"],
                  "violation": cur["violation"], "ok": cur["ok"]})
    log("optimize %s: start %s | objective=%.6g violation=%.3g" % (
        name, " ".join(f"{p}={x[p]:.6g}" for p in pnames), cur["objective"], cur["violation"]))
    evals = 1

    # --- continuous optimisation ------------------------------------------
    use_nm = False
    try:
        import numpy as np
        from scipy.optimize import minimize
        use_nm = True
    except Exception:  # noqa: BLE001
        np = None  # type: ignore[assignment]
    if use_nm:
        x0 = np.log10([x[p] for p in pnames])
        llo = np.log10([max(1e-12, bounds[p][0]) for p in pnames])
        lhi = np.log10([bounds[p][1] for p in pnames])
        best = {"score": cur["score"], "params": dict(x), "r": cur}

        def f(u):
            nonlocal evals
            u = np.asarray(u, dtype=float)
            pen = float(np.sum(np.maximum(llo - u, 0.0) + np.maximum(u - lhi, 0.0)))
            params = {p: float(10.0 ** v) for p, v in zip(pnames, np.clip(u, llo, lhi))}
            r = evaluate(params)
            evals += 1
            score = r["score"] + (100.0 * pen if pen > 0 else 0.0)
            if pen == 0.0 and score < best["score"] - tol:
                best.update(score=score, params=params, r=r)
                trace.append({"iter": evals, "params": dict(params), "score": r["score"],
                              "objective": r["objective"], "violation": r["violation"], "ok": r["ok"]})
                log("  [%d] %s | objective=%.6g" % (evals, " ".join(f"{p}={params[p]:.6g}" for p in pnames), r["objective"]))
            return score

        minimize(f, x0, method="Nelder-Mead", options={"maxiter": max_iter, "xatol": 1e-4, "fatol": 1e-6})
        x, cur = best["params"], best["r"]
        log("  Nelder-Mead: %s | objective=%.6g (evals=%d)" % (
            " ".join(f"{p}={x[p]:.6g}" for p in pnames), cur["objective"], evals))
    else:
        step = {p: float(opt["params"][p].get("step", max(abs(x[p]) * 0.05, 1e-9))) for p in pnames}
        min_step = {p: float(opt["params"][p].get("min_step", 1e-9)) for p in pnames}
        it = 0
        while it < max_iter and evals < max_iter * 4:
            improved = False
            for p in pnames:
                lo, hi = bounds[p]
                for d in (+1, -1):
                    cand = dict(x)
                    cand[p] = min(hi, max(lo, x[p] + d * step[p]))
                    if cand[p] == x[p]:
                        continue
                    it += 1
                    r = evaluate(cand)
                    evals += 1
                    if r["score"] < cur["score"] - tol:
                        x, cur = cand, r
                        trace.append({"iter": it, "params": dict(x), "score": cur["score"],
                                      "objective": cur["objective"], "violation": cur["violation"], "ok": cur["ok"]})
                        improved = True
                        break
                    if it >= max_iter:
                        break
                if it >= max_iter:
                    break
            if not improved:
                for p in pnames:
                    step[p] *= 0.5
                if all(step[p] < min_step[p] for p in pnames):
                    break

    continuous_best = {"params": dict(x), "objective": cur["objective"],
                       "metrics": cur["metrics"], "score": cur["score"]}

    # --- E96 grid search: snap, seed with neighbours, coordinate refine ----
    e96_info: Dict[str, float] = {}
    e96_refs = [p for p in pnames if opt["params"][p].get("e96")]
    if e96_refs:
        rng = random.Random(int(opt.get("e96_seed", 1)))
        cands: Dict[str, List[float]] = {}
        for p in e96_refs:
            lo, hi = bounds[p]
            cands[p] = [v for v in e96_neighbors(x[p], 4) if lo <= v <= hi] or [e96_snap(x[p])]
        snapped = dict(x)
        for p in e96_refs:
            snapped[p] = e96_snap(x[p])
        seeds: List[Dict[str, float]] = [snapped]
        for _ in range(int(opt.get("e96_samples", 60))):
            cand = dict(x)
            for p in e96_refs:
                cand[p] = rng.choice(cands[p])
            seeds.append(cand)
        bx, br = None, None
        for cand in seeds:
            r = evaluate(cand)
            evals += 1
            if br is None or r["score"] < br["score"] - tol:
                bx, br = cand, r
        changed = True
        while changed:
            changed = False
            for p in e96_refs:
                for v in cands[p]:
                    if v == bx[p]:
                        continue
                    cand = dict(bx)
                    cand[p] = v
                    r = evaluate(cand)
                    evals += 1
                    if r["score"] < br["score"] - tol:
                        bx, br = cand, r
                        changed = True
        x, cur = bx, br
        e96_info = {p: x[p] for p in e96_refs}
        log("  E96: %s | objective=%.6g (continuous best %.6g)" % (
            " ".join(f"{p}={e96_info[p]:.6g}" for p in e96_info), cur["objective"], continuous_best["objective"]))

    # --- boolean constraints from spec.json on best metrics -----------------
    env: Dict[str, Any] = {"__builtins__": {}, "abs": abs, "min": min, "max": max}
    env.update({k: v for k, v in cur["metrics"].items() if isinstance(v, (int, float))})
    spec_cons = []
    for e in spec.get("constraints", []):
        try:
            ok = bool(eval(e, env))  # noqa: S307
        except Exception:  # noqa: BLE001
            ok = False
        spec_cons.append({"expr": e, "passed": ok})
    spec_passed = bool(spec_cons and all(c["passed"] for c in spec_cons))

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(runs_dir, "opt", f"{case_id}_{ts}")
    os.makedirs(out_dir, exist_ok=True)
    result: Dict[str, Any] = {
        "kind": "optimize", "case": case_id, "name": name, "dir": out_dir,
        "objective_expr": obj_expr, "constraints": cons,
        "base_params": {p: float(opt["params"][p]["init"]) for p in pnames},
        "best_params": x, "effective_params": x,
        "best_metrics": cur["metrics"], "objective": cur["objective"], "violation": cur["violation"],
        "feasible": cur["violation"] <= 0.0,
        "spec_constraints": spec_cons, "spec_passed": spec_passed,
        "e96": e96_info, "continuous_best": continuous_best,
        "evaluations": evals, "iterations": evals,
        "seconds": round(time.time() - t0, 2), "trace": trace,
    }
    dump_json(os.path.join(out_dir, "opt.json"), result)
    if save:
        dump_json(os.path.join(cases_dir, case_id, "opt.json"), result)
    log("optimize done: objective=%.6g feasible=%s spec_passed=%s evals=%d (%.1fs)" % (
        cur["objective"], result["feasible"], spec_passed, evals, result["seconds"]))
    log("  best params: " + " ".join(f"{p}={x[p]:.6g}" for p in pnames))
    log("  best metrics: " + " ".join(f"{k}={v:.6g}" for k, v in cur["metrics"].items() if isinstance(v, (int, float))))
    return result
