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

    args = p.parse_args(argv)
    try:
        return args.fn(args) or 0
    except LcedaError as e:
        print("ERROR:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
