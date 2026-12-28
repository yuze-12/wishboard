# -*- coding: utf-8 -*-
"""PCB pipeline tests: artifacts of c1_pcb_fab + live pcb_build run.

Run:  PYTHONPATH=src python tests/test_pcb.py
"""
import json
import os
import sys
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent.pcb import pcb_build  # noqa: E402


class TestPcbArtifacts(unittest.TestCase):
    def test_case_has_board_layout(self):
        case = json.load(open(os.path.join(ROOT, "cases", "c1_ne5532_amp", "case.json"), encoding="utf-8"))
        b = case.get("board") or {}
        self.assertGreater(b.get("width_mm", 0), 0)
        self.assertGreater(b.get("height_mm", 0), 0)
        pos = b.get("positions_mil") or {}
        refs = {p["ref"] for p in case["parts"]}
        self.assertTrue(refs.issubset(set(pos)), f"missing positions: {refs - set(pos)}")

    def test_pcb_json(self):
        p = os.path.join(ROOT, "cases", "c1_ne5532_amp", "pcb.json")
        self.assertTrue(os.path.exists(p))
        d = json.load(open(p, encoding="utf-8"))
        self.assertTrue(d["passed"])
        self.assertTrue(d["drc_passed"])
        self.assertEqual(d["board"]["width_mil"], 1181)
        self.assertEqual(d["steps"]["prep"]["count"], 9)
        self.assertEqual(len(d["steps"]["place"]["placed"]), 9)
        self.assertEqual(d["steps"]["route"]["autoroute"], "completed")
        self.assertEqual(d["steps"]["route"]["drc_total"], 0)
        self.assertTrue(d.get("fab_zip") and os.path.exists(d["fab_zip"]))

    def test_fab_files_and_zip(self):
        fab = os.path.join(ROOT, "cases", "c1_ne5532_amp", "fab")
        for rel in ("gerber/c1_ne5532_amp-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png", "pcb.json"):
            self.assertTrue(os.path.isfile(os.path.join(fab, rel)), rel)
        z = zipfile.ZipFile(os.path.join(fab, "gerber", "c1_ne5532_amp-Gerber.zip"))
        names = z.namelist()
        for must in ("Gerber_TopLayer.GTL", "Gerber_BottomLayer.GBL", "Gerber_BoardOutlineLayer.GKO",
                     "Drill_PTH_Through.DRL"):
            self.assertIn(must, names)
        z2 = zipfile.ZipFile(json.load(open(os.path.join(ROOT, "cases", "c1_ne5532_amp", "pcb.json"),
                                            encoding="utf-8"))["fab_zip"])
        n2 = z2.namelist()
        self.assertIn("BOM.xlsx", n2)
        self.assertIn("positions.csv", n2)
        self.assertIn("pcb.png", n2)
        self.assertIn("gerber/c1_ne5532_amp-Gerber.zip", n2)

    def test_project_mirror_has_pcb(self):
        pcb_file = os.path.join(ROOT, "cases", "c1_ne5532_amp", "project", "pcb", "PCB1.epcb2")
        self.assertTrue(os.path.exists(pcb_file))
        txt = open(pcb_file, encoding="utf-8", errors="replace").read()
        # a built board is much larger than the empty template (~337 bytes) and contains primitives
        self.assertGreater(os.path.getsize(pcb_file), 3000)
        self.assertIn("COMPONENT", txt.upper())

    def test_flow_c1_pcb_fab_defined(self):
        p = os.path.join(ROOT, "flows", "c1_pcb_fab.yaml")
        self.assertTrue(os.path.exists(p))
        txt = open(p, encoding="utf-8").read()
        for needle in ("use: pcb", "gate: \"passed\"", "on_fail: rollback"):
            self.assertIn(needle, txt)


class TestPcbLive(unittest.TestCase):
    def test_live_build(self):
        res = pcb_build("c1_ne5532_amp", os.path.join(ROOT, "cases"), os.path.join(ROOT, "runs"),
                        log=lambda *a, **k: None)
        self.assertIsNone(res.get("error"))
        self.assertTrue(res["passed"])
        self.assertTrue(res["drc_passed"])
        self.assertEqual(res["steps"]["prep"]["count"], 9)
        self.assertGreater(res["steps"]["route"]["route_ms"], 0)
        self.assertTrue(os.path.exists(res["fab_zip"]))


class TestPcbGeneric(unittest.TestCase):
    def test_resolve_project(self):
        from lceda_sim_agent.pcb import resolve_project
        p = resolve_project(os.path.join(ROOT, "cases", "c1_ne5532_amp", "project"))
        self.assertTrue(p.lower().endswith(".eprj3"))
        self.assertTrue(os.path.isfile(p))

    def test_pcb_auto_js(self):
        p = os.path.join(ROOT, "src", "lceda_sim_agent", "js", "pcb_auto.js")
        txt = open(p, encoding="utf-8").read()
        for needle in ("startAutoLayout", "getPrimitivesBBox", "createPolygon", "spread"):
            self.assertIn(needle, txt)

    def test_cli_registered(self):
        from lceda_sim_agent import cli
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                cli.main(["--help"])
            except SystemExit:
                pass
        self.assertIn("pcb-project", buf.getvalue())
        self.assertIn("agent", buf.getvalue())

    def test_live_generic_project(self):
        """Generic pipeline on a fresh copy of a real project (auto layout + auto board + route + DRC + export)."""
        from lceda_sim_agent.pcb import pcb_from_project
        src = os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects", "C2 二阶带通 20k")
        if not os.path.isdir(src):
            self.skipTest("C2 LCEDA project not present on this machine")
        import shutil
        import time as _t
        ts = _t.strftime("%Y%m%d_%H%M%S")
        probe = os.path.join(ROOT, "runs", "pcb", f"_test_src_{ts}")
        out = os.path.join(ROOT, "runs", "pcb", f"_test_out_{ts}")
        shutil.copytree(src, probe)
        res = pcb_from_project(probe, out_dir=out, log=lambda *a, **k: None)
        self.assertIsNone(res.get("error"))
        self.assertTrue(res["passed"], res.get("error"))
        self.assertTrue(res["drc_passed"])
        self.assertGreaterEqual(res["board"]["width_mm"], 19.9)
        self.assertGreaterEqual(res["board"]["height_mm"], 14.9)
        self.assertEqual(res["stages"]["auto"]["count"], 8)
        self.assertEqual(res["stages"]["auto"]["layout"], "completed")
        self.assertTrue(res.get("fab_zip") and os.path.exists(res["fab_zip"]))


class TestPcbAutoFootprint(unittest.TestCase):
    def test_js_and_cli(self):
        p = os.path.join(ROOT, "src", "lceda_sim_agent", "js", "sch_footprint.js")
        txt = open(p, encoding="utf-8").read()
        for needle in ("applyDevices", "lib_Device.search", "getGeometry", "keepDesignator", "parseNets"):
            self.assertIn(needle, txt)
        from lceda_sim_agent import cli
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                cli.main(["pcb-project", "--help"])
            except SystemExit:
                pass
        self.assertIn("--no-auto-footprint", buf.getvalue())
        self.assertIn("--footprint-map", buf.getvalue())

    def test_live_auto_footprint(self):
        """Symbol-only resistor (no footprint) -> auto-assigned library device -> on PCB."""
        from lceda_sim_agent.lceda import Lceda
        from lceda_sim_agent.pcb import pcb_from_project, resolve_project
        src = os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects", "C2 二阶带通 20k")
        if not os.path.isdir(src):
            self.skipTest("C2 LCEDA project not present on this machine")
        import shutil
        import time as _t
        ts = _t.strftime("%Y%m%d_%H%M%S")
        probe = os.path.join(ROOT, "runs", "pcb", f"_test_fp_src_{ts}")
        out = os.path.join(ROOT, "runs", "pcb", f"_test_fp_out_{ts}")
        shutil.copytree(src, probe)
        lc = Lceda()
        sid = lc.open(resolve_project(probe), headless=True)
        try:
            inj = lc.invoke_file(sid, os.path.join(ROOT, "tests", "fixtures", "inject_no_fp.js"),
                                 {"ref": "R99", "value": "10k"}, timeout_ms=240000)
            self.assertEqual(inj.get("ref"), "R99")
        finally:
            lc.close(sid, destroy=True)
        res = pcb_from_project(probe, out_dir=out, log=lambda *a, **k: None)
        self.assertIsNone(res.get("error"))
        self.assertTrue(res["passed"], res.get("error"))
        fp = res.get("footprint") or {}
        assigned = fp.get("assigned") or []
        self.assertEqual(len(assigned), 1, fp)
        a = assigned[0]
        self.assertEqual(a["ref"], "R99")
        self.assertTrue(a["target"]["fp"].startswith("R0603"), a)
        self.assertTrue(a["target"]["lcsc"].startswith("C"), a)
        self.assertTrue(a["net_ok"])
        self.assertEqual(fp.get("kept"), 8)
        self.assertEqual(res["stages"]["auto"]["count"], 9)
        self.assertTrue(os.path.isdir(res.get("project_backup") or ""))
        refs = [c["ref"] for c in res["stages"]["auto"]["components"]]
        self.assertIn("R99", refs)
        self.assertTrue(res.get("fab_zip") and os.path.exists(res["fab_zip"]))

    def test_live_unresolved_blocks_then_footprint_map(self):
        """A part that cannot be matched blocks the PCB (lists it), then footprint_map resolves it."""
        from lceda_sim_agent.lceda import Lceda
        from lceda_sim_agent.pcb import pcb_from_project, resolve_project
        src = os.path.join(os.path.expanduser("~"), "Documents", "LCEDA-Pro", "projects", "C2 二阶带通 20k")
        if not os.path.isdir(src):
            self.skipTest("C2 LCEDA project not present on this machine")
        import shutil
        import time as _t
        ts = _t.strftime("%Y%m%d_%H%M%S")
        probe = os.path.join(ROOT, "runs", "pcb", f"_test_fp2_src_{ts}")
        out1 = os.path.join(ROOT, "runs", "pcb", f"_test_fp2_out1_{ts}")
        out2 = os.path.join(ROOT, "runs", "pcb", f"_test_fp2_out2_{ts}")
        shutil.copytree(src, probe)
        lc = Lceda()
        sid = lc.open(resolve_project(probe), headless=True)
        try:
            # unknown ref prefix + no value + no package hint -> cannot guess a device
            inj = lc.invoke_file(sid, os.path.join(ROOT, "tests", "fixtures", "inject_no_fp.js"),
                                 {"ref": "Z99", "value": ""}, timeout_ms=240000)
            self.assertEqual(inj.get("ref"), "Z99")
        finally:
            lc.close(sid, destroy=True)

        res = pcb_from_project(probe, out_dir=out1, log=lambda *a, **k: None)
        self.assertFalse(res["passed"])
        self.assertTrue(res.get("footprint_blocked"))
        self.assertIn("Z99", res.get("error") or "")
        self.assertIsNone(res["stages"]["auto"], "PCB must not be touched when a part is unresolved")
        self.assertFalse(res.get("files"))
        fp = res.get("footprint") or {}
        unres = fp.get("unresolved") or []
        self.assertEqual([u["ref"] for u in unres], ["Z99"])
        self.assertTrue(unres[0].get("reason"))
        self.assertTrue(unres[0].get("suggest"))

        res2 = pcb_from_project(probe, out_dir=out2, footprint_map={"Z99": "C25804"}, log=lambda *a, **k: None)
        self.assertIsNone(res2.get("error"))
        self.assertTrue(res2["passed"], res2.get("error"))
        fp2 = res2.get("footprint") or {}
        assigned = fp2.get("assigned") or []
        self.assertEqual([a["ref"] for a in assigned], ["Z99"])
        self.assertEqual(assigned[0]["source"], "explicit")
        self.assertTrue(assigned[0]["target"]["fp"].startswith("R0603"))
        self.assertEqual(assigned[0]["target"]["lcsc"], "C25804")
        self.assertEqual(res2["stages"]["auto"]["count"], 9)
        self.assertTrue(res2.get("fab_zip") and os.path.exists(res2["fab_zip"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
