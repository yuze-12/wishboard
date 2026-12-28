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


if __name__ == "__main__":
    unittest.main(verbosity=2)
