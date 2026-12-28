# -*- coding: utf-8 -*-
"""Compact YAML flow engine for the C2 closed loop (W5).

Flow file: flows/<name>.yaml
  name: c2_optimize_apply
  title: ...
  case: c2_bpf_20k
  on_fail: rollback            # rollback to the snapshot step on gate failure/exception
  steps:
    - id: snap
      use: snapshot
    - id: opt
      use: optimize
    - id: apply
      use: apply
      args: {values: "{{steps.opt.best_params}}"}
      approve: true             # pause for approval unless --auto-approve / flow resume
    - id: verify
      use: verify
      args: {expect: "{{steps.opt.best_metrics}}", tolerance: 0.01}
      gate: "max_deviation <= tolerance and passed"

Actions: snapshot | sim | optimize | apply | verify | report
Run dir: runs/flows/<run_id>/  (state.json, events.jsonl, steps/<id>.json, report.md)
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

import yaml

from .util import dump_json, now_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FLOWS_DIR = os.path.join(ROOT, "flows")
CASES_DIR = os.path.join(ROOT, "cases")
RUNS_DIR = os.path.join(ROOT, "runs")

_TPL = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")


class FlowError(RuntimeError):
    pass


# --------------------------------------------------------------------------- helpers
def _resolve(expr: str, ctx: Dict[str, Any]) -> Any:
    cur: Any = ctx
    for part in expr.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise FlowError(f"template: cannot resolve {expr!r} at {part!r}")
    return cur


def render(obj: Any, ctx: Dict[str, Any]) -> Any:
    if isinstance(obj, str):
        m = _TPL.fullmatch(obj.strip())
        if m:
            return _resolve(m.group(1), ctx)
        return _TPL.sub(lambda mm: str(_resolve(mm.group(1), ctx)), obj)
    if isinstance(obj, dict):
        return {k: render(v, ctx) for k, v in obj.items()}
    if isinstance(obj, list):
        return [render(v, ctx) for v in obj]
    return obj


def _eval_gate(expr: str, result: Dict[str, Any]) -> bool:
    env: Dict[str, Any] = {"__builtins__": {}, "abs": abs, "min": min, "max": max}
    for k, v in (result or {}).items():
        if isinstance(v, (int, float, bool, str)):
            env[k] = v
    try:
        return bool(eval(expr, env))  # noqa: S307 - local flow file, no builtins
    except Exception:  # noqa: BLE001
        return False


def load_flow(name: str) -> Dict[str, Any]:
    p = name if os.path.exists(name) else os.path.join(FLOWS_DIR, name if name.endswith((".yaml", ".yml")) else name + ".yaml")
    if not os.path.exists(p):
        raise FlowError(f"flow not found: {name}")
    with open(p, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if "steps" not in data or "case" not in data:
        raise FlowError(f"flow {name}: needs 'case' and 'steps'")
    data.setdefault("name", os.path.splitext(os.path.basename(p))[0])
    return data


def list_flows() -> List[Dict[str, Any]]:
    out = []
    if not os.path.isdir(FLOWS_DIR):
        return out
    for fn in sorted(os.listdir(FLOWS_DIR)):
        if not fn.endswith((".yaml", ".yml")):
            continue
        try:
            d = load_flow(fn)
            out.append({"name": d["name"], "title": d.get("title", ""), "case": d.get("case"),
                        "steps": [s.get("id") for s in d.get("steps", [])],
                        "uses": [s.get("use") for s in d.get("steps", [])]})
        except Exception as e:  # noqa: BLE001
            out.append({"name": fn, "error": str(e)})
    return out


def _load_case(case_id: str) -> Dict[str, Any]:
    with open(os.path.join(CASES_DIR, case_id, "case.json"), encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- actions
def _act_snapshot(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from . import apply as ap
    return ap.snapshot(case, cases_dir, runs_dir, tag=args.get("tag", "flow"))


def _act_sim(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from .simrun import run_sim_case
    return run_sim_case(case["id"], cases_dir, runs_dir, spec_name=args.get("spec", "spec.json"), tag="base")


def _act_optimize(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from .optimize import run_optimize
    res = run_optimize(case["id"], cases_dir, runs_dir, log=lambda *a, **k: None, save=False)
    return res


def _act_apply(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from . import apply as ap
    values = args.get("values") or {}
    res = ap.apply_values(case, values, cases_dir)
    res.pop("netlist", None)  # keep step json small
    return res


def _act_verify(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from . import apply as ap
    from .simrun import run_sim_case
    text = ap.export_netlist(case)
    spec_name = args.get("spec", "spec.json")
    res = run_sim_case(case["id"], cases_dir, runs_dir, spec_name=spec_name, netlist_text=text, tag="verify")
    expect = args.get("expect") or {}
    tol = float(args.get("tolerance", 0.01))
    deviations: Dict[str, float] = {}
    for k, v in expect.items():
        if isinstance(v, (int, float)) and k in res["metrics"] and isinstance(res["metrics"][k], (int, float)) and abs(v) > 1e-12:
            deviations[k] = abs(res["metrics"][k] - v) / abs(v)
    max_dev = max(deviations.values()) if deviations else 0.0
    out = {
        "metrics": res["metrics"], "constraints": res["constraints"], "passed": res["passed"],
        "deviations": deviations, "max_deviation": max_dev, "tolerance": tol,
        "expect": expect, "netlist_chars": len(text), "sim_run_dir": res["run_dir"],
    }
    case_dir = os.path.join(cases_dir, case["id"])
    with open(os.path.join(case_dir, "netlist_verified.net"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    if args.get("save", True):
        dump_json(os.path.join(case_dir, "verify.json"), out)
    return out


def _act_pcb(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    from .pcb import pcb_build
    stages = args.get("stages")
    if isinstance(stages, str):
        stages = [s.strip() for s in stages.split(",") if s.strip()]
    return pcb_build(case["id"], cases_dir, runs_dir, stages=stages, step=bool(args.get("step")),
                     timeout_s=int(args.get("timeout_s", 180)), force=bool(args.get("force")),
                     log=lambda *a, **k: None)


def _act_report(case, args, ctx, run_dir, runs_dir, cases_dir, flow):
    steps = ctx.get("steps", {})
    base = steps.get("base") or {}
    opt = steps.get("opt") or {}
    ver = steps.get("verify") or {}
    snap = steps.get("snap") or {}
    lines = [f"# 流程报告：{flow.get('title') or flow['name']}", "",
             f"- 案例：`{case['id']}`（{case.get('title', '')}）",
             f"- 流程：`{flow['name']}` · 运行 `{os.path.basename(run_dir)}` · 时间 {now_stamp()}",
             f"- 快照：`{snap.get('snapshot', '')}`", ""]
    if opt:
        lines += ["## 优化结果", "", "| 参数 | 初始值 | 优化值（E96） |", "|---|---|---|"]
        for k, v in (opt.get("best_params") or {}).items():
            lines.append(f"| {k} | {opt.get('base_params', {}).get(k, '')} | **{v}** |")
        lines += ["", f"- 目标函数：{opt.get('objective', 0):.6g}（连续最优 {((opt.get('continuous_best') or {}).get('objective', 0)):.6g}）",
                  f"- 约束（spec.json）：{'全部通过' if opt.get('spec_passed') else '未全部通过'}", ""]
    rows = [("f0", "Hz"), ("q", ""), ("gain_20k", "V/V"), ("peak_gain", "V/V"), ("bw3db", "Hz"),
            ("fc_3db", "Hz"), ("gain_100", "V/V"), ("gain_1k", "V/V"), ("vout_pp", "V")]
    bm, om, vm = base.get("metrics") or {}, opt.get("best_metrics") or {}, ver.get("metrics") or {}
    if bm or om or vm:
        lines += ["## 指标对比（基线 → 优化预测 → 回写后复验）", "", "| 指标 | 基线 | 优化预测 | 复验（工程实际） | 复验偏差 |", "|---|---|---|---|---|"]
        for k, unit in rows:
            if k not in bm and k not in vm:
                continue
            def fmt(x):
                return "" if x is None else (f"{x:.6g} {unit}".strip() if unit else f"{x:.6g}")
            dev = (ver.get("deviations") or {}).get(k)
            lines.append(f"| {k} | {fmt(bm.get(k))} | {fmt(om.get(k))} | {fmt(vm.get(k))} | "
                         f"{('%.2e' % dev) if dev is not None else ''} |")
    if ver:
        lines += ["", "## 复验结论", "",
                  f"- 复验约束：{'全部通过' if ver.get('passed') else '未全部通过'}（{sum(1 for c in ver.get('constraints', []) if c.get('passed'))}/{len(ver.get('constraints', []))}）",
                  f"- 与优化预测最大偏差：**{ver.get('max_deviation', 0):.2e}**（容差 {ver.get('tolerance', 0.01):.2f}）"]
        for c in ver.get("constraints", []):
            lines.append(f"  - {'通过' if c['passed'] else '未过'}：`{c['expr']}`")
        lines.append(f"- 回写后网表：`cases/{case['id']}/netlist_verified.net`；复验结果：`cases/{case['id']}/verify.json`")
    pcb = steps.get("pcb") or {}
    if pcb:
        psteps = pcb.get("steps") or {}
        route = psteps.get("route") or {}
        prep = psteps.get("prep") or {}
        board = pcb.get("board") or {}
        lines += ["", "## PCB 结果", "",
                  f"- 板框：{board.get('width_mm')} × {board.get('height_mm')} mm（{board.get('width_mil')} × {board.get('height_mil')} mil）",
                  f"- 器件：{prep.get('count')} 个（{', '.join(prep.get('refs') or [])}）",
                  f"- 自动布线：{route.get('autoroute')}，{route.get('route_ms')} ms，{route.get('writeback')}",
                  f"- DRC：{'通过' if route.get('drc_passed') else '未通过'}（违规 {route.get('drc_total')}）",
                  f"- 制造包：`{pcb.get('fab_zip') or ''}`"]
        for f in pcb.get("files") or []:
            lines.append(f"  - `{f}`")
        for v in (route.get("drc_violations") or [])[:10]:
            lines.append(f"  - 违规：{v.get('rule')} {v.get('type')} {v.get('desc')}")
    text = "\n".join(lines) + "\n"
    rep_dir = os.path.join(cases_dir, case["id"], "reports")
    os.makedirs(rep_dir, exist_ok=True)
    rep_path = os.path.join(rep_dir, f"{flow['name']}_{time.strftime('%Y%m%d_%H%M%S')}.md")
    with open(rep_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return {"report": rep_path, "lines": len(text.splitlines())}


ACTIONS = {
    "snapshot": _act_snapshot,
    "sim": _act_sim,
    "optimize": _act_optimize,
    "apply": _act_apply,
    "verify": _act_verify,
    "pcb": _act_pcb,
    "report": _act_report,
}


# --------------------------------------------------------------------------- engine
def _brief(state: Dict[str, Any]) -> Dict[str, Any]:
    steps = {}
    for sid, rec in state.get("steps", {}).items():
        steps[sid] = {"use": rec.get("use"), "status": rec.get("status"),
                      "seconds": rec.get("seconds"), "gate": rec.get("gate"),
                      "error": rec.get("error")}
    return {"flow": state.get("flow"), "run_id": state.get("run_id"), "case": state.get("case"),
            "status": state.get("status"), "pending": state.get("pending"),
            "gate_failures": state.get("gate_failures"), "rolled_back_to": state.get("rolled_back_to"),
            "rollback_ok": (state.get("rollback") or {}).get("ok"),
            "rollback_error": (state.get("rollback") or {}).get("error"),
            "steps": steps, "error": state.get("error"), "dir": state.get("dir")}


def _do_rollback(case, state, ctx, cases_dir, runs_dir):
    from . import apply as ap
    snap = None
    for sid, rec in state.get("steps", {}).items():
        if rec.get("use") == "snapshot" and rec.get("status") == "ok":
            res = ctx["steps"].get(sid) or {}
            snap = res.get("snapshot")
    if not snap:
        return {"ok": False, "error": "no snapshot to roll back to"}
    try:
        rb = ap.rollback(case, snap, cases_dir, runs_dir)
    except Exception as e:  # noqa: BLE001 - a failed rollback must not mask the step result
        return {"ok": False, "snapshot": snap, "error": f"{type(e).__name__}: {e}"}
    rb.setdefault("snapshot", snap)
    return rb


def _run_steps(flow, case, state, ctx, run_dir, auto_approve, log):
    case_id = case["id"]
    events_path = os.path.join(run_dir, "events.jsonl")

    def event(rec):
        rec = dict(rec)
        rec.setdefault("ts", time.strftime("%Y-%m-%d %H:%M:%S"))
        with open(events_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def save_state():
        dump_json(os.path.join(run_dir, "state.json"), state)

    for st in flow["steps"]:
        sid = st["id"]
        prev = state["steps"].get(sid)
        if prev and prev.get("status") == "ok":
            continue
        if st.get("approve") and sid not in state["approved"] and not auto_approve:
            state["steps"][sid] = {"id": sid, "use": st["use"], "status": "waiting_approval",
                                   "args": st.get("args") or {}}
            state["status"] = "waiting_approval"
            state["pending"] = sid
            save_state()
            event({"type": "step", "id": sid, "status": "waiting_approval"})
            log(f"[{sid}] waiting_approval (use flow resume {state['run_id']} to approve)")
            return _brief(state)
        t0 = time.time()
        event({"type": "step_start", "id": sid, "use": st["use"]})
        try:
            args = render(st.get("args") or {}, ctx)
            fn = ACTIONS.get(st["use"])
            if not fn:
                raise FlowError(f"unknown action {st['use']!r}")
            result = fn(case, args, ctx, run_dir, RUNS_DIR, CASES_DIR, flow)
            elapsed = round(time.time() - t0, 2)
            rec = {"id": sid, "use": st["use"], "status": "ok", "seconds": elapsed, "result": result}
            ctx["steps"][sid] = result
            dump_json(os.path.join(run_dir, "steps", sid + ".json"), result)
            gate = st.get("gate")
            if gate:
                ok = _eval_gate(gate, result)
                if not ok:
                    rec["status"] = "blocked"
                    rec["gate"] = gate
                    state["steps"][sid] = rec
                    state["gate_failures"].append({"id": sid, "gate": gate})
                    event({"type": "gate_fail", "id": sid, "gate": gate})
                    log(f"[{sid}] gate failed: {gate}")
                    if flow.get("on_fail") == "rollback":
                        rb = _do_rollback(case, state, ctx, CASES_DIR, RUNS_DIR)
                        state["rolled_back_to"] = rb.get("snapshot")
                        state["rollback"] = rb
                        event({"type": "rollback", "snapshot": rb.get("snapshot"), "ok": rb.get("ok")})
                        log(f"[{sid}] rolled back to {rb.get('snapshot')} (checksum_match={rb.get('ok')})")
                    state["status"] = "blocked"
                    save_state()
                    return _brief(state)
            state["steps"][sid] = rec
            event({"type": "step", "id": sid, "status": "ok", "seconds": elapsed})
            log(f"[{sid}] ok {elapsed}s")
        except Exception as e:  # noqa: BLE001
            elapsed = round(time.time() - t0, 2)
            state["steps"][sid] = {"id": sid, "use": st["use"], "status": "failed",
                                   "seconds": elapsed, "error": str(e)}
            state["error"] = f"{sid}: {e}"
            event({"type": "step", "id": sid, "status": "failed", "error": str(e)})
            log(f"[{sid}] failed: {e}")
            if flow.get("on_fail") == "rollback":
                rb = _do_rollback(case, state, ctx, CASES_DIR, RUNS_DIR)
                state["rolled_back_to"] = rb.get("snapshot")
                state["rollback"] = rb
            state["status"] = "failed"
            save_state()
            return _brief(state)
    state["status"] = "ok"
    state["finished"] = now_stamp()
    state.pop("pending", None)
    save_state()
    return _brief(state)


def run_flow(name: str, auto_approve: bool = False, dry_run: bool = False, log=print) -> Dict[str, Any]:
    flow = load_flow(name)
    case = _load_case(flow["case"])
    if dry_run:
        plan = [{"id": s.get("id"), "use": s.get("use"), "args": s.get("args") or {},
                 "gate": s.get("gate"), "approve": bool(s.get("approve"))} for s in flow["steps"]]
        return {"dry_run": True, "flow": flow["name"], "case": flow["case"], "steps": plan}
    ts = time.strftime("%Y%m%d_%H%M%S")
    run_id = f"{flow['name']}_{ts}"
    run_dir = os.path.join(RUNS_DIR, "flows", run_id)
    os.makedirs(run_dir, exist_ok=True)
    state: Dict[str, Any] = {
        "flow": flow["name"], "run_id": run_id, "case": flow["case"], "status": "running",
        "started": now_stamp(), "dir": run_dir, "steps": {}, "gate_failures": [],
        "approved": [], "error": None,
    }
    ctx: Dict[str, Any] = {"args": {}, "steps": {}}
    return _run_steps(flow, case, state, ctx, run_dir, auto_approve, log)


def _load_state(run_id: str):
    run_dir = os.path.join(RUNS_DIR, "flows", run_id)
    p = os.path.join(run_dir, "state.json")
    if not os.path.exists(p):
        raise FlowError(f"flow run not found: {run_id}")
    with open(p, encoding="utf-8") as f:
        state = json.load(f)
    return run_dir, state


def flow_status(run_id: str) -> Dict[str, Any]:
    _run_dir, state = _load_state(run_id)
    return _brief(state)


def resume_flow(run_id: str, auto_approve: bool = False, log=print) -> Dict[str, Any]:
    run_dir, state = _load_state(run_id)
    if state.get("status") != "waiting_approval":
        raise FlowError(f"run {run_id} is {state.get('status')}, not waiting_approval")
    pending = state.get("pending")
    if pending and pending not in state["approved"]:
        state["approved"].append(pending)
    state["status"] = "running"
    state.pop("pending", None)
    flow = load_flow(state["flow"])
    case = _load_case(flow["case"])
    ctx: Dict[str, Any] = {"args": {}, "steps": {}}
    for sid, rec in state.get("steps", {}).items():
        if rec.get("status") == "ok":
            sp = os.path.join(run_dir, "steps", sid + ".json")
            if os.path.exists(sp):
                with open(sp, encoding="utf-8") as f:
                    ctx["steps"][sid] = json.load(f)
    dump_json(os.path.join(run_dir, "state.json"), state)
    return _run_steps(flow, case, state, ctx, run_dir, auto_approve, log)
