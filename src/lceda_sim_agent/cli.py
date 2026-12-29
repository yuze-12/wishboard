# -*- coding: utf-8 -*-
"""CLI for lceda-sim-agent (W1: doctor / search / build / inspect)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

from . import __version__
from .lceda import Lceda, LcedaError, parse_json

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CASES_DIR = os.path.join(ROOT, "cases")
RUNS_DIR = os.path.join(ROOT, "runs")
MODELS_DIR = os.path.join(ROOT, "models")


def _dump(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _load_case(case_id):
    p = os.path.join(CASES_DIR, case_id, "case.json")
    if not os.path.exists(p):
        raise SystemExit(f"case not found: {p}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def cmd_doctor(args):
    lc = Lceda()
    info = {"ok": True, "version": lc.version(), "cli": lc.cli, "doctor": lc.doctor()}
    print(json.dumps(info, ensure_ascii=False, indent=2))


def cmd_search(args):
    lc = Lceda()
    sid = lc.open(None, headless=True)
    try:
        res = lc.invoke_file(sid, "probe_search.js", {"queries": args.queries, "limit": args.limit})
        print(json.dumps(res, ensure_ascii=False, indent=2))
    finally:
        lc.close(sid, destroy=True)


def _project_dir(case):
    return os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects", case["friendly"])


def _eprj_path(case):
    d = _project_dir(case)
    return os.path.join(d, case["friendly"] + ".eprj3")


def cmd_build(args):
    case = _load_case(args.case)
    lc = Lceda()
    t0 = time.time()
    summary = {"case": case["id"], "steps": {}}
    eprj = _eprj_path(case)
    existing = os.path.exists(eprj)
    if existing and not args.rebuild:
        raise SystemExit(
            f"project already exists: {eprj}\nuse `build --rebuild {case['id']}` to clear and rebuild it in place"
        )
    sid = lc.open(eprj if existing else None, headless=True)
    try:
        if existing:
            lc.activate(sid)
            summary["steps"]["clear"] = lc.invoke_file(sid, "clear_schematic.js")
            summary["steps"]["create"] = {"reused": True, "project": case["friendly"]}
        else:
            summary["steps"]["create"] = lc.invoke_file(sid, "create_project.js", {
                "friendly": case["friendly"], "name": case["name"],
                "description": case.get("description", ""),
            })
        placed = lc.invoke_file(sid, "place_components.js", {"parts": case["parts"]})
        summary["steps"]["place"] = placed
        wired = lc.invoke_file(sid, "wire_nets.js", {"nets": case["nets"], "len": 30})
        summary["steps"]["wire"] = wired
        wired_pins = {ref: [str(p) for p in pins.keys()] for ref, pins in case["nets"].items()}
        nc = lc.invoke_file(sid, "nc_pins.js", {"wired": wired_pins})
        summary["steps"]["nc"] = nc
        lc.save(sid)
        erc = lc.invoke_file(sid, "check_erc.js")
        summary["steps"]["erc"] = erc
        nl = lc.invoke_file(sid, "export_netlist.js", {"name": case["id"]})
        bom = lc.invoke_file(sid, "export_bom.js", {"name": "BOM"})
        case_dir = os.path.join(CASES_DIR, case["id"])
        _dump(os.path.join(case_dir, "netlist.net"), nl["text"])
        _dump(os.path.join(case_dir, "bom.csv"), bom["text"])
        summary["netlist_chars"] = len(nl["text"])
        summary["bom_rows"] = max(0, len(bom["text"].strip().splitlines()) - 1)
        summary["seconds"] = round(time.time() - t0, 1)
        _dump(os.path.join(case_dir, "build.json"),
              json.dumps(summary, ensure_ascii=False, indent=2))
        print(json.dumps({
            "case": case["id"], "seconds": summary["seconds"],
            "placed": placed.get("count"), "stubs": wired.get("stubs"),
            "wire_errors": wired.get("errors"), "nc": nc.get("marked"),
            "erc": {"violations": erc.get("violations"), "passed": erc.get("passed"),
                    "detail": erc.get("detail")},
            "netlist_chars": summary["netlist_chars"], "bom_rows": summary["bom_rows"],
        }, ensure_ascii=False, indent=2))
    finally:
        lc.close(sid, destroy=True)
    # mirror the LCEDA project folder into the repo so the case is self-contained
    src = _project_dir(case)
    dst = os.path.join(CASES_DIR, case["id"], "project")
    if os.path.isdir(src):
        shutil.copytree(src, dst, dirs_exist_ok=True)
        print(f"project mirrored -> {dst}")


def cmd_inspect(args):
    case = _load_case(args.case)
    proj = _project_dir(case)
    eprj = _eprj_path(case)
    if not os.path.exists(eprj):
        raise SystemExit(f"project file not found: {eprj}")
    lc = Lceda()
    sid = lc.open(eprj, headless=True)
    try:
        page = lc.activate(sid)
        erc = lc.invoke_file(sid, "check_erc.js")
        nl = lc.invoke_file(sid, "export_netlist.js", {"name": case["id"]})
        print(json.dumps({
            "case": case["id"], "project": proj, "page": page.get("page"),
            "erc": {"violations": erc.get("violations"), "passed": erc.get("passed"),
                    "detail": erc.get("detail")},
            "netlist_chars": len(nl["text"]),
        }, ensure_ascii=False, indent=2))
    finally:
        lc.close(sid, destroy=True)


def _ir_and_case(case_id):
    from .netlist import load_ir
    case = _load_case(case_id)
    ir = load_ir(os.path.join(CASES_DIR, case_id), case_id)
    return case, ir


def cmd_ir(args):
    case, ir = _ir_and_case(args.case)
    out = os.path.join(CASES_DIR, args.case, "circuit_ir.json")
    _dump(out, json.dumps(ir, ensure_ascii=False, indent=2))
    print(json.dumps({
        "case": args.case, "components": len(ir["components"]), "nets": len(ir["nets"]),
        "out": out,
    }, ensure_ascii=False, indent=2))


def cmd_map(args):
    from .models import map_ir
    case, ir = _ir_and_case(args.case)
    m = map_ir(ir)
    out = os.path.join(CASES_DIR, args.case, "mapping.json")
    _dump(out, json.dumps(m, ensure_ascii=False, indent=2))
    kinds = {}
    for it in m["items"]:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    print(json.dumps({
        "case": args.case, "mapped": m["mapped"], "total": m["total"], "kinds": kinds,
        "unmapped": m["unmapped"], "notes": m["notes"], "out": out,
    }, ensure_ascii=False, indent=2))


def cmd_spice(args):
    from .models import map_ir
    from .spice import generate
    case, ir = _ir_and_case(args.case)
    m = map_ir(ir)
    libs = [os.path.join(MODELS_DIR, "opamp.lib"), os.path.join(MODELS_DIR, "discrete.lib")]
    analyses = ["ac", "tran"] if args.all else [args.analysis]
    outs = []
    for a in analyses:
        txt = generate(ir, m, analysis=a, lib_paths=libs, title=case["id"])
        p = os.path.join(CASES_DIR, args.case, f"sim_{a}.cir")
        _dump(p, txt)
        outs.append(p)
    print(json.dumps({"case": args.case, "outputs": outs}, ensure_ascii=False, indent=2))


def _spec(case_id):
    p = os.path.join(CASES_DIR, case_id, "spec.json")
    if not os.path.exists(p):
        raise SystemExit(f"spec not found: {p}")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def cmd_sim(args):
    from .simrun import run_sim_case

    _load_case(args.case)
    spec = _spec(args.case)
    analyses = [a.strip() for a in (args.analyses or ",".join(spec.get("analyses", ["ac"]))).split(",") if a.strip()]
    res = run_sim_case(args.case, CASES_DIR, RUNS_DIR, analyses=analyses, save=not args.no_save)
    print(json.dumps({k: res.get(k) for k in ("case", "run_dir", "analyses", "metrics", "constraints", "passed")},
                     ensure_ascii=False, indent=2))


def _print_agent(res):
    print(f"agent run={res.get('run_id')} status={res.get('status')} case={res.get('case')} title={res.get('title')}")
    for sid, s in (res.get("steps") or {}).items():
        extra = f" {s.get('seconds')}s" if s.get("seconds") else ""
        if s.get("error"):
            extra += f" error={s['error']}"
        print(f"  [{sid:12s}] {s.get('status'):10s}{extra}")
    b = res.get("base") or {}
    a = res.get("after") or {}
    if b:
        print(f"  基线: {'通过' if b.get('passed') else '未通过'} | 优化后: "
              f"{'通过' if a.get('passed') else '未通过'}" if res.get("optimized") else
              f"  基线: {'通过' if b.get('passed') else '未通过'}")
    if res.get("opt"):
        print("  优化:", res["opt"].get("best_params"))
    if res.get("report_md"):
        print("  报告:", res["report_md"])
    if res.get("pcb"):
        p = res["pcb"]
        print("  PCB:", "skipped" if p.get("skipped") else f"DRC={'通过' if p.get('drc_passed') else '未通过'} zip={p.get('fab_zip')}")
    if res.get("status") == "waiting_approval":
        print(f"  待确认 → 运行: agent resume {res.get('run_id')}")
    if res.get("error"):
        print("  error:", res["error"])


def cmd_agent(args):
    from . import agentflow as af
    act = args.action
    quiet = (lambda *a, **k: None) if args.json else print
    if act == "run":
        if not args.text:
            raise SystemExit("agent run needs a requirement text")
        res = af.run_agent(args.text, CASES_DIR, RUNS_DIR, case_hint=args.case,
                           use_llm=not args.no_llm, log=quiet, design=getattr(args, "design", "auto"))
        if args.auto_approve and res.get("status") == "waiting_approval":
            res = af.resume_agent(res["run_id"], CASES_DIR, RUNS_DIR, approve=True, log=quiet)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_agent(res)
        return
    if act == "status":
        res = af.status_agent(args.text, RUNS_DIR)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_agent(res)
        return
    if act == "resume":
        res = af.resume_agent(args.text, CASES_DIR, RUNS_DIR, approve=not args.reject, log=quiet)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_agent(res)
        return
    if act == "list":
        res = {"runs": af.list_agent_runs(RUNS_DIR)}
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        for r in res["runs"]:
            print(f"{r['run_id']:26s} {r.get('status'):16s} {r.get('case') or '':18s} {r.get('requirement', '')}")
        return
    raise SystemExit(f"unknown agent action {act!r}")


def _parse_fp_map(text):
    out = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            raise RuntimeError(f"bad --footprint-map item: {part} (expected REF=Cxxxx)")
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            out[k] = v
    return out


def cmd_pcb_project(args):
    from .pcb import pcb_from_project
    res = pcb_from_project(args.project, out_dir=args.out, width_mm=args.width_mm, height_mm=args.height_mm,
                           layout=("none" if args.no_layout else "auto"), margin_mm=args.margin_mm,
                           step=args.step, spread=args.spread,
                           auto_footprint=(not args.no_auto_footprint),
                           default_package=args.default_package,
                           footprint_map=(_parse_fp_map(args.footprint_map) or None),
                           layout_rules=(not getattr(args, "no_layout_rules", False)),
                           mounting_holes=(not getattr(args, "no_mounting_holes", False)),
                           mounting_hole_mm=getattr(args, "mounting_hole_mm", 3.0),
                           mounting_inset_mm=getattr(args, "mounting_inset_mm", 2.5),
                           pour=(not getattr(args, "no_pour", False)),
                           power_currents=(_parse_fp_map(getattr(args, "power_currents", None)) or None),
                           log=(lambda *a, **k: None) if args.json else print)
    if args.json:
        keys = ("name", "project", "passed", "error", "seconds", "board", "drc_passed", "files", "fab_zip",
                "out_dir", "footprint", "mounting_holes", "pour")
        out = {k: res.get(k) for k in keys}
        out["mounting_holes"] = (res.get("stages") or {}).get("mounting_holes")
        out["pour"] = (res.get("stages") or {}).get("pour")
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        b = res.get("board") or {}
        print(f"pcb-project {res['name']}: passed={res['passed']} drc={res.get('drc_passed')} "
              f"board={b.get('width_mm', 0):.1f}x{b.get('height_mm', 0):.1f} mm files={len(res.get('files') or [])}")
        fr = res.get("footprint") or {}
        if fr and not fr.get("error"):
            print(f"  footprint: assigned={len(fr.get('assigned') or [])} kept={fr.get('kept')} "
                  f"unresolved={len(fr.get('unresolved') or [])} failed={len(fr.get('failed') or [])}")
        if res.get("fab_zip"):
            print("  fab zip:", res["fab_zip"])
        if res.get("error"):
            print("  error:", res["error"])


def cmd_pcb(args):
    from .pcb import pcb_build
    stages = [s.strip() for s in args.stages.split(",") if s.strip()] if args.stages else None
    res = pcb_build(args.case, CASES_DIR, RUNS_DIR, stages=stages, out_dir=args.out,
                    timeout_s=args.timeout, step=args.step, force=args.force,
                    mirror=not args.no_mirror,
                    log=(lambda *a, **k: None) if args.json else print)
    if args.json:
        keys = ("case", "passed", "error", "seconds", "board", "drc_passed", "files", "fab_zip", "fab_dir")
        print(json.dumps({k: res.get(k) for k in keys}, ensure_ascii=False, indent=2))
    else:
        print(f"pcb {res['case']}: passed={res['passed']} drc_passed={res.get('drc_passed')} "
              f"seconds={res.get('seconds')} files={len(res.get('files') or [])}")
        if res.get("fab_zip"):
            print("  fab zip:", res["fab_zip"])
        if res.get("error"):
            print("  error:", res["error"])


def cmd_flow(args):
    from . import flow as fl

    act = args.action
    if act == "list":
        res = {"flows": fl.list_flows()}
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        for f in res["flows"]:
            print(f"{f.get('name', ''):24s} {f.get('title', '')}")
            print("    steps: " + " -> ".join(f.get("steps") or []) + (f"  ({f['error']})" if f.get("error") else ""))
        return
    if act == "run":
        if not args.name:
            raise SystemExit("flow run needs a flow name")
        res = fl.run_flow(args.name, auto_approve=args.auto_approve, dry_run=args.dry_run,
                          log=(lambda *a, **k: None) if args.json else print)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_flow(res)
        return
    if act == "status":
        res = fl.flow_status(args.name)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_flow(res)
        return
    if act == "resume":
        res = fl.resume_flow(args.name, auto_approve=args.auto_approve,
                             log=(lambda *a, **k: None) if args.json else print)
        if args.json:
            return print(json.dumps(res, ensure_ascii=False, indent=2))
        _print_flow(res)
        return
    raise SystemExit(f"unknown flow action {act!r}")


def _print_flow(res):
    if res.get("dry_run"):
        print(f"dry-run {res['flow']} ({res['case']})")
        for s in res["steps"]:
            print(f"  [{s['id']}] {s['use']} args={s['args']} gate={s.get('gate')} approve={s['approve']}")
        return
    print(f"flow {res.get('flow')} run={res.get('run_id')} case={res.get('case')} status={res.get('status')}")
    for sid, s in (res.get("steps") or {}).items():
        extra = ""
        if s.get("gate"):
            extra += f" gate={s['gate']}"
        if s.get("error"):
            extra += f" error={s['error']}"
        print(f"  [{sid:7s}] {s.get('use', ''):9s} {s.get('status'):16s} {s.get('seconds', '') or ''}s{extra}")
    if res.get("pending"):
        print(f"  pending approval: {res['pending']} -> run `flow resume {res.get('run_id')}`")
    if res.get("gate_failures"):
        print("  gate failures:", res["gate_failures"])
    if res.get("rolled_back_to"):
        print("  rolled back to:", res["rolled_back_to"])
    if res.get("error"):
        print("  error:", res["error"])


def cmd_optimize(args):
    from .optimize import run_optimize
    res = run_optimize(args.case, CASES_DIR, RUNS_DIR, spec_path=args.spec, max_iter=args.max_iter,
                       log=(lambda *a, **k: None) if args.json else print, save=not args.no_save)
    if args.json:
        keys = ("case", "dir", "base_params", "best_params", "best_metrics", "objective", "violation",
                "feasible", "spec_passed", "spec_constraints", "e96", "evaluations", "iterations", "seconds")
        print(json.dumps({k: res.get(k) for k in keys}, ensure_ascii=False, indent=2))


def cmd_montecarlo(args):
    from .mc import run_mc
    res = run_mc(args.case, CASES_DIR, RUNS_DIR, spec_path=args.spec, n=args.n, seed=args.seed,
                 log=(lambda *a, **k: None) if args.json else print, save=not args.no_save)
    if args.json:
        keys = ("case", "dir", "n", "seed", "dist", "passed", "failed", "yield_pct", "stats",
                "most_sensitive", "report", "seconds")
        print(json.dumps({k: res.get(k) for k in keys}, ensure_ascii=False, indent=2))


def main(argv=None):
    p = argparse.ArgumentParser(prog="lceda-sim-agent", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("doctor", help="check lceda-pro CLI and bridge state").set_defaults(fn=cmd_doctor)

    sp = sub.add_parser("search", help="search LCEDA device library")
    sp.add_argument("queries", nargs="+")
    sp.add_argument("--limit", type=int, default=5)
    sp.set_defaults(fn=cmd_search)

    sp = sub.add_parser("build", help="build a case .eprj3 project from cases/<id>/case.json")
    sp.add_argument("case")
    sp.add_argument("--rebuild", action="store_true", help="clear and rebuild an existing case project in place")
    sp.set_defaults(fn=cmd_build)

    sp = sub.add_parser("inspect", help="open an existing case project, run ERC and export netlist")
    sp.add_argument("case")
    sp.set_defaults(fn=cmd_inspect)

    sp = sub.add_parser("ir", help="parse netlist.net into circuit_ir.json")
    sp.add_argument("case")
    sp.set_defaults(fn=cmd_ir)

    sp = sub.add_parser("map", help="map components to SPICE models (mapping.json, reports unmapped)")
    sp.add_argument("case")
    sp.set_defaults(fn=cmd_map)

    sp = sub.add_parser("spice", help="generate ngspice netlist (sim_ac.cir / sim_tran.cir)")
    sp.add_argument("case")
    sp.add_argument("--analysis", choices=["ac", "tran"], default="ac")
    sp.add_argument("--all", action="store_true", help="generate both ac and tran")
    sp.set_defaults(fn=cmd_spice)

    sp = sub.add_parser("sim", help="run ngspice + compute metrics + evaluate constraints (spec.json)")
    sp.add_argument("case")
    sp.add_argument("--analyses", default=None, help="comma separated, default from spec.json")
    sp.add_argument("--timeout", type=float, default=180)
    sp.add_argument("--no-save", action="store_true", help="do not overwrite cases/<id>/metrics.json")
    sp.add_argument("--json", action="store_true", help="JSON output (always JSON; accepted for symmetry)")
    sp.set_defaults(fn=cmd_sim)

    sp = sub.add_parser("optimize", help="pattern-search optimisation with E96 snapping (cases/<id>/opt_spec.json)")
    sp.add_argument("case")
    sp.add_argument("--spec", default=None, help="path to opt_spec.json (default cases/<id>/opt_spec.json)")
    sp.add_argument("--max-iter", type=int, default=None)
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--no-save", action="store_true", help="do not overwrite cases/<id>/opt.json")
    sp.set_defaults(fn=cmd_optimize)

    sp = sub.add_parser("montecarlo", help="tolerance Monte Carlo + sensitivity (cases/<id>/mc_spec.json)")
    sp.add_argument("case")
    sp.add_argument("--spec", default=None, help="path to mc_spec.json (default cases/<id>/mc_spec.json)")
    sp.add_argument("--n", type=int, default=None)
    sp.add_argument("--seed", type=int, default=None)
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--no-save", action="store_true", help="do not overwrite cases/<id>/mc.json")
    sp.set_defaults(fn=cmd_montecarlo)

    sp = sub.add_parser("agent", help="requirement -> spec -> sim/optimize -> report -> approve -> write-back -> PCB")
    sp.add_argument("action", choices=["run", "status", "resume", "list"])
    sp.add_argument("text", nargs="?", help="requirement text (run) or run_id (status/resume)")
    sp.add_argument("--case", default=None, help="force a template case (c1_ne5532_amp / c2_bpf_20k / c3_sk_lpf_1k)")
    sp.add_argument("--no-llm", action="store_true", help="use rule-based requirement parsing")
    sp.add_argument("--auto-approve", action="store_true", help="resume immediately after the report")
    sp.add_argument("--reject", action="store_true", help="reject a waiting_approval run")
    sp.add_argument("--design", choices=["auto", "force", "off"], default="auto",
                    help="design mode: auto (default: template cache reuse/adapt + free-form AI design), "
                         "force (free design, ignore cache), off (legacy built-in templates)")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_agent)

    sp = sub.add_parser("pcb-project", help="generic PCB for ANY .eprj3 project: sync -> auto layout -> auto outline -> route -> DRC -> Gerber")
    sp.add_argument("project", help=".eprj3 path, project dir, or project name in LCEDA projects dir")
    sp.add_argument("--out", default=None, help="output dir (default runs/pcb/<name>_<ts>)")
    sp.add_argument("--width-mm", type=float, default=None, help="force board width (default: from layout bbox)")
    sp.add_argument("--height-mm", type=float, default=None, help="force board height (default: from layout bbox)")
    sp.add_argument("--margin-mm", type=float, default=1.5, help="outline margin around components (default 1.5 mm)")
    sp.add_argument("--no-layout", action="store_true", help="skip auto layout (keep existing component positions)")
    sp.add_argument("--spread", type=float, default=1.35, help="spread factor around centroid after auto layout (default 1.35)")
    sp.add_argument("--step", action="store_true", help="also export 3D STEP")
    sp.add_argument("--no-auto-footprint", action="store_true", help="do not auto-assign footprints to parts that have none")
    sp.add_argument("--default-package", default="0603", help="default SMD package for R/C/L/LED without package hint (default 0603)")
    sp.add_argument("--footprint-map", default=None, help="manual mapping for parts auto-assign cannot resolve, e.g. R7=C25804,U9=C7426")
    sp.add_argument("--no-layout-rules", action="store_true", help="disable rule-based placement (decoupling caps near IC, connectors at board edge)")
    sp.add_argument("--no-mounting-holes", action="store_true", help="do not add NPTH mounting holes at free board corners")
    sp.add_argument("--mounting-hole-mm", type=float, default=3.0, help="mounting hole diameter in mm (default 3.0)")
    sp.add_argument("--mounting-inset-mm", type=float, default=2.5, help="mounting hole center inset from board edge in mm (default 2.5)")
    sp.add_argument("--no-pour", action="store_true", help="do not add the GND copper pour (solid copper Fill + stitching via) after routing")
    sp.add_argument("--power-currents", default=None,
                    help="estimated rail currents for IPC-2221 power-net width, e.g. VCC=0.05,VEE=0.05 (amps); "
                         "nets not listed use --power-width-mil default")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_pcb_project)

    sp = sub.add_parser("pcb", help="schematic -> PCB: outline, place, autoroute, DRC, Gerber/BOM/PnP export")
    sp.add_argument("case")
    sp.add_argument("--stages", default=None, help="comma list: prep,place,route,export (default all)")
    sp.add_argument("--out", default=None, help="fab output dir (default cases/<id>/fab)")
    sp.add_argument("--timeout", type=float, default=180, help="autoroute timeout seconds")
    sp.add_argument("--step", action="store_true", help="also export 3D STEP")
    sp.add_argument("--force", action="store_true", help="re-create outline and re-import schematic changes")
    sp.add_argument("--no-mirror", action="store_true", help="do not mirror LCEDA project into cases/<id>/project")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_pcb)

    sp = sub.add_parser("flow", help="YAML flows: list / run / status / resume (flows/*.yaml)")
    sp.add_argument("action", choices=["list", "run", "status", "resume"])
    sp.add_argument("name", nargs="?", help="flow name (run) or run_id (status/resume)")
    sp.add_argument("--auto-approve", action="store_true")
    sp.add_argument("--dry-run", action="store_true")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_flow)

    args = p.parse_args(argv)
    try:
        return args.fn(args) or 0
    except LcedaError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
