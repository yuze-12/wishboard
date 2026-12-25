# -*- coding: utf-8 -*-
"""W6 tests: reproduce script, model matrix artifacts, docs and diagrams.

Run:  PYTHONPATH=src python tests/test_w6.py
"""
from __future__ import annotations

import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class TestDocs(unittest.TestCase):
    def test_docs_exist(self):
        for rel in ("docs/ARCHITECTURE.md", "docs/REPRODUCE.md", "docs/MODEL_MATRIX.md"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)
        self.assertIn("architecture.png", read("docs/ARCHITECTURE.md"))
        self.assertIn("flow.png", read("docs/ARCHITECTURE.md"))
        self.assertIn("reproduce.py", read("docs/REPRODUCE.md"))
        self.assertIn("model_matrix.py", read("docs/MODEL_MATRIX.md"))

    def test_diagrams(self):
        for rel, min_size in (("docs/architecture.png", 50000), ("docs/flow.png", 30000)):
            p = os.path.join(ROOT, rel)
            self.assertTrue(os.path.exists(p), rel)
            self.assertGreater(os.path.getsize(p), min_size, rel)

    def test_readme_acceptance_summary(self):
        t = read("README.md")
        for needle in ("目标验收表（摘要", "A8", "A9", "scripts/reproduce.py", "docs/MODEL_MATRIX.md"):
            self.assertIn(needle, t)

    def test_scripts_exist(self):
        for rel in ("scripts/reproduce.py", "scripts/model_matrix.py", "scripts/draw_diagrams.py"):
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)


class TestCompat(unittest.TestCase):
    def test_configs(self):
        tasks = json.loads(read("compat/tasks.json"))
        self.assertEqual([t["id"] for t in tasks["tasks"]], ["c1_sim", "c2_opt", "c3_mc"])
        prov = json.loads(read("compat/providers.json"))
        self.assertGreaterEqual(len(prov), 4)
        for p in prov.values():
            self.assertIn("api_key_env", p)
            self.assertIn("models", p)
            self.assertIn("base_url", p)

    def test_latest_matrix(self):
        d = json.loads(read("compat/results/latest.json"))
        res = d["results"]
        self.assertGreaterEqual(len(res), 6)
        self.assertTrue(all(r["passed"] for r in res), [r for r in res if not r["passed"]])
        pairs = {(r["model"], r["task"]) for r in res}
        for m in ("deepseek-flash", "deepseek-v4-pro"):
            for t in ("c1_sim", "c2_opt", "c3_mc"):
                self.assertIn((m, t), pairs)
        skipped = {s["provider"] for s in d.get("skipped", [])}
        self.assertIn("dashscope", skipped)


class TestReproduceSummary(unittest.TestCase):
    def test_latest_summary(self):
        base = os.path.join(ROOT, "runs", "reproduce")
        if not os.path.isdir(base):
            self.skipTest("runs/reproduce not present (run scripts/reproduce.py first)")
        runs = sorted(os.listdir(base))
        self.assertTrue(runs)
        with open(os.path.join(base, runs[-1], "summary.json"), encoding="utf-8") as f:
            s = json.load(f)
        self.assertTrue(s["ok"], [x for x in s["steps"] if not x["passed"]])
        self.assertGreaterEqual(len(s["steps"]), 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
