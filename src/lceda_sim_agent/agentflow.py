# -*- coding: utf-8 -*-
"""Requirement -> spec -> sim/optimize loop -> technical report -> (approval) -> write-back -> verify -> PCB -> fab.

State lives in runs/agent/<run_id>/ (state.json, events.jsonl, report.md, assets/, spec.json,
opt_spec.json, opt.json, verify.json, pcb.json).  The web UI (web/server.py) and CLI (`agent ...`)
both drive this module.
"""
from __future__ import annotations

import json
import os
import time
import traceback
from typing import Any, Dict, List, Optional

from . import apply as ap
from . import charts, pcb as pcbmod, report as rpt, reqspec
from .simrun import run_sim_case
from .util import dump_json, now_stamp

REPORT_NAME = "report.md"


def agent_runs_dir(runs_dir: str) -> str:
    d = os.path.join(runs_dir, "agent")
    os.makedirs(d, exist_ok=True)
    return d


def _event(run_dir: str, rec: Dict[str, Any]) -> None:
    rec = dict(rec)
    rec.setdefault("ts", now_stamp())
    with open(os.path.join(run_dir, "events.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


def _save(run_dir: str, state: Dict[str, Any]) -> None:
    dump_json(os.path.join(run_dir, "state.json"), state)


def _trim_opt(opt: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("case", "best_params", "base_params", "effective_params", "objective", "continuous_best",
            "spec_passed", "spec_constraints", "best_metrics", "e96", "evaluations", "iterations",
            "seconds", "dir")
    return {k: opt.get(k) for k in keys}


def _load_case(case_id: str, cases_dir: str) -> Dict[str, Any]:
    return json.load(open(os.path.join(cases_dir, case_id, "case.json"), encoding="utf-8"))


def export_schematic_png(case: Dict[str, Any], out_png: str, width: int = 1800) -> Optional[Dict[str, Any]]:
    eprj = ap.eprj_path(case)
    if not os.path.exists(eprj):
        return None
    from .lceda import Lceda
    lc = Lceda()
    sid = None
    try:
        sid = lc.open(eprj, headless=True)
        r = lc.invoke_file(sid, "export_sch_png.js",
                           {"out": os.path.abspath(out_png).replace("\\", "/"), "width": width},
                           timeout_ms=180000)
        return r
    finally:
        if sid:
            lc.close(sid, destroy=True)


def _markers(case: str, params: Dict[str, float]) -> List[Any]:
    if case == "c1_ne5532_amp":
        return [(1000.0, "1 kHz 增益点")]
    if case == "c2_bpf_20k":
        return [(float(params.get("f0", 20000.0)), "f0 目标")]
    if case == "c3_sk_lpf_1k":
        return [(float(params.get("fc", 648.4)), "fc 目标")]
    return []


def _build_report(run_dir: str, state: Dict[str, Any], cases_dir: str) -> Dict[str, Any]:
    case = state["case"]
    params = state.get("params") or {}
    assets = os.path.join(run_dir, "assets")
    os.makedirs(assets, exist_ok=True)
    base = state.get("base") or {}
    after = state.get("after") or {}
    opt = state.get("opt")
    optimized = bool(state.get("optimized"))
    charts_rel: Dict[str, str] = {}

    # --- charts from simulation waveforms
    bdir = base.get("run_dir")
    if bdir and os.path.isfile(os.path.join(bdir, "ac.csv")):
        try:
            charts.bode_chart(os.path.join(bdir, "ac.csv"), os.path.join(assets, "bode_base.png"),
                              title=f"{state['title']} · 基线 AC 频响", markers=_markers(case, params))
            charts_rel["bode"] = "assets/bode_base.png"
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"bode chart failed: {e}"})
    tran_win = [0.001, 0.003]
    try:
        with open(state.get("spec_path") or "", encoding="utf-8") as f:
            sp = json.load(f)
        for m in (sp.get("measures") or {}).values():
            if m.get("analysis") == "tran" and m.get("window"):
                tran_win = [float(m["window"][0]), float(m["window"][1])]
                break
    except Exception:  # noqa: BLE001
        pass
    if bdir and os.path.isfile(os.path.join(bdir, "tran.csv")):
        try:
            charts.tran_chart(os.path.join(bdir, "tran.csv"), os.path.join(assets, "tran_base.png"),
                              title=f"{state['title']} · 基线瞬态响应", window=tran_win)
            charts_rel["tran"] = "assets/tran_base.png"
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"tran chart failed: {e}"})
    adir = after.get("run_dir")
    if optimized and adir and os.path.isfile(os.path.join(adir, "ac.csv")):
        try:
            charts.bode_chart(os.path.join(adir, "ac.csv"), os.path.join(assets, "bode_after.png"),
                              title=f"{state['title']} · 优化后 AC 频响", markers=_markers(case, params))
            charts_rel["bode_after"] = "assets/bode_after.png"
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"bode_after chart failed: {e}"})
    items = rpt.target_items(case, params)
    if items and base.get("metrics"):
        try:
            ci = [{"key": it["key"], "label": it["label"], "target": it.get("target_val"),
                   "mode": it.get("mode"), "tol": it.get("tol"), "unit": ""} for it in items]
            charts.compare_chart(base["metrics"], (after.get("metrics") if optimized else None), ci,
                                 os.path.join(assets, "compare.png"),
                                 title="优化前后对比（相对目标误差 %）" if optimized else "实测相对目标误差 %")
            charts_rel["compare"] = "assets/compare.png"
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"compare chart failed: {e}"})
    if opt and opt.get("trace"):
        try:
            charts.trace_chart(opt["trace"], os.path.join(assets, "opt_trace.png"),
                               title="优化迭代轨迹（目标函数，越小越好）")
            charts_rel["trace"] = "assets/opt_trace.png"
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"trace chart failed: {e}"})

    # --- schematic PNG (needs lceda-pro)
    sch_rel = state.get("schematic_rel")
    if not sch_rel:
        try:
            case_d = _load_case(case, cases_dir)
            out_png = os.path.join(assets, "schematic.png")
            r = export_schematic_png(case_d, out_png)
            if r and os.path.isfile(out_png):
                sch_rel = "assets/schematic.png"
                state["schematic_rel"] = sch_rel
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "report", "message": f"schematic export skipped: {e}"})

    # --- BOM (after write-back use the fresh export; before that show optimised targets)
    bom_path = state.get("bom_path") or os.path.join(cases_dir, case, "bom.csv")
    bom = rpt.parse_bom(bom_path)
    bom_note = None
    bp = (opt or {}).get("best_params") or {}
    if optimized and bp and not state.get("bom_path"):
        def _fmt_ohm(v: float) -> str:
            v = float(v)
            if v >= 1e6:
                s = f"{v / 1e6:.6g}M"
            elif v >= 1e3:
                s = f"{v / 1e3:.6g}k"
            else:
                s = f"{v:.6g}"
            return s + "Ω"

        changed_refs = []
        for row in bom:
            refs = [x.strip() for x in (row.get("Designator") or "").split(",") if x.strip()]
            if len(refs) == 1 and refs[0] in bp:
                nv = _fmt_ohm(bp[refs[0]])
                row["Value"] = nv
                row["Comment"] = nv
                changed_refs.append(refs[0])
        if changed_refs:
            bom_note = f"注：{', '.join(changed_refs)} 为优化后的 E96 目标值（用户确认后回写原理图；立创料号需按新阻值同步更换）。"
    elif state.get("bom_path") and optimized:
        bom_note = "注：BOM 为回写后从嘉立创EDA 重新导出的实际值；立创料号（Supplier Part）仍对应旧阻值，下单前需按新阻值更换料号。"

    # --- after metrics for table
    after_metrics = (after.get("metrics") if optimized else None) or base.get("metrics") or {}
    after_passed = bool(after.get("passed")) if optimized else bool(base.get("passed"))
    constraints = (after.get("constraints") if optimized else None) or base.get("constraints") or []

    info: Dict[str, Any] = {
        "title": state.get("title"),
        "requirement": state.get("requirement"),
        "generated": now_stamp(),
        "run_id": state.get("run_id"),
        "case": case,
        "model": state.get("model"),
        "source": state.get("source"),
        "description": state.get("description"),
        "topology": state.get("topology"),
        "items": items,
        "base_metrics": base.get("metrics") or {},
        "after_metrics": after_metrics,
        "optimized": optimized,
        "base_passed": base.get("passed"),
        "after_passed": after_passed,
        "base_constraints": base.get("constraints") or [],
        "constraints": constraints,
        "opt": opt,
        "charts": charts_rel,
        "schematic": sch_rel,
        "bom": bom,
        "bom_note": bom_note,
        "cautions": state.get("cautions") or [],
        "base_run_dir": bdir,
        "verify": state.get("verify"),
        "pcb": state.get("pcb"),
        "dfm": state.get("dfm"),
        "estimate": (state.get("design") or {}).get("estimate") or {},
    }
    md = rpt.render(info)
    dump_json(os.path.join(run_dir, "report_info.json"), info)
    with open(os.path.join(run_dir, REPORT_NAME), "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    with open(os.path.join(run_dir, "report.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(rpt.md_to_html(md))
    state["report_md"] = os.path.join(run_dir, REPORT_NAME)
    state["assets"] = sorted(charts_rel.values()) + ([sch_rel] if sch_rel else []) + (["assets/pcb.png"] if (state.get("pcb") or {}).get("board_png") else [])
    return {"report": state["report_md"], "assets": state["assets"], "charts": charts_rel}


# --------------------------------------------------------------------------- main entry
def run_agent(requirement: str, cases_dir: str, runs_dir: str, case_hint: Optional[str] = None,
              use_llm: bool = True, log=print, run_id: Optional[str] = None,
              design: str = "auto") -> Dict[str, Any]:
    ts = time.strftime("%Y%m%d_%H%M%S")
    run_id = run_id or f"agent_{ts}"
    run_dir = os.path.join(agent_runs_dir(runs_dir), run_id)
    os.makedirs(os.path.join(run_dir, "assets"), exist_ok=True)
    state: Dict[str, Any] = {
        "run_id": run_id, "status": "running", "requirement": requirement, "case": None,
        "template": None, "title": None, "model": None, "source": None, "params": {}, "dir": run_dir,
        "steps": {}, "optimized": False, "base": None, "after": None, "opt": None,
        "verify": None, "pcb": None, "dfm": None, "error": None, "started": now_stamp(),
        "designed": False, "design": None, "template_used": None, "template_saved": None,
        "design_cache_score": 0.0,
    }
    _save(run_dir, state)
    _event(run_dir, {"type": "log", "step": "start", "message": "开始解析需求"})

    def step(sid: str, fn):
        state["steps"][sid] = {"status": "running", "started": now_stamp()}
        _save(run_dir, state)
        _event(run_dir, {"type": "step_start", "step": sid})
        t0 = time.time()
        try:
            res = fn()
            secs = round(time.time() - t0, 2)
            state["steps"][sid] = {"status": "ok", "seconds": secs}
            _save(run_dir, state)
            _event(run_dir, {"type": "step_ok", "step": sid, "seconds": secs, "summary": _summ(sid, res)})
            log(f"[{sid}] ok {secs}s {_summ(sid, res)}")
            return res
        except Exception as e:  # noqa: BLE001
            secs = round(time.time() - t0, 2)
            msg = f"{type(e).__name__}: {e}"
            state["steps"][sid] = {"status": "failed", "seconds": secs, "error": msg}
            state["status"] = "failed"
            state["error"] = f"{sid}: {msg}"
            _save(run_dir, state)
            _event(run_dir, {"type": "step_failed", "step": sid, "seconds": secs, "message": msg})
            log(f"[{sid}] failed: {msg}")
            raise

    try:
        # 0. design step
        #    design="auto"  : free-form AI design with template cache (reuse / adapt / fresh)
        #    design="force" : free-form AI design, cache ignored (free redesign)
        #    design="off"   : legacy hard-coded templates (reqspec.TEMPLATES; CLI/tests only)
        mode = str(design or "auto").lower()
        hint0 = case_hint if (case_hint and case_hint in reqspec.TEMPLATES) else None
        pre_parsed: Optional[Dict[str, Any]] = None
        if mode == "off":
            use_design = False
            if not hint0:
                pre_parsed = reqspec.parse_requirement(requirement, use_llm=use_llm)
        else:
            use_design = True

        if use_design:
            def do_design():
                from . import template_cache as tc
                from .designflow import design_case
                tpl, sc = (None, 0.0)
                if mode == "auto" and use_llm:
                    tpl, sc = tc.match(requirement)
                d = None
                used_tpl = None
                if tpl:
                    if tc.same_targets(requirement, tpl):
                        d = tc.reuse(tpl, cases_dir, runs_dir)
                    if d is not None:
                        used_tpl = tpl["id"]
                        state["template_saved"] = tpl["id"]
                        log(f"[design] template cache hit {tpl['id']} (score {sc}) -> reused case {d['case']} (no LLM)")
                    else:
                        log(f"[design] template cache hit {tpl['id']} (score {sc}); adapting cached design ...")
                        d = design_case(requirement, cases_dir, runs_dir, run_dir=run_dir, use_llm=use_llm,
                                        log=log, seed=tc.seed_design(tpl), seed_id=tpl["id"])
                        d["based_on"] = tpl["id"]
                else:
                    if mode == "auto" and use_llm:
                        log(f"[design] no template cache match (best score {sc}); free-form design ...")
                    d = design_case(requirement, cases_dir, runs_dir, run_dir=run_dir, use_llm=use_llm, log=log)
                cautions = list(d.get("cautions") or [])
                for w in (d.get("design_warnings") or []):
                    cautions.append("设计规则提醒：" + w)
                state.update({"case": d["case"], "template": "auto_design", "title": d["title"],
                              "model": d.get("model"),
                              "source": "template_cache" if d.get("reused") else "design", "params": {},
                              "description": d.get("description"), "topology": "",
                              "cautions": cautions, "spec_path": d["spec_path"],
                              "opt_spec_path": None, "designed": True, "design": d,
                              "design_iterations": len(d.get("iterations") or []),
                              "template_used": used_tpl, "design_cache_score": sc})
                _save(run_dir, state)
                return {"case": d["case"], "title": d["title"],
                        "iterations": len(d.get("iterations") or []),
                        "parts": len(d.get("parts") or []), "constraints": d.get("constraints"),
                        "reused": bool(d.get("reused")), "template": used_tpl, "score": sc,
                        "based_on": d.get("based_on")}

            step("design", do_design)

        # 1. requirement -> spec
        def do_spec():
            if state.get("designed"):
                with open(state["spec_path"], encoding="utf-8") as f:
                    spec_d = json.load(f)
                return {"case": state["case"], "title": state["title"], "params": {}, "source": "design",
                        "model": state.get("model"), "constraints": spec_d.get("constraints") or []}
            hint = case_hint if (case_hint and case_hint in reqspec.TEMPLATES) else None
            parsed = pre_parsed or reqspec.parse_requirement(requirement, use_llm=use_llm, template=hint)
            tid = parsed["template"]
            params = parsed["params"]
            if case_hint and case_hint in reqspec.TEMPLATES:
                if case_hint != tid:
                    t = reqspec.TEMPLATES[case_hint]
                    params = dict(t["params"])
                    tid = case_hint
                    parsed["description"] = t["topology"] + "。" + t["summary"]
                    parsed["cautions"] = list(t["cautions"])
                    parsed["summary"] = t["summary"]
                parsed["template"] = tid
                parsed["case"] = tid
            built = reqspec.build_spec(tid, params, cases_dir)
            spec_abs = os.path.join(run_dir, "spec.json")
            dump_json(spec_abs, built["spec"])
            opt_abs = None
            if built["opt_spec"]:
                ospec = dict(built["opt_spec"])
                ospec["spec"] = spec_abs
                opt_abs = os.path.join(run_dir, "opt_spec.json")
                dump_json(opt_abs, ospec)
            dump_json(os.path.join(run_dir, "requirement.json"),
                      {"requirement": requirement, "parsed": parsed, "spec": built["spec"], "opt_spec": built["opt_spec"]})
            state.update({"case": tid, "template": tid, "title": parsed.get("title") or tid,
                          "model": parsed.get("model"), "source": parsed.get("source"),
                          "params": built["params"], "description": parsed.get("description"),
                          "topology": reqspec.TEMPLATES[tid].get("topology"),
                          "cautions": parsed.get("cautions"), "spec_path": spec_abs,
                          "opt_spec_path": opt_abs})
            return {"case": tid, "title": state["title"], "params": built["params"],
                    "source": parsed.get("source"), "model": parsed.get("model"),
                    "constraints": built["spec"]["constraints"]}

        spec_res = step("spec", do_spec)

        # 2. baseline simulation
        def do_base():
            return run_sim_case(state["case"], cases_dir, runs_dir, spec_name=state["spec_path"],
                                tag="agent_base")

        base = step("sim_base", do_base)
        state["base"] = {"metrics": base["metrics"], "constraints": base["constraints"],
                         "passed": base["passed"], "run_dir": base["run_dir"]}
        _save(run_dir, state)

        # 3. optimize (only when baseline fails and template has an opt spec)
        after = base
        if not base["passed"] and state.get("opt_spec_path"):
            def do_opt():
                from .optimize import run_optimize
                opt = run_optimize(state["case"], cases_dir, runs_dir, spec_path=state["opt_spec_path"],
                                   log=lambda *a, **k: None, save=False)
                dump_json(os.path.join(run_dir, "opt.json"), opt)
                return opt

            opt_full = step("optimize", do_opt)
            state["opt"] = _trim_opt(opt_full)
            state["opt"]["trace"] = opt_full.get("trace") or []
            _save(run_dir, state)

            def do_opt_sim():
                return run_sim_case(state["case"], cases_dir, runs_dir, spec_name=state["spec_path"],
                                    params=opt_full.get("best_params") or {}, tag="agent_opt")

            after = step("sim_opt", do_opt_sim)
            state["optimized"] = True
            state["after"] = {"metrics": after["metrics"], "constraints": after["constraints"],
                              "passed": after["passed"], "run_dir": after["run_dir"],
                              "params": opt_full.get("best_params") or {}}
            _save(run_dir, state)
        else:
            state["after"] = state["base"]

        # 4. technical report (charts + schematic + BOM + cautions)
        def do_report():
            return _build_report(run_dir, state, cases_dir)

        step("report", do_report)
        state["status"] = "waiting_approval"
        state["pending"] = "approve"
        _save(run_dir, state)
        _event(run_dir, {"type": "waiting_approval", "step": "report",
                         "message": "技术报告已生成，等待用户确认指标后回写并画 PCB"})
        log("[waiting_approval] 报告已生成，确认后继续（agent resume <run_id>）")
        return _public(state)

    except Exception as e:  # noqa: BLE001
        state["status"] = "failed"
        state["error"] = state.get("error") or f"{type(e).__name__}: {e}"
        _save(run_dir, state)
        _event(run_dir, {"type": "failed", "message": state["error"]})
        return _public(state)


def _summ(sid: str, res: Any) -> str:
    if not isinstance(res, dict):
        return ""
    if sid == "design":
        if res.get("reused"):
            return (f"{res.get('case')} · {res.get('title')} · 复用模板 {res.get('template')}"
                    f"（相似度 {res.get('score')}，未调用 LLM）")
        how = f"基于模板 {res.get('based_on')} 改写" if res.get("based_on") else "自由设计"
        return (f"{res.get('case')} · {res.get('title')} · {how} {res.get('iterations')} 轮迭代 · "
                f"{res.get('parts')} 个器件")
    if sid == "spec":
        return f"{res.get('case')} · {res.get('title')} · 来源 {res.get('source')}"
    if sid in ("sim_base", "sim_opt", "verify"):
        m = res.get("metrics") or {}
        return f"{'通过' if res.get('passed') else '未通过'} · " + ", ".join(
            f"{k}={v:.4g}" for k, v in list(m.items())[:3] if isinstance(v, (int, float)))
    if sid == "optimize":
        bp = res.get("best_params") or {}
        return " ".join(f"{k}={v:g}" for k, v in bp.items()) + f" · spec_passed={res.get('spec_passed')}"
    if sid == "report":
        return f"{len(res.get('assets') or [])} 个图表/图片"
    if sid == "pcb":
        return f"DRC={'通过' if res.get('drc_passed') else '未通过'} · {res.get('writeback', '')}"
    if sid == "final_report":
        n = res.get("fab_files") or 0
        txt = "报告已归档" + (f" · 制造包 {n} 个文件" if n else "")
        d = res.get("dfm") or {}
        s = d.get("summary") or {}
        if s:
            txt += f" · 自检 通过{s.get('pass', 0)}/提醒{s.get('warn', 0)}/阻断{s.get('fail', 0)}"
        return txt
    if sid == "apply":
        return "回写 " + ", ".join(f"{c.get('ref')}→{c.get('after')}" for c in (res.get("changed") or []))
    return ""


def _public(state: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("run_id", "status", "pending", "requirement", "case", "template", "title", "model", "source",
            "params", "description", "topology", "cautions", "optimized", "steps", "base", "after", "opt",
            "verify", "pcb", "dfm", "report_md", "assets", "error", "dir", "started", "designed",
            "design_iterations", "template_used", "template_saved", "design_cache_score")
    out = {k: state.get(k) for k in keys}
    if isinstance(out.get("opt"), dict) and "trace" in out["opt"]:
        out["opt"] = {k: v for k, v in out["opt"].items() if k != "trace"}
    return out


def _load(run_id: str, runs_dir: str) -> (str, Dict[str, Any]):
    run_dir = os.path.join(agent_runs_dir(runs_dir), run_id)
    p = os.path.join(run_dir, "state.json")
    if not os.path.exists(p):
        raise RuntimeError(f"agent run not found: {run_id}")
    with open(p, encoding="utf-8") as f:
        return run_dir, json.load(f)


def status_agent(run_id: str, runs_dir: str) -> Dict[str, Any]:
    _rd, state = _load(run_id, runs_dir)
    out = _public(state)
    out["events"] = _events(_rd)
    return out


def _events(run_dir: str, limit: int = 200) -> List[Dict[str, Any]]:
    p = os.path.join(run_dir, "events.jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    out = []
    for ln in lines[-limit:]:
        try:
            out.append(json.loads(ln))
        except Exception:
            pass
    return out


def resume_agent(run_id: str, cases_dir: str, runs_dir: str, approve: bool = True, log=print) -> Dict[str, Any]:
    run_dir, state = _load(run_id, runs_dir)
    st = state.get("status")
    if st not in ("waiting_approval", "running", "failed"):
        raise RuntimeError(f"run {run_id} is {st}, not waiting_approval")
    if st != "waiting_approval":
        # recovery: re-run from the first step that did not finish (e.g. after a stuck lceda-pro call)
        for sid in ("apply", "verify", "pcb", "final_report"):
            rec = (state.get("steps") or {}).get(sid)
            if rec is None:
                break
            if rec.get("status") != "ok":
                state["steps"].pop(sid, None)
                break
        state["status"] = "running"
        state["pending"] = None
        state["error"] = None
        _save(run_dir, state)
        _event(run_dir, {"type": "resume", "message": "从上次中断处继续"})
        log(f"[resume] recovering run {run_id}")
    if not approve:
        state["status"] = "rejected"
        state["pending"] = None
        _save(run_dir, state)
        _event(run_dir, {"type": "rejected", "message": "用户未确认，流程结束"})
        return _public(state)
    state["status"] = "running"
    state["pending"] = None
    _save(run_dir, state)
    _event(run_dir, {"type": "approved", "message": "用户已确认报告，开始回写与 PCB"})
    # user said "可用" -> distil the accepted design into the template cache (unless already cached)
    if state.get("designed") and not state.get("template_saved"):
        try:
            from . import template_cache as tc
            tpl = tc.save_from_state(state, cases_dir)
            if tpl:
                state["template_saved"] = tpl["id"]
                _save(run_dir, state)
                _event(run_dir, {"type": "log", "step": "approve",
                                 "message": f"用户确认可用，设计已存为模板 {tpl['id']}"})
                log(f"[approve] design saved as template {tpl['id']}")
        except Exception as e:  # noqa: BLE001
            _event(run_dir, {"type": "log", "step": "approve", "message": f"模板保存跳过：{e}"})

    def step(sid: str, fn):
        rec = (state.get("steps") or {}).get(sid)
        if rec and rec.get("status") == "ok":
            cached = {"apply": {"changed": (state.get("verify") or {}).get("changed") or []},
                      "verify": state.get("verify"), "pcb": state.get("pcb"),
                      "final_report": {"report": state.get("report_md")}}.get(sid)
            return cached if cached is not None else {}
        state["steps"][sid] = {"status": "running", "started": now_stamp()}
        _save(run_dir, state)
        _event(run_dir, {"type": "step_start", "step": sid})
        t0 = time.time()
        try:
            res = fn()
            secs = round(time.time() - t0, 2)
            state["steps"][sid] = {"status": "ok", "seconds": secs}
            _save(run_dir, state)
            _event(run_dir, {"type": "step_ok", "step": sid, "seconds": secs, "summary": _summ(sid, res)})
            log(f"[{sid}] ok {secs}s {_summ(sid, res)}")
            return res
        except Exception as e:  # noqa: BLE001
            secs = round(time.time() - t0, 2)
            msg = f"{type(e).__name__}: {e}"
            state["steps"][sid] = {"status": "failed", "seconds": secs, "error": msg}
            state["status"] = "failed"
            state["error"] = f"{sid}: {msg}"
            _save(run_dir, state)
            _event(run_dir, {"type": "step_failed", "step": sid, "seconds": secs, "message": msg})
            log(f"[{sid}] failed: {msg}")
            raise

    try:
        case = _load_case(state["case"], cases_dir)

        # 5. write-back best params into the schematic (if optimized)
        def do_apply():
            if state.get("optimized") and state.get("opt", {}).get("best_params"):
                res = ap.apply_values(case, state["opt"]["best_params"], cases_dir)
                res.pop("netlist", None)
                # re-export BOM after write-back so the final report shows the real values
                try:
                    from .lceda import Lceda
                    lc = Lceda()
                    sid = lc.open(ap.eprj_path(case), headless=True)
                    try:
                        lc.activate(sid, timeout_ms=120000)
                        bom = lc.invoke_file(sid, "export_bom.js", {"name": "BOM"}, timeout_ms=120000)
                        bp = os.path.join(run_dir, "bom_after.csv")
                        with open(bp, "w", encoding="utf-8", newline="\n") as f:
                            f.write(bom.get("text") or "")
                        state["bom_path"] = bp
                    finally:
                        lc.close(sid, destroy=True)
                except Exception as e:  # noqa: BLE001
                    _event(run_dir, {"type": "log", "step": "apply", "message": f"BOM re-export skipped: {e}"})
                return res
            return {"changed": [], "skipped": True}

        applied = step("apply", do_apply)

        # 6. re-export netlist + simulate (verify)
        def do_verify():
            text = ap.export_netlist(case)
            v = run_sim_case(state["case"], cases_dir, runs_dir, spec_name=state["spec_path"],
                             netlist_text=text, tag="agent_verify")
            expect = (state.get("after") or {}).get("metrics") or {}
            devs = {}
            for k, ev in expect.items():
                if isinstance(ev, (int, float)) and abs(ev) > 1e-12 and isinstance(v["metrics"].get(k), (int, float)):
                    devs[k] = abs(v["metrics"][k] - ev) / abs(ev)
            out = {"changed": applied.get("changed") or [], "passed": v["passed"],
                   "constraints": v["constraints"], "metrics": v["metrics"],
                   "deviations": devs, "max_deviation": max(devs.values()) if devs else 0.0,
                   "tolerance": 0.01, "run_dir": v["run_dir"]}
            dump_json(os.path.join(run_dir, "verify.json"), out)
            return out

        ver = step("verify", do_verify)
        state["verify"] = ver
        _save(run_dir, state)

        # 7. PCB build (only if the case defines a board layout)
        def do_pcb():
            if not case.get("board"):
                # generic PCB pipeline (auto footprint / layout / board outline / route / DRC / Gerber)
                out_dir = os.path.join(runs_dir, "pcb", f"{state['run_id']}_pcb")
                layout_path = os.path.join(cases_dir, state["case"], "layout.json")
                locked = None
                locked_from = None
                if os.path.isfile(layout_path):
                    try:
                        with open(layout_path, encoding="utf-8") as f:
                            lj = json.load(f)
                        locked = lj.get("positions") or None
                        locked_from = "case" if locked else None
                    except Exception:  # noqa: BLE001
                        locked = None
                if not locked and state.get("template_used"):
                    # M4: a template can carry the validated layout of its accepted run ->
                    # reuse it as locked positions for the refs still present in this design
                    try:
                        from . import template_cache as tc
                        tpl = tc.get_by_id(state["template_used"]) or {}
                        tpos = (tpl.get("layout") or {}).get("positions") or {}
                        refs = {p.get("ref") for p in ((state.get("design") or {}).get("parts") or []) if p.get("ref")}
                        if tpos and refs:
                            locked = {k: v for k, v in tpos.items() if k in refs} or None
                            if locked:
                                locked_from = "template"
                    except Exception:  # noqa: BLE001
                        locked = None
                rail_cur = ((state.get("design") or {}).get("estimate") or {}).get("rail_currents_a") or None
                gres = pcbmod.pcb_from_project(ap.eprj_path(case), out_dir=out_dir, log=lambda *a, **k: None,
                                               locked_positions=locked, power_currents=rail_cur)
                if gres.get("passed") and (gres.get("inspect") or {}).get("components"):
                    try:
                        positions = {c["ref"]: {"x": c["x"], "y": c["y"], "rotation": c["rotation"],
                                                "layer": c["layer"]}
                                     for c in gres["inspect"]["components"] if c.get("ref")}
                        dump_json(layout_path, {
                            "case": state["case"], "board": gres.get("board"), "positions": positions,
                        })
                        try:
                            from . import template_cache as tc
                            tc.update_layout(state["case"], positions, gres.get("board"))
                        except Exception:  # noqa: BLE001
                            pass
                    except Exception as e:  # noqa: BLE001
                        _event(run_dir, {"type": "log", "step": "pcb", "message": f"layout save skipped: {e}"})
                png_src = os.path.join(out_dir, "pcb.png")
                board_png = None
                if os.path.isfile(png_src):
                    import shutil
                    dst = os.path.join(run_dir, "assets", "pcb.png")
                    shutil.copyfile(png_src, dst)
                    board_png = "assets/pcb.png"
                auto = (gres.get("stages") or {}).get("auto") or {}
                route = (gres.get("stages") or {}).get("route") or {}
                fp = gres.get("footprint") or {}
                out = {"skipped": False, "passed": gres.get("passed"), "drc_passed": gres.get("drc_passed"),
                       "drc_total": route.get("drc_total"), "board": gres.get("board"),
                       "components": auto.get("count"), "autoroute": route.get("autoroute"),
                       "route_ms": route.get("route_ms"), "writeback": route.get("writeback", ""),
                       "files": gres.get("files"), "fab_zip": gres.get("fab_zip"), "fab_dir": out_dir,
                       "board_png": board_png, "seconds": gres.get("seconds"), "error": gres.get("error"),
                       "generic": True, "footprint_blocked": bool(gres.get("footprint_blocked")),
                       "inspect": gres.get("inspect"),
                       "attempts": (gres.get("stages") or {}).get("attempts"),
                       "layout_rules": (auto.get("layout_rules") or {}),
                       "mounting_holes": (gres.get("stages") or {}).get("mounting_holes"),
                       "pour": (gres.get("stages") or {}).get("pour"),
                       "power_nets": route.get("power_nets") or [],
                       "power_width_mil": route.get("power_width_mil"),
                       "power_width_plan": route.get("power_widths_plan") or {},
                       "power_currents": rail_cur or {},
                       "power_widths": route.get("power_widths") or {},
                       "layout_locked": bool(locked), "layout_locked_from": locked_from,
                       "footprint": {"assigned": fp.get("assigned") or [], "kept": fp.get("kept"),
                                     "unresolved": fp.get("unresolved") or [], "failed": fp.get("failed") or [],
                                     "error": fp.get("error")}}
                dump_json(os.path.join(run_dir, "pcb.json"), out)
                return out
            res = pcbmod.pcb_build(state["case"], cases_dir, runs_dir, log=lambda *a, **k: None)
            png_src = os.path.join(cases_dir, state["case"], "fab", "pcb.png")
            board_png = None
            if os.path.isfile(png_src):
                import shutil
                dst = os.path.join(run_dir, "assets", "pcb.png")
                shutil.copyfile(png_src, dst)
                board_png = "assets/pcb.png"
            out = {"skipped": False, "passed": res.get("passed"), "drc_passed": res.get("drc_passed"),
                   "drc_total": res.get("drc_total", (res.get("steps", {}).get("route") or {}).get("drc_total")),
                   "board": res.get("board"), "components": (res.get("steps", {}).get("prep") or {}).get("count"),
                   "autoroute": (res.get("steps", {}).get("route") or {}).get("autoroute"),
                   "route_ms": (res.get("steps", {}).get("route") or {}).get("route_ms"),
                   "writeback": (res.get("steps", {}).get("route") or {}).get("writeback"),
                   "files": res.get("files"), "fab_zip": res.get("fab_zip"), "fab_dir": res.get("fab_dir"),
                   "board_png": board_png, "seconds": res.get("seconds"), "error": res.get("error"),
                   "inspect": res.get("inspect")}
            dump_json(os.path.join(run_dir, "pcb.json"), out)
            return out

        pcb_res = step("pcb", do_pcb)
        state["pcb"] = pcb_res
        _save(run_dir, state)

        # 8. final report (with verify + pcb + manufacturing package) + copy to cases/<id>/reports/<run_id>/
        def do_final():
            import shutil
            pcb_res = state.get("pcb") or {}
            fab_files = 0
            # 只有真正出了板（有板框或已通过）才打包制造文件和做 DFM；
            # 桥/EDA 打开失败等早期错误时 pcb 里可能残留空 fab_dir，不应把它当成品。
            pcb_built = bool(pcb_res.get("board") or pcb_res.get("passed"))
            if pcb_res and not pcb_res.get("skipped") and pcb_res.get("fab_dir") and pcb_built:
                sch_png = os.path.join(run_dir, "assets", "schematic.png")
                packed = pcbmod.pack_fab(run_dir, state["case"], pcb_res, cases_dir=cases_dir,
                                         report_md=os.path.join(run_dir, REPORT_NAME),
                                         schematic_png=sch_png if os.path.isfile(sch_png) else None)
                state["pcb"] = packed
                _save(run_dir, state)
                fab_files = len(packed.get("fab_manifest") or [])
                # pre-order DFM self check (M1 + M3): deterministic rules on fab files + PCB geometry
                from . import dfm as dfmmod
                rep = dfmmod.run_checks(run_dir, state["case"], state["pcb"], cases_dir=cases_dir, log=log)
                state["dfm"] = rep
                _save(run_dir, state)
            r = _build_report(run_dir, state, cases_dir)
            if fab_files:
                state["pcb"] = pcbmod.attach_fab_report(run_dir, state["case"], state["pcb"],
                                                        os.path.join(run_dir, REPORT_NAME))
                fab_files = len(state["pcb"].get("fab_manifest") or []) or fab_files
                _save(run_dir, state)
            dst_dir = os.path.join(cases_dir, state["case"], "reports", state["run_id"])
            os.makedirs(dst_dir, exist_ok=True)
            shutil.copyfile(os.path.join(run_dir, REPORT_NAME), os.path.join(dst_dir, REPORT_NAME))
            assets = os.path.join(run_dir, "assets")
            if os.path.isdir(assets):
                shutil.copytree(assets, os.path.join(dst_dir, "assets"), dirs_exist_ok=True)
            fab_zip = (state.get("pcb") or {}).get("fab_zip")
            if fab_files and fab_zip and os.path.isfile(fab_zip):
                shutil.copyfile(fab_zip, os.path.join(dst_dir, os.path.basename(fab_zip)))
            return {"report": r["report"], "copied_to": dst_dir, "fab_files": fab_files,
                    "dfm": state.get("dfm")}

        step("final_report", do_final)
        state["status"] = "done"
        _save(run_dir, state)
        _event(run_dir, {"type": "done", "message": "全流程完成：报告、回写复验、PCB 出板与制造包归档"})
        log("[done] 全流程完成")
        return _public(state)

    except Exception as e:  # noqa: BLE001
        state["status"] = "failed"
        state["error"] = state.get("error") or f"{type(e).__name__}: {e}"
        _save(run_dir, state)
        _event(run_dir, {"type": "failed", "message": state["error"]})
        return _public(state)


def list_agent_runs(runs_dir: str, limit: int = 20) -> List[Dict[str, Any]]:
    base = agent_runs_dir(runs_dir)
    out = []
    for rid in sorted(os.listdir(base), reverse=True)[:limit]:
        p = os.path.join(base, rid, "state.json")
        if not os.path.exists(p):
            continue
        try:
            s = json.load(open(p, encoding="utf-8"))
            out.append({"run_id": s.get("run_id", rid), "status": s.get("status"), "title": s.get("title"),
                        "case": s.get("case"), "requirement": (s.get("requirement") or "")[:120],
                        "started": s.get("started")})
        except Exception:
            pass
    return out
