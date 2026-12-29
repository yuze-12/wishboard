# -*- coding: utf-8 -*-
"""Offline unit tests for M4-M7 (GND pour planner, silkscreen check, derating/cost estimate, template layout)."""
import os
import tempfile
import unittest

from lceda_sim_agent import designflow, silkcheck, template_cache
from lceda_sim_agent.pour import plan_pour


def _board(x0=0, y0=0, x1=1000, y1=1000):
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "width_mil": x1 - x0, "height_mil": y1 - y0,
            "width_mm": (x1 - x0) * 0.0254, "height_mm": (y1 - y0) * 0.0254}


class TestPourPlan(unittest.TestCase):
    def test_pour_touching_existing_gnd_pad(self):
        insp = {"board": _board(),
                "pads": [{"net": "GND", "layer": 12, "x": 500, "y": 500, "w": 60, "h": 60, "rotation": 0}],
                "vias": [{"net": "VCC", "x": 300, "y": 300, "diameter": 24, "hole": 12}],
                "lines": []}
        plan = plan_pour(insp)
        self.assertTrue(plan["ok"], plan)
        self.assertEqual(len(plan["fills"]), 1)
        f = plan["fills"][0]
        self.assertEqual(f["outer"][0:2], f["outer"][-2:], "outer ring must be a closed path")
        self.assertGreaterEqual(len(f["holes"]), 1, "other-net via should be punched out of the pour")
        self.assertEqual(plan["vias"], [], "no stitching via needed when GND copper already exists on the layer")
        self.assertGreater(plan["stats"]["coverage"], 0.7)

    def test_pour_stitches_to_top_gnd_track(self):
        insp = {"board": _board(), "pads": [],
                "vias": [{"net": "VCC", "x": 500, "y": 600, "diameter": 24, "hole": 12}],
                "lines": [{"net": "GND", "layer": 1, "width": 10, "x1": 200, "y1": 200, "x2": 800, "y2": 200}]}
        plan = plan_pour(insp)
        self.assertTrue(plan["ok"], plan)
        self.assertGreaterEqual(len(plan["vias"]), 1)
        for v in plan["vias"]:
            self.assertEqual(v["diameter"], 24.0)
            self.assertEqual(v["hole"], 12.0)

    def test_pour_unconnected_is_refused(self):
        insp = {"board": _board(), "pads": [], "vias": [], "lines": []}
        plan = plan_pour(insp)
        self.assertFalse(plan["ok"])
        self.assertIn("unconnected", plan["reason"])


GTO = "%FSLAX44Y44*%\n%MOMM*%\n%ADD10C,0.15*%\nD10*\nX100000Y100000D02*\nX200000Y100000D01*\nM02*"
GTS = "%FSLAX44Y44*%\n%MOMM*%\n%ADD11R,1.5000X1.5000*%\nD11*\nX150000Y100000D03*\nM02*"
GTS_CLEAN = "%FSLAX44Y44*%\n%MOMM*%\n%ADD11R,1.5000X1.5000*%\nD11*\nX500000Y500000D03*\nM02*"


class TestSilkCheck(unittest.TestCase):
    def test_silk_over_pad_detected(self):
        silk, mask = silkcheck.parse_gerber(GTO), silkcheck.parse_gerber(GTS)
        self.assertIsNotNone(silk)
        self.assertIsNotNone(mask)
        self.assertEqual(len(silk["segments"]), 1)
        res = silkcheck._overlaps(silk, mask, tol_mm=0.02)
        self.assertEqual(res["overlaps"], 1)

    def test_clean_board_has_no_overlap(self):
        silk, mask = silkcheck.parse_gerber(GTO), silkcheck.parse_gerber(GTS_CLEAN)
        self.assertEqual(silkcheck._overlaps(silk, mask, tol_mm=0.02)["overlaps"], 0)

    def test_analyze_missing_dir(self):
        self.assertIsNone(silkcheck.analyze_fab_dir(os.path.join(tempfile.gettempdir(), "no_such_fab_dir_xyz")))


def _design():
    return {
        "name": "t", "title": "t", "description": "",
        "parts": [
            {"ref": "U1", "kind": "opamp_dual", "value": "NE5532"},
            {"ref": "R1", "kind": "R", "value": "10k", "package": "0603"},
            {"ref": "R2", "kind": "R", "value": "100", "package": "0603"},
            {"ref": "C1", "kind": "C", "value": "100nF", "package": "0603", "rating": "25V"},
        ],
        "nets": {"U1": {"1": "OUT"}, "R1": {"1": "VCC", "2": "N1"},
                 "R2": {"1": "VCC", "2": "GND"}, "C1": {"1": "VCC", "2": "GND"}},
        "sources": [{"ref": "VCC", "pos": "VCC", "neg": "0", "spec": "DC 12"}],
        "analyses": ["ac"],
        "measures": {"g": {"analysis": "ac", "fn": "gain_at", "freq": 100, "vector": "OUT"}},
        "constraints": ["g >= 1"],
    }


class TestM7DeratingCost(unittest.TestCase):
    def test_resistor_power_derating_warn(self):
        obj = designflow._sanitize(_design(), "做一个放大器")
        warns = " | ".join(obj["design_warnings"])
        self.assertIn("R2", warns)
        self.assertIn("降额", warns)
        self.assertNotIn("R1（", warns, "10k on 12V is only ~14 mW, no warning expected")
        est = obj["estimate"]
        self.assertAlmostEqual(est["max_resistor_power_w"], 1.44, places=3)
        self.assertEqual(est["max_resistor_power_ref"], "R2")

    def test_bom_cost_and_budget_warn(self):
        obj = designflow._sanitize(_design(), "做一个放大器，成本不超过 0.5 元")
        est = obj["estimate"]
        self.assertGreater(est["bom_cost_rmb"], 0.5)
        self.assertIn("预算", " | ".join(obj["design_warnings"]))
        obj2 = designflow._sanitize(_design(), "做一个放大器，成本不超过 50 元")
        self.assertNotIn("预算", " | ".join(obj2["design_warnings"]))


class TestTemplateLayout(unittest.TestCase):
    def test_update_layout_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            old = template_cache.CACHE_DIR
            template_cache.CACHE_DIR = td
            try:
                t = {"id": "tpl_x", "title": "x", "requirement": "r", "case": "auto_x", "design": {}}
                template_cache._write(t)
                self.assertIsNotNone(template_cache.get_by_id("tpl_x"))
                self.assertFalse(template_cache.update_layout("auto_missing", {"R1": {"x": 1}}))
                pos = {"R1": {"x": 1.0, "y": 2.0, "rotation": 90, "layer": 1}}
                self.assertTrue(template_cache.update_layout("auto_x", pos, {"width_mm": 20.0}))
                got = template_cache.get_by_id("tpl_x")
                self.assertEqual(got["layout"]["positions"], pos)
                self.assertEqual(got["layout"]["board"], {"width_mm": 20.0})
            finally:
                template_cache.CACHE_DIR = old


if __name__ == "__main__":
    unittest.main()