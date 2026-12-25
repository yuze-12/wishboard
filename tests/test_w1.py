# -*- coding: utf-8 -*-
"""W1 smoke test for lceda-sim-agent.

Offline checks validate the three case artifacts (netlist, BOM, build record,
mirrored .eprj3 project). The live check only probes the lceda-pro CLI version
and is skipped when the CLI is not installed.

Run:  PYTHONPATH=src python tests/test_w1.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

CASES = ["c1_ne5532_amp", "c2_bpf_20k", "c3_sk_lpf_1k"]


def parse_netlist(text: str):
    """Return {net_name: set('REF-PIN')} from a Protel 2.0 netlist."""
    idx = text.rfind("]")
    if idx < 0:
        raise ValueError("netlist has no net section")
    body = text[idx + 1:].strip()
    nets = {}
    for m in re.finditer(r"\(\s*\r?\n([^\r\n]+)\r?\n([\s\S]*?)\r?\n\)", body):
        name = m.group(1).strip()
        pins = set()
        for line in m.group(2).splitlines():
            tok = line.strip().split()
            if not tok:
                continue
            mm = re.match(r"^([A-Za-z]+\d+)-(\S+)$", tok[0])
            if mm:
                pins.add(mm.group(1) + "-" + mm.group(2))
        nets[name] = pins
    return nets


def load_case(cid):
    d = os.path.join(ROOT, "cases", cid)
    with open(os.path.join(d, "case.json"), encoding="utf-8") as f:
        case = json.load(f)
    with open(os.path.join(d, "netlist.net"), encoding="utf-8") as f:
        netlist = f.read()
    with open(os.path.join(d, "bom.csv"), encoding="utf-8") as f:
        bom = f.read()
    with open(os.path.join(d, "build.json"), encoding="utf-8") as f:
        build = json.load(f)
    return d, case, parse_netlist(netlist), bom, build


class TestCaseArtifacts(unittest.TestCase):
    def test_files_exist(self):
        for cid in CASES:
            d = os.path.join(ROOT, "cases", cid)
            for f in ["case.json", "netlist.net", "bom.csv", "build.json"]:
                self.assertTrue(os.path.exists(os.path.join(d, f)), f"{cid}/{f} missing")
            proj = os.path.join(d, "project")
            self.assertTrue(os.path.isdir(proj), f"{cid}/project missing")
            eprj = [x for x in os.listdir(proj) if x.endswith(".eprj3")]
            self.assertTrue(eprj, f"{cid}: no .eprj3 in project mirror")

    def test_c1_nets(self):
        _, _, nets, bom, build = load_case("c1_ne5532_amp")
        self.assertEqual(set(nets), {"IN", "A1", "O1", "A2", "O2", "OUT", "VCC", "VEE", "GND"})
        self.assertEqual(nets["O1"], {"U1-1", "U1-5", "R1-2"})
        self.assertEqual(nets["A1"], {"U1-2", "R1-1", "R2-2"})
        self.assertEqual(nets["IN"], {"U1-3"})
        self.assertEqual(nets["A2"], {"U1-6", "R3-1", "R4-2"})
        self.assertEqual(nets["O2"], {"U1-7", "R3-2", "R5-1"})
        self.assertEqual(nets["OUT"], {"R5-2", "R6-1"})
        self.assertEqual(nets["VCC"], {"U1-8", "C1-1"})
        self.assertEqual(nets["VEE"], {"U1-4", "C2-1"})
        self.assertEqual(nets["GND"], {"R2-1", "R4-1", "R6-2", "C1-2", "C2-2"})
        self.assertIn("C7426", bom)
        self.assertIn("NE5532DR", bom)
        self.assertEqual(build["steps"]["place"]["count"], 10)
        self.assertEqual(build["steps"]["wire"]["stubs"], 24)
        self.assertEqual(build["steps"]["nc"]["marked"], 0)

    def test_c2_nets(self):
        _, _, nets, bom, build = load_case("c2_bpf_20k")
        self.assertEqual(set(nets), {"IN", "A", "INV", "OUT", "VCC", "VEE", "GND"})
        self.assertEqual(nets["IN"], {"R5-1"})
        self.assertEqual(nets["A"], {"R5-2", "R7-1", "C1-1", "C2-1"})
        self.assertEqual(nets["INV"], {"U1-2", "R6-1", "C1-2"})
        self.assertEqual(nets["OUT"], {"U1-1", "R6-2", "C2-2"})
        self.assertEqual(nets["GND"], {"U1-3", "R7-2", "C3-2", "C4-2"})
        self.assertEqual(nets["VCC"], {"U1-8", "C3-1"})
        self.assertEqual(nets["VEE"], {"U1-4", "C4-1"})
        self.assertIn("C7426", bom)
        self.assertEqual(build["steps"]["place"]["count"], 9)
        self.assertEqual(build["steps"]["wire"]["stubs"], 19)
        self.assertEqual(build["steps"]["nc"]["marked"], 3)

    def test_c3_nets(self):
        _, _, nets, bom, build = load_case("c3_sk_lpf_1k")
        self.assertEqual(set(nets), {"IN", "N1", "N2", "OUT", "VCC", "VEE", "GND"})
        self.assertEqual(nets["IN"], {"R1-1"})
        self.assertEqual(nets["N1"], {"R1-2", "R2-1", "C1-1"})
        self.assertEqual(nets["N2"], {"U1-3", "R2-2", "C2-1"})
        self.assertEqual(nets["OUT"], {"U1-1", "U1-2", "C1-2"})
        self.assertEqual(nets["GND"], {"C2-2", "C3-2", "C4-2"})
        self.assertEqual(nets["VCC"], {"U1-8", "C3-1"})
        self.assertEqual(nets["VEE"], {"U1-4", "C4-1"})
        self.assertEqual(build["steps"]["place"]["count"], 8)
        self.assertEqual(build["steps"]["wire"]["stubs"], 17)
        self.assertEqual(build["steps"]["nc"]["marked"], 3)

    def test_erc_expected_single_pin_warning(self):
        for cid in CASES:
            _, _, _, _, build = load_case(cid)
            erc = build["steps"]["erc"]
            self.assertEqual(erc["violations"], 1, cid)
            self.assertEqual(erc["detail"][0]["rule"], "SHOWDANDLING", cid)

    def test_unit_mapping(self):
        """NE5532 unit 2 must use pins 5/6/7 (wired in C1, NC in C2/C3)."""
        for cid in CASES:
            _, _, nets, _, build = load_case(cid)
            units = [p.get("sub") for p in build["steps"]["place"]["parts"] if p["ref"] == "U1"]
            self.assertEqual(len(units), 2, cid)
            self.assertNotEqual(units[0], units[1], cid)
            if cid == "c1_ne5532_amp":
                u1_pins = set()
                for pins in nets.values():
                    for p in pins:
                        if p.startswith("U1-"):
                            u1_pins.add(p.split("-")[1])
                for pin in ("5", "6", "7"):
                    self.assertIn(pin, u1_pins, cid)
            else:
                # unused unit 2 -> its 3 pins must be marked NC and absent from the netlist
                self.assertEqual(build["steps"]["nc"]["marked"], 3, cid)
                for pins in nets.values():
                    self.assertFalse(any(p in ("U1-5", "U1-6", "U1-7") for p in pins), cid)


class TestLiveCli(unittest.TestCase):
    def test_lceda_pro_version(self):
        try:
            from lceda_sim_agent.lceda import Lceda, LcedaError
            lc = Lceda()
        except Exception as e:  # CLI not installed -> skip
            self.skipTest(f"lceda-pro not available: {e}")
        ver = lc.version()
        self.assertIn("JLCEDA Pro", ver)


if __name__ == "__main__":
    unittest.main(verbosity=2)
