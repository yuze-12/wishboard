# -*- coding: utf-8 -*-
"""End-to-end reproduction for the three cases (A8).

Runs the offline pipeline (no LCEDA editor needed except ngspice):
  ir -> map -> spice -> sim (C1/C2/C3) -> optimize (C2) -> montecarlo (C3)
then compares against the committed artifacts (cases/<id>/metrics.json, opt.json, mc.json).

Usage:
  python scripts/reproduce.py            # pipeline + comparison
  python scripts/reproduce.py --tests    # also run tests/test_w1..w5
  python scripts/reproduce.py --flows    # also run flow run c2_verify_only --auto-approve (needs lceda-pro)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
PY = sys.executable


def run_cli(args, timeout=300):
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC + os.pathsep + env.get("PYTHONPATH", "")
    t0 = time.time()
    r = subprocess.run([PY, "-m", "lceda_sim_agent"] + args, cwd=ROOT, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, stdin=subprocess.DEVNULL)
    out = (r.stdout or "").strip()
    data = None
    if out:
        i = out.find("{")
        if i >= 0:
            try:
                data = json.loads(out[i:])
            except Exception:
                data = None
    return {"args": args, "rc": r.returncode, "seconds": round(time.time() - t0, 2), "data": data,
            "stderr": (r.stderr or "").strip()[-400:]}


def rel(a, b):
    if a is None or b is None:
        return None
    if abs(b) < 1e-12:
        return abs(a - b)
    return abs(a - b) / abs(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests", action="store_true")
    ap.add_argument("--flows", action="store_true")
    args = ap.parse_args()
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(ROOT, "runs", "reproduce", ts)
    os.makedirs(out_dir, exist_ok=True)
    steps = []
    ok_all = True

    def record(name, passed, detail):
        nonlocal ok_all
        steps.append({"step": name, "passed": bool(passed), "detail": detail})
        ok_all = ok_all and bool(passed)
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")

    cases = ["c1_ne5532_amp", "c2_bpf_20k", "c3_sk_lpf_1k"]
    for cid in cases:
        for cmd in (["ir", cid], ["map", cid], ["spice", cid, "--all"]):
            r = run_cli(cmd)
            record(f"{cid}:{' '.join(cmd[:1])}", r["rc"] == 0 and r["data"] is not None,
                   f"rc={r['rc']} {r['seconds']}s")
        r = run_cli(["sim", cid, "--no-save"])
        d = r["data"] or {}
        committed_p = os.path.join(ROOT, "cases", cid, "metrics.json")
        with open(committed_p, encoding="utf-8") as f:
            committed = json.load(f)
        max_dev = 0.0
        for k, v in committed["metrics"].items():
            if isinstance(v, (int, float)) and k in (d.get("metrics") or {}):
                dv = rel(d["metrics"][k], v)
                if dv is not None:
                    max_dev = max(max_dev, dv)
        same_flags = d.get("passed") == committed.get("passed")
        record(f"{cid}:sim", r["rc"] == 0 and max_dev <= 1e-6 and same_flags,
               f"passed={d.get('passed')} max_dev_vs_committed={max_dev:.2e}")

    r = run_cli(["optimize", "c2_bpf_20k", "--no-save", "--json"], timeout=600)
    d = r["data"] or {}
    with open(os.path.join(ROOT, "cases", "c2_bpf_20k", "opt.json"), encoding="utf-8") as f:
        opt = json.load(f)
    params_ok = d.get("best_params") == opt.get("best_params")
    record("c2_bpf_20k:optimize", r["rc"] == 0 and params_ok,
           f"best_params={d.get('best_params')} objective={d.get('objective')}")

    r = run_cli(["montecarlo", "c3_sk_lpf_1k", "--no-save", "--json"], timeout=600)
    d = r["data"] or {}
    with open(os.path.join(ROOT, "cases", "c3_sk_lpf_1k", "mc.json"), encoding="utf-8") as f:
        mc = json.load(f)
    record("c3_sk_lpf_1k:montecarlo", r["rc"] == 0 and d.get("yield_pct") == mc.get("yield_pct"),
           f"yield_pct={d.get('yield_pct')} (committed {mc.get('yield_pct')})")

    if args.flows:
        r = run_cli(["flow", "run", "c2_verify_only", "--auto-approve", "--json"], timeout=600)
        d = r["data"] or {}
        record("flow:c2_verify_only", r["rc"] == 0 and d.get("status") == "ok",
               f"status={d.get('status')}")

    if args.tests:
        for t in ("test_w1", "test_w2", "test_w3", "test_w4", "test_w5"):
            env = dict(os.environ)
            env["PYTHONPATH"] = SRC
            p = subprocess.run([PY, os.path.join(ROOT, "tests", t + ".py")], cwd=ROOT, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=600, stdin=subprocess.DEVNULL)
            combined = ((p.stdout or "") + "\n" + (p.stderr or "")).strip().splitlines()
            tail = next((ln.strip() for ln in reversed(combined) if ln.strip()), "")
            record(f"tests:{t}", p.returncode == 0, tail)

    summary = {"ts": ts, "ok": ok_all, "steps": steps}
    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\nreproduce {'OK' if ok_all else 'FAILED'}: {sum(1 for s in steps if s['passed'])}/{len(steps)} steps passed")
    print(f"summary: {os.path.join(out_dir, 'summary.json')}")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
