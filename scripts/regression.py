# -*- coding: utf-8 -*-
"""Manufacturing regression harness (M8).

Runs a fixed corpus of natural-language requirements through the full agent chain
(design -> sim -> report -> approve -> apply -> verify -> PCB -> fab package -> DFM self check)
and writes runs/regression/summary.{json,md} with pass rates and timings.

Usage:
  python scripts/regression.py --list
  python scripts/regression.py                # run all corpus items
  python scripts/regression.py --only 0,1     # run selected indexes
  python scripts/regression.py --no-approve   # stop at waiting_approval (no PCB)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
OUT_DIR = os.path.join(ROOT, "runs", "regression")

CORPUS: List[Dict[str, str]] = [
    {"id": "inv_amp_5v", "tag": "单电源反相放大",
     "requirement": "用 NE5532 设计一个单电源 5V 反相放大电路，增益 -4，输入 1kHz 0.5V 峰值正弦波，输出静态工作点 2.5V，不削顶"},
    {"id": "noninv_2stage", "tag": "双电源两级同相放大",
     "requirement": "用 NE5532 做一个两级同相放大电路，总增益 4 倍，±12V 供电，带宽至少 200kHz，输出 ±4V 峰值不失真，直流失调小于 50mV"},
    {"id": "inv_lpf_1k", "tag": "反相一阶低通",
     "requirement": "用 NE5532 设计一个反相一阶低通滤波器，通带增益 -2，截止频率 1kHz，±12V 供电"},
    {"id": "tl072_noninv", "tag": "TL072 同相放大",
     "requirement": "用 TL072 设计一个同相放大电路，增益 5，±12V 供电，输入 1kHz 0.2V 峰值正弦波，输出不削顶"},
    {"id": "op07_inv", "tag": "OP07 精密反相放大",
     "requirement": "用 OP07 设计一个反相放大电路，增益 -10，±15V 供电，输入 1kHz 10mV 峰值正弦波，直流失调小于 1mV"},
    {"id": "sk_lpf_650", "tag": "Sallen-Key 二阶低通",
     "requirement": "用 NE5532 设计一个 Sallen-Key 二阶低通滤波器，截止频率约 650Hz，通带增益 1，±12V 供电"},
]


def run_one(item: Dict[str, str], approve: bool, timeout: int) -> Dict[str, Any]:
    cmd = [PY, "-m", "lceda_sim_agent", "agent", "run", item["requirement"], "--json"]
    if approve:
        cmd.append("--auto-approve")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(ROOT, "src") + os.pathsep + env.get("PYTHONPATH", "")
    t0 = time.time()
    rec: Dict[str, Any] = {"id": item["id"], "tag": item["tag"], "requirement": item["requirement"]}
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        out = (r.stdout or "").strip()
        i = out.find("{")
        res = json.loads(out[i:]) if i >= 0 else {}
        rec["rc"] = r.returncode
        rec["status"] = res.get("status")
        rec["case"] = res.get("case")
        rec["run_id"] = res.get("run_id")
        rec["source"] = res.get("source")
        rec["template_used"] = res.get("template_used")
        rec["template_saved"] = res.get("template_saved")
        design = res.get("design") or {}
        iters = res.get("design_iterations")
        if iters is None:
            iters = len(design.get("iterations") or []) if isinstance(design, dict) else 0
        rec["design_iterations"] = iters
        rec["seconds_design"] = (res.get("steps") or {}).get("design", {}).get("seconds")
        rec["seconds_total"] = round(time.time() - t0, 1)
        pcb = res.get("pcb") or {}
        rec["pcb_drc_passed"] = pcb.get("drc_passed")
        rec["pcb_drc_total"] = pcb.get("drc_total")
        rec["pcb_passed"] = pcb.get("passed")
        rec["fab_files"] = len(pcb.get("fab_manifest") or [])
        dfm = res.get("dfm") or {}
        s = dfm.get("summary") or {}
        rec["dfm_pass"] = s.get("pass")
        rec["dfm_warn"] = s.get("warn")
        rec["dfm_fail"] = s.get("fail")
        rec["dfm_blocked"] = bool(s.get("blocked"))
        rec["dfm_warns"] = [c.get("label") for c in (dfm.get("checks") or []) if c.get("status") == "warn"]
        rec["error"] = res.get("error") or (None if r.returncode == 0 else (r.stderr or "")[-300:])
    except subprocess.TimeoutExpired:
        rec["status"] = "timeout"
        rec["error"] = f"timeout after {timeout}s"
        rec["seconds_total"] = round(time.time() - t0, 1)
    except Exception as e:  # noqa: BLE001
        rec["status"] = "error"
        rec["error"] = f"{type(e).__name__}: {e}"
        rec["seconds_total"] = round(time.time() - t0, 1)
    return rec


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    done = [r for r in rows if r.get("status") == "done"]
    pcb_ok = [r for r in done if r.get("pcb_drc_passed")]
    dfm_ok = [r for r in done if r.get("dfm_fail") == 0]
    return {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "n": n,
        "done": len(done),
        "done_rate": round(len(done) / n, 3) if n else 0,
        "pcb_drc_ok": len(pcb_ok),
        "pcb_drc_ok_rate": round(len(pcb_ok) / n, 3) if n else 0,
        "dfm_no_block": len(dfm_ok),
        "dfm_no_block_rate": round(len(dfm_ok) / n, 3) if n else 0,
        "avg_seconds": round(sum(float(r.get("seconds_total") or 0) for r in rows) / n, 1) if n else 0,
        "rows": rows,
    }


def to_markdown(sm: Dict[str, Any]) -> str:
    lines = [
        "# 制造包回归集结果",
        "",
        f"> 生成时间：{sm['generated']} ｜ 用例 {sm['n']} ｜ 完成 {sm['done']} ｜ PCB DRC 通过 {sm['pcb_drc_ok']} ｜ 自检无阻断 {sm['dfm_no_block']} ｜ 平均耗时 {sm['avg_seconds']} s",
        "",
        "| 用例 | 状态 | 设计迭代 | PCB DRC | 制造包文件 | DFM 通过/提醒/阻断 | 耗时(s) | 提醒项 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in sm.get("rows") or []:
        lines.append(
            f"| {r.get('id')} | {r.get('status')} | {r.get('design_iterations', '')} | "
            f"{'通过' if r.get('pcb_drc_passed') else ('未过' if r.get('pcb_drc_passed') is False else '-')} | "
            f"{r.get('fab_files', '')} | {r.get('dfm_pass', '')}/{r.get('dfm_warn', '')}/{r.get('dfm_fail', '')} | "
            f"{r.get('seconds_total', '')} | {'、'.join(r.get('dfm_warns') or [])} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="manufacturing regression harness")
    ap.add_argument("--list", action="store_true", help="list corpus and exit")
    ap.add_argument("--only", default=None, help="comma separated corpus indexes, e.g. 0,2")
    ap.add_argument("--no-approve", action="store_true", help="stop at waiting_approval (no PCB)")
    ap.add_argument("--timeout", type=int, default=900, help="per-case timeout seconds")
    ap.add_argument("--merge", action="store_true", help="merge with existing summary.json rows (keep other ids)")
    args = ap.parse_args()
    if args.list:
        for i, it in enumerate(CORPUS):
            print(f"[{i}] {it['id']} · {it['tag']}")
            print(f"    {it['requirement']}")
        return 0
    idxs = list(range(len(CORPUS)))
    if args.only:
        idxs = [int(x) for x in args.only.split(",") if x.strip().isdigit()]
    os.makedirs(OUT_DIR, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    if args.merge and os.path.isfile(os.path.join(OUT_DIR, "summary.json")):
        try:
            with open(os.path.join(OUT_DIR, "summary.json"), encoding="utf-8") as f:
                old = json.load(f)
            rows = [r for r in (old.get("rows") or []) if r.get("id") not in {CORPUS[i]["id"] for i in idxs}]
        except Exception:  # noqa: BLE001
            rows = []
    for i in idxs:
        it = CORPUS[i]
        print(f"[{i}/{len(CORPUS)}] {it['id']} · {it['tag']} ...", flush=True)
        rec = run_one(it, approve=not args.no_approve, timeout=args.timeout)
        print(f"    -> status={rec.get('status')} pcb_drc={rec.get('pcb_drc_passed')} "
              f"dfm={rec.get('dfm_pass')}/{rec.get('dfm_warn')}/{rec.get('dfm_fail')} "
              f"fab={rec.get('fab_files')} {rec.get('seconds_total')}s", flush=True)
        rows.append(rec)
        dump = os.path.join(OUT_DIR, "summary.json")
        with open(dump, "w", encoding="utf-8") as f:
            json.dump(summarize(rows), f, ensure_ascii=False, indent=2)
    order = {it["id"]: i for i, it in enumerate(CORPUS)}
    rows.sort(key=lambda r: order.get(r.get("id"), 999))
    sm = summarize(rows)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(sm, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT_DIR, "summary.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(to_markdown(sm))
    print(f"summary -> {os.path.join(OUT_DIR, 'summary.md')}")
    print(f"done {sm['done']}/{sm['n']} · pcb_drc_ok {sm['pcb_drc_ok']}/{sm['n']} · "
          f"dfm_no_block {sm['dfm_no_block']}/{sm['n']} · avg {sm['avg_seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
