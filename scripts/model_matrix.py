# -*- coding: utf-8 -*-
"""Multi-model compatibility matrix harness (A9).

For each configured provider (OpenAI-compatible chat API, key from env), each model, each task in
compat/tasks.json:
  ask the model to call the single tool `run_cli` -> execute the requested CLI command
  (whitelisted; forced `--json --no-save`) -> check the JSON output against the task's expected result.

Usage:
  python scripts/model_matrix.py
  python scripts/model_matrix.py --vendor deepseek --models deepseek-flash
Results: compat/results/matrix_<ts>.json + compat/results/latest.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
PY = sys.executable
ALLOWED = ("sim", "optimize", "montecarlo", "ir", "map", "spice")
NO_SAVE = ("sim", "optimize", "montecarlo")


def load_json(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def run_cli(args):
    args = [str(a) for a in args]
    if not args or args[0] not in ALLOWED:
        return {"rc": 2, "data": None, "stderr": f"command not allowed: {args[:1]}", "seconds": 0}
    if args[0] in NO_SAVE:
        if "--json" not in args:
            args.append("--json")
        if "--no-save" not in args:
            args.append("--no-save")
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC + os.pathsep + env.get("PYTHONPATH", "")
    t0 = time.time()
    try:
        r = subprocess.run([PY, "-m", "lceda_sim_agent"] + args, cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=600, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"rc": 124, "data": None, "stderr": "timeout", "seconds": 600}
    out = (r.stdout or "").strip()
    data = None
    i = out.find("{")
    if i >= 0:
        try:
            data = json.loads(out[i:])
        except Exception:
            data = None
    return {"rc": r.returncode, "data": data, "stderr": (r.stderr or "").strip()[-300:],
            "seconds": round(time.time() - t0, 2), "args": args}


def chat(base_url, key, model, payload, timeout=120):
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def evaluate(check, data):
    if not data:
        return False, "no JSON output"
    t = check.get("type")
    if t == "sim_passed":
        ok = data.get("case") == check["case"] and data.get("passed") == check["passed"]
        return ok, f"passed={data.get('passed')} metrics={ {k: round(v, 4) for k, v in (data.get('metrics') or {}).items() if k in ('gain_1k', 'bw3db', 'vout_pp')} }"
    if t == "opt_best":
        bp = data.get("best_params") or {}
        ok = all(abs(float(bp.get(k, -1)) - float(v)) < 1e-6 for k, v in check["expect"].items())
        return ok, f"best_params={bp} objective={data.get('objective')}"
    if t == "mc":
        ms = (data.get("most_sensitive") or {}).get("fc_3db") or []
        top = ms[0]["ref"] if ms else None
        ok = abs(float(data.get("yield_pct", -1)) - float(check["yield_pct"])) < 0.01 and top == check["top_ref"]
        return ok, f"yield_pct={data.get('yield_pct')} top_ref={top}"
    return False, f"unknown check {t}"


def run_task(provider, model, task, key, system_prompt):
    tool = {
        "type": "function",
        "function": {
            "name": "run_cli",
            "description": "Run the lceda-sim-agent CLI. args = arguments after `python -m lceda_sim_agent`, "
                           "e.g. [\"sim\", \"c1_ne5532_amp\", \"--no-save\", \"--json\"].",
            "parameters": {
                "type": "object",
                "properties": {"args": {"type": "array", "items": {"type": "string"}}},
                "required": ["args"],
            },
        },
    }
    messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": task["prompt"]}]
    rec = {"task": task["id"], "vendor": provider["vendor"], "model": model,
           "passed": False, "tool_args": None, "detail": "", "seconds": 0.0, "usage": None}
    t0 = time.time()
    try:
        resp = chat(provider["base_url"], key, model, {
            "model": model, "messages": messages, "tools": [tool], "tool_choice": "auto",
            "temperature": 0, "max_tokens": 400,
        })
    except Exception as e:  # noqa: BLE001
        rec["detail"] = f"API error: {type(e).__name__}: {str(e)[:200]}"
        rec["seconds"] = round(time.time() - t0, 2)
        return rec
    rec["usage"] = resp.get("usage")
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    calls = msg.get("tool_calls") or []
    if not calls:
        rec["detail"] = "model did not call run_cli: " + str(msg.get("content"))[:160]
        rec["seconds"] = round(time.time() - t0, 2)
        return rec
    tc = calls[0]
    try:
        targs = json.loads(tc["function"].get("arguments") or "{}")
    except Exception:  # noqa: BLE001
        targs = {}
    cli_args = targs.get("args") or []
    rec["tool_args"] = cli_args
    r = run_cli(cli_args)
    passed, detail = evaluate(task["check"], r.get("data"))
    rec.update(passed=passed, detail=detail, cli_rc=r.get("rc"), cli_seconds=r.get("seconds"))
    rec["seconds"] = round(time.time() - t0, 2)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vendor", default=None, help="only this provider key (e.g. deepseek)")
    ap.add_argument("--models", default=None, help="comma separated override of the model list")
    ap.add_argument("--tasks", default=None, help="comma separated task ids")
    args = ap.parse_args()
    providers = load_json("compat/providers.json")
    tdef = load_json("compat/tasks.json")
    tasks = tdef["tasks"]
    if args.tasks:
        wanted = set(args.tasks.split(","))
        tasks = [t for t in tasks if t["id"] in wanted]
    results, skipped = [], []
    for pkey, prov in providers.items():
        if args.vendor and pkey != args.vendor:
            continue
        key = os.environ.get(prov["api_key_env"], "")
        if not key:
            skipped.append({"provider": pkey, "vendor": prov["vendor"], "reason": f"{prov['api_key_env']} not set"})
            continue
        models = [m.strip() for m in args.models.split(",")] if (args.models and (not args.vendor or pkey == args.vendor)) else prov["models"]
        for model in models:
            for task in tasks:
                rec = run_task(prov, model, task, key, tdef["system"])
                results.append(rec)
                print(f"[{'PASS' if rec['passed'] else 'FAIL'}] {prov['vendor']} / {model} / {rec['task']}: {rec['detail']}")
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(ROOT, "compat", "results")
    os.makedirs(out_dir, exist_ok=True)
    summary = {"ts": ts, "results": results, "skipped": skipped}
    with open(os.path.join(out_dir, f"matrix_{ts}.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "latest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    # matrix print
    print("\n=== compatibility matrix ===")
    for pkey, prov in providers.items():
        key = os.environ.get(prov["api_key_env"], "")
        if not key:
            print(f"  {prov['vendor']:28s} skipped ({prov['api_key_env']} not set)")
            continue
        for model in prov["models"]:
            cells = [r for r in results if r["model"] == model]
            if not cells:
                continue
            row = " ".join(f"{r['task']}={'PASS' if r['passed'] else 'FAIL'}" for r in cells)
            print(f"  {prov['vendor']:28s} {model:24s} {row}")
    passed = sum(1 for r in results if r["passed"])
    print(f"\n{passed}/{len(results)} passed; results -> compat/results/matrix_{ts}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
