# -*- coding: utf-8 -*-
"""W3 tests: ngspice runner, metrics, constraints (spec.json).

Live tests need ngspice (NGSPICE env / config.local.json / PATH); skipped otherwise.
Run:  PYTHONPATH=src python tests/test_w3.py
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent.measure import compute_metrics, eval_metric  # noqa: E402
from lceda_sim_agent.models import map_ir  # noqa: E402
from lceda_sim_agent.netlist import load_ir  # noqa: E402
from lceda_sim_agent.runner import lib_paths, ngspice_path, parse_wrdata, run_deck  # noqa: E402
from lceda_sim_agent.spice import generate_deck  # noqa: E402


def load_spec(cid):
    with open(os.path.join(ROOT, "cases", cid, "spec.json"), encoding="utf-8") as f:
        return json.load(f)


def have_ngspice():
    try:
        ngspice_path()
        return True
    except Exception:
        return False


def run_case(cid):
    spec = load_spec(cid)
    ir = load_ir(os.path.join(ROOT, "cases", cid), cid)
    m = map_ir(ir)
    measures = spec["measures"]
    data = {}
    with tempfile.TemporaryDirectory() as td:
        for a in spec["analyses"]:
            vecs = sorted({f"v({str(v.get('vector') or 'out').lower()})"
                           for v in measures.values() if v.get("analysis") == a})
            deck = generate_deck(ir, m, a, f"{a}.csv", vecs, lib_paths=lib_paths(), title=cid)
            res = run_deck(deck, td, timeout=120)
            if not res.get("ok"):
                raise AssertionError(f"ngspice failed: {res}")
            data[a] = parse_wrdata(os.path.join(td, f"{a}.csv"))
    return compute_metrics(measures, data)


class TestMeasureUnits(unittest.TestCase):
    def test_lowpass_synthetic(self):
        f = np.logspace(1, 6, 600)
        fc = 1000.0
        h = 1.0 / np.sqrt(1 + (f / fc) ** 2) * np.exp(-1j * np.arctan(f / fc))
        vecs = {"v(out)": h}
        self.assertAlmostEqual(eval_metric(f, vecs, {"analysis": "ac", "vector": "out", "fn": "gain_at", "freq": 100}), 0.995, places=2)
        self.assertAlmostEqual(eval_metric(f, vecs, {"analysis": "ac", "vector": "out", "fn": "gain_at", "freq": fc}), 1 / math.sqrt(2), places=3)
        fc_meas = eval_metric(f, vecs, {"analysis": "ac", "vector": "out", "fn": "fc_3db", "band": [10, 1e6]})
        self.assertAlmostEqual(fc_meas, fc, delta=10)
        db = eval_metric(f, vecs, {"analysis": "ac", "vector": "out", "fn": "db_at", "freq": 100})
        self.assertAlmostEqual(db, -0.043, places=2)

    def test_tran_synthetic(self):
        t = np.linspace(0, 0.01, 10001)
        y = 4.0 * np.sin(2 * math.pi * 1000 * t) + 0.01
        vecs = {"v(out)": y}
        spec = {"analysis": "tran", "vector": "out", "window": [0.001, 0.003]}
        self.assertAlmostEqual(eval_metric(t, vecs, {**spec, "fn": "pp"}), 8.0, places=2)
        self.assertAlmostEqual(eval_metric(t, vecs, {**spec, "fn": "mean"}), 0.01, places=2)
        self.assertEqual(eval_metric(t, vecs, {**spec, "fn": "clip_frac", "level": 10.5}), 0.0)
        self.assertGreater(eval_metric(t, vecs, {**spec, "fn": "clip_frac", "level": 3.0}), 0.3)


@unittest.skipUnless(have_ngspice(), "ngspice not available")
class TestLiveSim(unittest.TestCase):
    def test_c1(self):
        m = run_case("c1_ne5532_amp")
        self.assertAlmostEqual(m["gain_1k"], 3.98, delta=0.05)
        self.assertAlmostEqual(m["gain_db_1k"], 12.0, delta=0.15)
        self.assertGreater(m["bw3db"], 200e3)
        self.assertAlmostEqual(m["vout_pp"], 7.96, delta=0.15)
        self.assertLess(abs(m["vout_offset"]), 0.05)
        self.assertEqual(m["vout_clip"], 0.0)
        self.assertNotIn("_errors", m)

    def test_c2_baseline(self):
        m = run_case("c2_bpf_20k")
        self.assertAlmostEqual(m["f0"], 19950, delta=300)
        self.assertGreater(m["q"], 9.0)
        self.assertLess(m["q"], 12.0)
        self.assertAlmostEqual(m["gain_20k"], 0.874, delta=0.03)
        self.assertNotIn("_errors", m)

    def test_c3(self):
        m = run_case("c3_sk_lpf_1k")
        self.assertAlmostEqual(m["fc_3db"], 648, delta=15)
        self.assertAlmostEqual(m["gain_100"], 0.99, delta=0.02)
        self.assertAlmostEqual(m["gain_1k"], 0.504, delta=0.02)
        self.assertNotIn("_errors", m)


class TestCommittedMetrics(unittest.TestCase):
    def test_files_and_flags(self):
        expect = {"c1_ne5532_amp": True, "c2_bpf_20k": False, "c3_sk_lpf_1k": True}
        for cid, passed in expect.items():
            p = os.path.join(ROOT, "cases", cid, "metrics.json")
            self.assertTrue(os.path.exists(p), p)
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            self.assertEqual(d["passed"], passed, cid)
            self.assertEqual(d["errors"], {}, cid)
            for a in d["analyses"]:
                self.assertTrue(d["analyses"][a]["ok"], f"{cid}/{a}")

    def test_c2_failed_constraints_are_the_expected_ones(self):
        with open(os.path.join(ROOT, "cases", "c2_bpf_20k", "metrics.json"), encoding="utf-8") as f:
            d = json.load(f)
        failed = [c["expr"] for c in d["constraints"] if not c["passed"]]
        self.assertEqual(len(failed), 3)
        self.assertTrue(any("f0 >=" in e for e in failed))
        self.assertTrue(any("q >=" in e for e in failed))
        self.assertTrue(any("gain_20k" in e for e in failed))


if __name__ == "__main__":
    unittest.main(verbosity=2)
