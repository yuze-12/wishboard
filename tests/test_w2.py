# -*- coding: utf-8 -*-
"""W2 tests: Protel netlist -> circuit IR -> model mapping -> ngspice netlist.

Run:  PYTHONPATH=src python tests/test_w2.py
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent.models import map_ir  # noqa: E402
from lceda_sim_agent.netlist import load_ir, parse_value  # noqa: E402
from lceda_sim_agent.spice import SpiceError, eng, generate  # noqa: E402

MODELS = [os.path.join(ROOT, "models", "opamp.lib"), os.path.join(ROOT, "models", "discrete.lib")]


def case_ir(cid):
    return load_ir(os.path.join(ROOT, "cases", cid), cid)


class TestParse(unittest.TestCase):
    def test_values(self):
        self.assertAlmostEqual(parse_value("10kΩ"), 10000)
        self.assertAlmostEqual(parse_value("47Ω"), 47)
        self.assertAlmostEqual(parse_value("15.8kΩ"), 15800)
        self.assertAlmostEqual(parse_value("100nF"), 1e-7)
        self.assertAlmostEqual(parse_value("1nF"), 1e-9)
        self.assertAlmostEqual(parse_value("10nF"), 1e-8)
        self.assertAlmostEqual(parse_value("4.7uH"), 4.7e-6)
        self.assertIsNone(parse_value(""))

    def test_eng(self):
        self.assertEqual(eng(10000), "10k")
        self.assertEqual(eng(1e-7), "100n")
        self.assertEqual(eng(47), "47")
        self.assertEqual(eng(15800), "15.8k")
        self.assertEqual(eng(1e6), "1Meg")

    def test_c1_ir(self):
        ir = case_ir("c1_ne5532_amp")
        self.assertEqual(len(ir["components"]), 9)
        self.assertEqual(len(ir["nets"]), 9)
        by = {c["ref"]: c for c in ir["components"]}
        self.assertEqual(by["U1"]["lcsc"], "C7426")
        self.assertEqual(by["U1"]["mpn"], "NE5532DR")
        self.assertEqual(by["R1"]["pins"], {"1": "A1", "2": "O1"})
        self.assertEqual(by["U1"]["pins"]["8"], "VCC")
        self.assertEqual(by["U1"]["pins"]["5"], "O1")

    def test_c2_c3_ir(self):
        c2 = case_ir("c2_bpf_20k")
        self.assertEqual(len(c2["components"]), 8)
        self.assertEqual(len(c2["nets"]), 7)
        c3 = case_ir("c3_sk_lpf_1k")
        self.assertEqual(len(c3["components"]), 7)
        self.assertEqual(len(c3["nets"]), 7)


class TestMapping(unittest.TestCase):
    def test_c1_mapping(self):
        m = map_ir(case_ir("c1_ne5532_amp"))
        self.assertEqual(m["mapped"], 9)
        self.assertEqual(m["unmapped"], [])
        self.assertEqual(m["notes"], [])
        kinds = {}
        for it in m["items"]:
            kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
        self.assertEqual(kinds, {"opamp_dual": 1, "R": 6, "C": 2})
        items = {it["ref"]: it for it in m["items"]}
        self.assertEqual(items["U1"]["model"], "NE5532")
        self.assertAlmostEqual(items["R1"]["value"], 10000)
        self.assertAlmostEqual(items["R5"]["value"], 47)
        self.assertAlmostEqual(items["C1"]["value"], 1e-7)

    def test_unused_unit_note(self):
        for cid in ("c2_bpf_20k", "c3_sk_lpf_1k"):
            m = map_ir(case_ir(cid))
            self.assertEqual(m["unmapped"], [], cid)
            self.assertEqual(len(m["notes"]), 1, cid)
            self.assertIn("unit B", m["notes"][0], cid)

    def test_unmapped_not_silent(self):
        ir = {"case": "fake", "components": [{
            "ref": "Z1", "lcsc": "C000000", "mpn": "UNKNOWN-PART", "footprint": "XYZ",
            "value": "?", "description": "mystery", "pins": {"1": "IN", "2": "OUT"}}], "nets": {}}
        m = map_ir(ir)
        self.assertEqual(m["mapped"], 0)
        self.assertEqual([u["ref"] for u in m["unmapped"]], ["Z1"])
        with self.assertRaises(SpiceError):
            generate(ir, m, analysis="ac", lib_paths=MODELS)


class TestSpice(unittest.TestCase):
    def test_c1_ac(self):
        ir = case_ir("c1_ne5532_amp")
        txt = generate(ir, map_ir(ir), analysis="ac", lib_paths=MODELS, title="c1_ne5532_amp")
        for needle in [
            "XU1A IN A1 VCC VEE O1 NE5532",
            "XU1B O1 A2 VCC VEE O2 NE5532",
            "R1 A1 O1 10k",
            "R2 0 A1 10k",
            "R5 O2 OUT 47",
            "R6 OUT 0 10k",
            "C1 VCC 0 100n",
            ".ac dec 100 10 10Meg",
            ".end",
        ]:
            self.assertIn(needle, txt)

    def test_c1_tran(self):
        ir = case_ir("c1_ne5532_amp")
        txt = generate(ir, map_ir(ir), analysis="tran", lib_paths=MODELS)
        self.assertIn(".tran 1u 3m", txt)
        self.assertIn("SIN(0 1 1k)", txt)

    def test_c2_ac(self):
        ir = case_ir("c2_bpf_20k")
        txt = generate(ir, map_ir(ir), analysis="ac", lib_paths=MODELS)
        for needle in [
            "XU1A 0 INV VCC VEE OUT NE5532",
            "R5 IN A 80k",
            "R7 A 0 390",
            "R6 INV OUT 160k",
            "C1 A INV 1n",
            "C2 A OUT 1n",
            "skipped unconnected units: U1B",
        ]:
            self.assertIn(needle, txt)
        self.assertNotIn("XU1B", txt)

    def test_c3_ac(self):
        ir = case_ir("c3_sk_lpf_1k")
        txt = generate(ir, map_ir(ir), analysis="ac", lib_paths=MODELS)
        for needle in [
            "XU1A N2 OUT VCC VEE OUT NE5532",
            "R1 IN N1 15.8k",
            "R2 N1 N2 15.8k",
            "C1 N1 OUT 10n",
            "C2 N2 0 10n",
        ]:
            self.assertIn(needle, txt)

    def test_generated_files_exist(self):
        for cid in ("c1_ne5532_amp", "c2_bpf_20k", "c3_sk_lpf_1k"):
            d = os.path.join(ROOT, "cases", cid)
            for f in ("circuit_ir.json", "mapping.json", "sim_ac.cir", "sim_tran.cir"):
                self.assertTrue(os.path.exists(os.path.join(d, f)), f"{cid}/{f} missing")
            with open(os.path.join(d, "mapping.json"), encoding="utf-8") as fh:
                m = json.load(fh)
            self.assertEqual(m["unmapped"], [], cid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
