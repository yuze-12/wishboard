# -*- coding: utf-8 -*-
"""Offline unit tests for v0.9.3 additions: IPC-2221 power-net width by current, rail current
estimate, live LCSC price lookup (mocked fetch + cache), and MCP pcb_project pour switch."""
import json
import os
import tempfile
import unittest

from lceda_sim_agent import __version__, designflow, pricing
import mcp_server


def _design(extra_parts=None, extra_nets=None):
    parts = [{"ref": "U1", "kind": "opamp_dual", "value": "NE5532", "lcsc": "C7426"},
             {"ref": "R1", "kind": "R", "value": "10k", "lcsc": "C25804"},
             {"ref": "RF", "kind": "R", "value": "20k", "lcsc": "C25804"},
             {"ref": "RL", "kind": "R", "value": "10k", "lcsc": "C25804"},
             {"ref": "RD", "kind": "R", "value": "1k", "lcsc": "C25804"},
             {"ref": "C1", "kind": "C", "value": "100nF", "rating": "25V", "lcsc": "C153795"}]
    nets = {"U1": {"1": "OUT", "2": "INN", "3": "GND", "8": "VCC", "4": "VEE"},
            "R1": {"1": "IN", "2": "INN"}, "RF": {"1": "INN", "2": "OUT"},
            "RL": {"1": "OUT", "2": "GND"}, "RD": {"1": "VCC", "2": "GND"}, "C1": {"1": "VCC", "2": "GND"}}
    parts += extra_parts or []
    nets.update(extra_nets or {})
    return {"name": "t", "parts": parts, "nets": nets,
            "sources": [{"ref": "VCC", "pos": "VCC", "neg": "0", "spec": "DC 12"},
                        {"ref": "VEE", "pos": "VEE", "neg": "0", "spec": "DC -12"},
                        {"ref": "VIN", "pos": "IN", "neg": "0", "spec": "DC 0 AC 1 SIN(0 0.5 1k)"}],
            "analyses": ["ac"],
            "measures": {"g": {"analysis": "ac", "vector": "OUT", "fn": "gain_at", "freq": 100}},
            "constraints": ["g >= 0"]}


class TestPowerWidth(unittest.TestCase):
    def test_ipc2221_width(self):
        from lceda_sim_agent.pcb import ipc2221_width_mil as w
        self.assertEqual(w(0), 12.0)
        self.assertEqual(w(0.03), 12.0)       # tiny current -> clamped to 12 mil floor
        self.assertEqual(w(1.0), 12.0)        # 1 A @10C 1oz external ~11.7 mil -> ceil 12
        self.assertEqual(w(2.0), 31.0)
        self.assertEqual(w(3.0), 54.0)
        self.assertEqual(w(50.0), 100.0)      # upper clamp
        self.assertEqual(w(1.0, external=False), 31.0)   # internal layer k=0.024 -> ~30.7 mil

    def test_rail_currents_estimate(self):
        est = designflow._sanitize(_design(), "test")["estimate"]
        rc = est["rail_currents_a"]
        # VCC: NE5532 2 amps x 10 mA + RD 12V/1k = 32 mA, x1.5 headroom = 0.048 A
        self.assertAlmostEqual(rc["VCC"], 0.048, places=4)
        # VEE: op-amp quiescent only = 20 mA, x1.5 = 0.03 A
        self.assertAlmostEqual(rc["VEE"], 0.03, places=4)

    def test_rail_current_between_rails(self):
        # resistor directly between VCC and VEE (12V + 12V drop across 1k -> 24 mA on both rails)
        d = _design(extra_parts=[{"ref": "RB", "kind": "R", "value": "1k"}],
                    extra_nets={"RB": {"1": "VCC", "2": "VEE"}})
        rc = designflow._sanitize(d, "test")["estimate"]["rail_currents_a"]
        self.assertAlmostEqual(rc["VCC"], (0.02 + 0.012 + 0.024) * 1.5, places=4)
        self.assertAlmostEqual(rc["VEE"], (0.02 + 0.024) * 1.5, places=4)


class TestPricing(unittest.TestCase):
    def test_lookup_cache_and_offline_fallback(self):
        tmp = os.path.join(tempfile.gettempdir(), f"wb_prices_{os.getpid()}.json")
        if os.path.exists(tmp):
            os.remove(tmp)
        calls = []

        def fake_fetch(code):
            calls.append(code)
            return {"usd": 0.1, "stock": 100, "library": "base", "name": "x"} if code == "C7426" else None

        pm = pricing.lookup_lcsc_prices(["C7426", "C000001", "bogus"], cache_path=tmp, fetch=fake_fetch)
        self.assertEqual(list(pm), ["C7426"])
        self.assertAlmostEqual(pm["C7426"]["rmb"], 0.72, places=4)
        self.assertEqual(calls, ["C7426", "C000001"])

        def boom(code):
            raise RuntimeError("offline")

        pm2 = pricing.lookup_lcsc_prices(["C7426"], cache_path=tmp, fetch=boom)
        self.assertAlmostEqual(pm2["C7426"]["rmb"], 0.72, places=4)
        self.assertEqual(calls, ["C7426", "C000001"], "fresh cache must not call fetch again")
        # expired + network error -> stale price is kept rather than dropped
        pm3 = pricing.lookup_lcsc_prices(["C7426"], cache_path=tmp, fetch=boom, ttl_s=0)
        self.assertAlmostEqual(pm3["C7426"]["rmb"], 0.72, places=4)
        os.remove(tmp)

    def test_sanitize_uses_live_prices(self):
        pm = {"C7426": {"rmb": 0.75}, "C25804": {"rmb": 0.01}}
        est = designflow._sanitize(_design(), "test", price_map=pm)["estimate"]
        self.assertEqual(est["bom_cost_source"], "live")
        self.assertEqual(est["bom_cost_live_parts"], 5)   # C153795 not in price_map -> table fallback
        # 0.75 + 4*0.01 + C153795 falls back to the table (0.02 * 1.4 for 25V) = 0.818
        self.assertAlmostEqual(est["bom_cost_rmb"], 0.82, places=2)
        self.assertIn("立创实时单价", est["bom_cost_note"])
        self.assertIn("5/6", est["bom_cost_note"])


class TestMcpV093(unittest.TestCase):
    def test_version_and_pour_schema(self):
        self.assertEqual(mcp_server.VERSION, __version__)
        self.assertEqual(mcp_server.VERSION, "0.9.4")
        tool = next(t for t in mcp_server.TOOLS if t["name"] == "pcb_project")
        props = tool["inputSchema"]["properties"]
        self.assertIn("pour", props)
        self.assertTrue(props["pour"]["default"])
        self.assertIn("mounting_holes", props)


if __name__ == "__main__":
    unittest.main()