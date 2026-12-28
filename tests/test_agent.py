# -*- coding: utf-8 -*-
"""Agent-layer tests: AGENTS.md contract, MCP server (stdio JSON-RPC), plugin bundle.

Run:  PYTHONPATH=src python tests/test_agent.py
"""
import importlib.util
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(os.path.expanduser("~"), ".workbuddy-ai", "plugins", "marketplaces",
                      "workbuddy-plugins-local", "lceda-sim-agent")

EXPECTED_TOOLS = [
    "sim_guide", "list_cases", "case_info", "sim_run", "sim_optimize", "sim_montecarlo",
    "sim_flow_list", "sim_flow_run", "sim_flow_status", "sim_flow_resume",
    "lceda_doctor", "lceda_search", "lceda_build", "lceda_inspect", "pcb_build", "pcb_project",
]


def _load_server():
    p = os.path.join(ROOT, "mcp_server.py")
    spec = importlib.util.spec_from_file_location("lceda_mcp_server", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestAgentLayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _load_server()

    def test_agents_md(self):
        p = os.path.join(ROOT, "AGENTS.md")
        self.assertTrue(os.path.exists(p))
        text = open(p, encoding="utf-8").read()
        for needle in ("三条铁律", "waiting_approval", "sim_guide", "sim_run", "sim_flow_resume",
                       "pcb_build", "行为级模型"):
            self.assertIn(needle, text)

    def test_initialize(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(r["result"]["serverInfo"]["name"], "lceda-sim-agent")
        self.assertIn("tools", r["result"]["capabilities"])

    def test_tools_list(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(names, EXPECTED_TOOLS)
        for t in r["result"]["tools"]:
            self.assertTrue(t.get("description"))
            self.assertEqual(t["inputSchema"].get("type"), "object")

    def _call(self, name, args=None):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                             "params": {"name": name, "arguments": args or {}}})
        res = r["result"]
        self.assertFalse(res.get("isError"), res["content"][0]["text"][:300])
        return json.loads(res["content"][0]["text"])

    def test_guide(self):
        g = self._call("sim_guide")
        cases = [c["case"] for c in g["cases"]]
        for cid in ("c1_ne5532_amp", "c2_bpf_20k", "c3_sk_lpf_1k"):
            self.assertIn(cid, cases)
        self.assertEqual(len(g["flows"]), 4)
        self.assertGreaterEqual(len(g["recipes"]), 8)
        self.assertGreaterEqual(len(g["rules"]), 4)

    def test_list_cases_and_info(self):
        d = self._call("list_cases")
        by = {c["case"]: c for c in d["cases"]}
        self.assertTrue(by["c1_ne5532_amp"]["metrics_passed"])
        self.assertFalse(by["c2_bpf_20k"]["metrics_passed"])
        self.assertTrue(by["c2_bpf_20k"]["verify"]["passed"])
        info = self._call("case_info", {"case": "c3_sk_lpf_1k"})
        self.assertEqual(info["mc"]["yield_pct"], 86.67)
        self.assertEqual(len(info["spec"]["constraints"]), 2)
        c1 = self._call("case_info", {"case": "c1_ne5532_amp"})
        self.assertTrue(c1["pcb"]["drc_passed"])
        self.assertEqual(c1["pcb"]["components"], 9)

    def test_flow_list_tool(self):
        d = self._call("sim_flow_list")
        self.assertEqual(sorted(f["name"] for f in d["flows"]),
                         ["c1_pcb_fab", "c2_corrupt_rollback", "c2_optimize_apply", "c2_verify_only"])

    def test_unknown_tool_is_error(self):
        r = self.srv.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "nope", "arguments": {}}})
        self.assertTrue(r["result"]["isError"])

    def test_plugin_bundle(self):
        if not os.path.isdir(PLUGIN):
            self.skipTest("plugin not installed on this machine")
        pj = json.load(open(os.path.join(PLUGIN, ".codebuddy-plugin", "plugin.json"), encoding="utf-8"))
        self.assertEqual(pj["name"], "lceda-sim-agent")
        self.assertEqual(pj["extensions"]["ai.workbuddy"]["connectors"][0]["name"], "sim")
        mj = json.load(open(os.path.join(PLUGIN, "mcp.json"), encoding="utf-8"))
        srv = mj["mcpServers"]["sim"]
        self.assertEqual(srv["type"], "stdio")
        self.assertTrue(srv["env"]["LCEDA_SIM_ROOT"].endswith("lceda-sim-agent"))
        a = open(os.path.join(PLUGIN, "server", "mcp_server.py"), "rb").read()
        b = open(os.path.join(ROOT, "mcp_server.py"), "rb").read()
        self.assertEqual(a, b, "plugin server copy is stale; re-copy mcp_server.py")
        self.assertTrue(os.path.exists(os.path.join(PLUGIN, "skills", "lceda-sim", "SKILL.md")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
