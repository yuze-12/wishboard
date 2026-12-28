# -*- coding: utf-8 -*-
"""Smoke test for lceda-sim-agent MCP server (stdio JSON-RPC).

Spawns mcp_server.py, checks initialize / tools/list / a few tool calls.
Run:  python scripts/smoke_mcp.py
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.environ.get("LCEDA_SIM_PYTHON") or sys.executable


def main():
    env = os.environ.copy()
    env["LCEDA_SIM_ROOT"] = ROOT
    env["LCEDA_SIM_PYTHON"] = PY
    p = subprocess.Popen([PY, os.path.join(ROOT, "mcp_server.py")], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace", cwd=ROOT, env=env)

    def rpc(obj):
        p.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        p.stdin.flush()
        line = p.stdout.readline()
        if not line:
            raise RuntimeError("server closed stdout: " + (p.stderr.read() or "")[:500])
        return json.loads(line)

    def call(i, name, args=None):
        r = rpc({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                 "params": {"name": name, "arguments": args or {}}})
        res = r.get("result") or {}
        txt = (res.get("content") or [{}])[0].get("text", "")
        if res.get("isError"):
            raise RuntimeError(f"{name} error: {txt[:300]}")
        return json.loads(txt)

    try:
        r = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18"}})
        info = r["result"]["serverInfo"]
        print("initialize:", info)
        assert info["name"] == "lceda-sim-agent"

        tl = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in tl["result"]["tools"]]
        print("tools:", len(names), names)
        assert len(names) == 16
        assert "pcb_build" in names and "pcb_project" in names

        g = call(3, "sim_guide")
        print("guide: cases", [c["case"] for c in g["cases"]], "flows",
              [f["name"] for f in g["flows"]], "recipes", len(g["recipes"]))
        gcases = [c["case"] for c in g["cases"]]
        assert all(x in gcases for x in ("c1_ne5532_amp", "c2_bpf_20k", "c3_sk_lpf_1k"))
        assert len(g["recipes"]) >= 8

        lc = call(4, "list_cases")
        by = {c["case"]: c for c in lc["cases"]}
        print("list_cases:", {k: (v.get("metrics_passed"), v.get("verify")) for k, v in by.items()})
        assert by["c1_ne5532_amp"]["metrics_passed"] is True
        assert by["c2_bpf_20k"]["verify"]["passed"] is True

        ci = call(5, "case_info", {"case": "c2_bpf_20k"})
        print("case_info c2: constraints", len(ci["spec"]["constraints"]), "flows",
              [f["name"] for f in ci.get("flows", [])])
        assert ci["metrics"]["passed"] is False

        c1 = call(51, "case_info", {"case": "c1_ne5532_amp"})
        print("case_info c1 pcb:", {k: c1["pcb"].get(k) for k in ("passed", "drc_passed", "components", "autoroute")},
              "| board", c1["pcb"]["board"]["width_mm"], "x", c1["pcb"]["board"]["height_mm"], "mm")
        assert c1["pcb"]["passed"] is True and c1["pcb"]["drc_passed"] is True

        sim = call(6, "sim_run", {"case": "c1_ne5532_amp"})
        print("sim_run c1: passed", sim["passed"], "gain_1k", round(sim["metrics"]["gain_1k"], 4),
              "bw3db", round(sim["metrics"]["bw3db"] / 1e6, 3), "MHz")
        assert sim["passed"] is True

        fl = call(7, "sim_flow_list")
        print("flow_list:", [f["name"] for f in fl["flows"]])
        assert len(fl["flows"]) == 4

        dr = call(8, "sim_flow_run", {"flow": "c2_verify_only", "dry_run": True})
        print("dry_run c2_verify_only: steps", [s["id"] for s in dr["steps"]])
        assert dr.get("dry_run") is True

        print("SMOKE: PASS")
    finally:
        try:
            p.stdin.close()
        except Exception:
            pass
        try:
            p.wait(timeout=10)
        except Exception:
            p.kill()


if __name__ == "__main__":
    main()
