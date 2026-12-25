# -*- coding: utf-8 -*-
"""W5 tests: write-back + verify (A6), gate + rollback (A7), flow engine.

Live test needs lceda-pro (runs c2_verify_only, ~10 s); skipped otherwise.
Run:  PYTHONPATH=src python tests/test_w5.py
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import apply as ap  # noqa: E402
from lceda_sim_agent import flow as fl  # noqa: E402


def have_lceda():
    try:
        from lceda_sim_agent.lceda import find_cli
        find_cli()
        return True
    except Exception:
        return False


def load_case(cid):
    with open(os.path.join(ROOT, "cases", cid, "case.json"), encoding="utf-8") as f:
        return json.load(f)


class TestWriteBackArtifacts(unittest.TestCase):
    def test_verify_json(self):
        p = os.path.join(ROOT, "cases", "c2_bpf_20k", "verify.json")
        self.assertTrue(os.path.exists(p), p)
        with open(p, encoding="utf-8") as f:
            v = json.load(f)
        self.assertTrue(v["passed"])
        self.assertLessEqual(v["max_deviation"], 0.01)
        self.assertEqual(len(v["constraints"]), 3)
        self.assertTrue(all(c["passed"] for c in v["constraints"]))
        # metrics match the optimizer prediction within 1%
        with open(os.path.join(ROOT, "cases", "c2_bpf_20k", "opt.json"), encoding="utf-8") as f:
            opt = json.load(f)
        for k, exp in v["expect"].items():
            if isinstance(exp, (int, float)) and k in v["metrics"]:
                self.assertLessEqual(abs(v["metrics"][k] - exp) / abs(exp), 0.01, k)

    def test_verified_netlist_has_e96_values(self):
        from lceda_sim_agent.netlist import build_ir

        p = os.path.join(ROOT, "cases", "c2_bpf_20k", "netlist_verified.net")
        self.assertTrue(os.path.exists(p), p)
        with open(p, encoding="utf-8") as f:
            ir = build_ir("c2_bpf_20k", f.read())
        vals = {c["ref"]: c["value"] for c in ir["components"]}
        self.assertEqual(vals["R5"], "75k\u03a9")
        self.assertEqual(vals["R7"], "357\u03a9")
        self.assertEqual(vals["R6"], "169k\u03a9")

    def test_report_exists(self):
        d = os.path.join(ROOT, "cases", "c2_bpf_20k", "reports")
        self.assertTrue(os.path.isdir(d))
        files = [x for x in os.listdir(d) if x.startswith("c2_optimize_apply_")]
        self.assertTrue(files, "no flow report found")
        with open(os.path.join(d, sorted(files)[-1]), encoding="utf-8") as f:
            text = f.read()
        for needle in ("优化结果", "75000", "357", "169000", "复验结论", "全部通过"):
            self.assertIn(needle, text)

    def test_flow_states(self):
        fdir = os.path.join(ROOT, "runs", "flows")
        runs = {}
        for name in os.listdir(fdir):
            sp = os.path.join(fdir, name, "state.json")
            if os.path.exists(sp):
                with open(sp, encoding="utf-8") as f:
                    runs[name] = json.load(f)
        ok_runs = [s for s in runs.values() if s.get("flow") == "c2_optimize_apply" and s.get("status") == "ok"]
        self.assertTrue(ok_runs, "no completed c2_optimize_apply run")
        bad_runs = [s for s in runs.values() if s.get("flow") == "c2_corrupt_rollback" and s.get("status") == "blocked"]
        self.assertTrue(bad_runs, "no blocked c2_corrupt_rollback run")
        s = bad_runs[0]
        self.assertTrue(s.get("gate_failures"))
        self.assertEqual(s["gate_failures"][0]["id"], "verify")
        rb = s.get("rollback") or {}
        self.assertTrue(rb.get("checksum_match"), "rollback checksum mismatch")
        self.assertTrue(os.path.isdir(s.get("rolled_back_to", "")))
        # the bad value must not be present in the restored project
        case = load_case("c2_bpf_20k")
        sch = os.path.join(ap.project_dir(case), "sch", "Schematic1", "P1.esch2")
        if os.path.exists(sch):
            with open(sch, encoding="utf-8", errors="replace") as f:
                txt = f.read()
            self.assertNotIn("750k\u03a9", txt)
            self.assertIn("75k\u03a9", txt)


class TestFlowHelpers(unittest.TestCase):
    def test_render(self):
        ctx = {"steps": {"opt": {"best_params": {"R5": 75000}}}}
        self.assertEqual(fl.render("{{steps.opt.best_params}}", ctx), {"R5": 75000})
        self.assertEqual(fl.render({"values": "{{steps.opt.best_params}}"}, ctx), {"values": {"R5": 75000}})

    def test_gate(self):
        self.assertTrue(fl._eval_gate("max_deviation <= tolerance and passed",
                                      {"max_deviation": 0.001, "tolerance": 0.01, "passed": True}))
        self.assertFalse(fl._eval_gate("passed", {"passed": False}))

    def test_flow_list(self):
        names = [f["name"] for f in fl.list_flows()]
        for n in ("c2_optimize_apply", "c2_corrupt_rollback", "c2_verify_only"):
            self.assertIn(n, names)

    def test_value_formats(self):
        self.assertEqual(ap.value_text("R", 75000), "75k\u03a9")
        self.assertEqual(ap.value_text("R", 357), "357\u03a9")
        self.assertEqual(ap.value_text("R", 15800), "15.8k\u03a9")
        self.assertEqual(ap.value_text("C", 1e-8), "10nF")
        self.assertEqual(ap.value_text("C", 1e-9), "1nF")


@unittest.skipUnless(have_lceda(), "lceda-pro not available")
class TestLiveFlow(unittest.TestCase):
    def test_verify_only_flow_with_approval(self):
        res = fl.run_flow("c2_verify_only", auto_approve=False, log=lambda *a, **k: None)
        self.assertEqual(res["status"], "waiting_approval")
        self.assertEqual(res["pending"], "verify")
        res2 = fl.resume_flow(res["run_id"], log=lambda *a, **k: None)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(res2["steps"]["verify"]["status"], "ok")
        self.assertEqual(res2["steps"]["report"]["status"], "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
