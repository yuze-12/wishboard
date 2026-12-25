# -*- coding: utf-8 -*-
"""W4 tests: E96 helpers, optimiser result (C2), Monte Carlo (C3) + live mini-MC.

Run:  PYTHONPATH=src python tests/test_w4.py
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import engine  # noqa: E402
from lceda_sim_agent.mc import run_mc  # noqa: E402
from lceda_sim_agent.optimize import e96_neighbors, e96_range, e96_snap  # noqa: E402
from lceda_sim_agent.runner import ngspice_path  # noqa: E402


def have_ngspice():
    try:
        ngspice_path()
        return True
    except Exception:
        return False


def load(cid, name):
    with open(os.path.join(ROOT, "cases", cid, name), encoding="utf-8") as f:
        return json.load(f)


class TestE96(unittest.TestCase):
    def test_snap(self):
        self.assertEqual(e96_snap(382.875), 383.0)
        self.assertEqual(e96_snap(390), 392.0)
        self.assertEqual(e96_snap(72000), 71500.0)
        self.assertEqual(e96_snap(169736), 169000.0)
        self.assertEqual(e96_snap(1e-8), 1e-8)

    def test_range_and_neighbors(self):
        r = e96_range(300, 500)
        for v in (301, 316, 357, 383, 392, 499):
            self.assertIn(float(v), r)
        self.assertEqual(e96_neighbors(383, 2), [365.0, 374.0, 383.0, 392.0, 402.0])
        self.assertIn(1000.0, e96_neighbors(976, 2))


class TestWithParams(unittest.TestCase):
    def test_override(self):
        _, _, _, mapping = engine.load_bundle(os.path.join(ROOT, "cases"), "c2_bpf_20k")
        m2 = engine.with_params(mapping, {"R5": 71500})
        vals = {it["ref"]: it["value"] for it in m2["items"]}
        self.assertEqual(vals["R5"], 71500)
        self.assertEqual(vals["R6"], 160000)  # untouched
        with self.assertRaises(ValueError):
            engine.with_params(mapping, {"U1": 1})


class TestOptimizeArtifact(unittest.TestCase):
    def test_c2_opt(self):
        d = load("c2_bpf_20k", "opt.json")
        bp = d["best_params"]
        self.assertEqual(set(bp), {"R5", "R7", "R6"})
        # final values must be E96 standard values inside the bounds
        for ref, (lo, hi) in {"R5": (50000, 120000), "R7": (300, 500), "R6": (120000, 220000)}.items():
            self.assertIn(bp[ref], e96_range(lo, hi), f"{ref}={bp[ref]} not E96")
        self.assertTrue(d["feasible"])
        self.assertTrue(d["spec_passed"])
        m = d["best_metrics"]
        self.assertLessEqual(abs(m["f0"] - 20000) / 20000, 0.01)       # f0 within 1%
        self.assertLessEqual(abs(m["q"] - 10) / 10, 0.05)               # Q within 5%
        self.assertLessEqual(abs(m["gain_20k"] - 1.0) / 1.0, 0.02)      # gain within 2%
        self.assertTrue(all(c["passed"] for c in d["spec_constraints"]))
        self.assertLess(d["objective"], 0.02)
        self.assertGreaterEqual(d["evaluations"], 50)


class TestMonteCarloArtifact(unittest.TestCase):
    def test_baseline(self):
        d = load("c3_sk_lpf_1k", "mc.json")
        self.assertEqual(d["n"], 60)
        self.assertEqual(d["passed"] + d["failed"], 60)
        self.assertAlmostEqual(d["yield_pct"], 86.67, places=1)
        self.assertEqual(len(d["fails"]), d["failed"])
        # most sensitive device for fc_3db must be identified
        top = d["most_sensitive"]["fc_3db"][0]["ref"]
        self.assertEqual(top, "C2")
        st = d["stats"]["fc_3db"]
        self.assertLess(st["min"], st["p05"])
        self.assertLess(st["p05"], st["p95"])
        # failing samples keep real (non-zero) capacitor values
        f0 = d["fails"][0]
        self.assertGreater(f0["params"]["C1"], 1e-9)
        self.assertLess(f0["params"]["C1"], 1e-7)

    def test_improved(self):
        d = load("c3_sk_lpf_1k", "mc_improved.json")
        self.assertEqual(d["n"], 60)
        self.assertAlmostEqual(d["yield_pct"], 100.0, places=1)
        self.assertEqual(d["failed"], 0)
        self.assertAlmostEqual(d["params"]["C1"]["tol"], 0.02)


@unittest.skipUnless(have_ngspice(), "ngspice not available")
class TestLiveMiniMC(unittest.TestCase):
    def test_mini_mc(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            res = run_mc("c3_sk_lpf_1k", os.path.join(ROOT, "cases"), td,
                         n=6, seed=3, log=lambda *a, **k: None, save=False)
        self.assertEqual(res["n"], 6)
        self.assertEqual(res["passed"] + res["failed"], 6)
        self.assertTrue(0.0 <= res["yield_frac"] <= 1.0)
        self.assertIn("fc_3db", res["stats"])
        self.assertIn("C2", [x["ref"] for x in res["most_sensitive"]["fc_3db"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
