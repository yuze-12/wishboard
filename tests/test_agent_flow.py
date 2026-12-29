# -*- coding: utf-8 -*-
"""Agent pipeline tests: requirement parsing, report, charts, web server, live run (rules mode).

Run:  PYTHONPATH=src python tests/test_agent_flow.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import agentflow as af  # noqa: E402
from lceda_sim_agent import charts, report as rpt, reqspec  # noqa: E402


class TestReqSpec(unittest.TestCase):
    def test_rule_parse_c1(self):
        r = reqspec.parse_requirement(
            "用 NE5532 做一个两级同相放大电路，总增益 4 倍，±12V 供电，带宽至少 200kHz，输出 ±4V 峰值不失真", use_llm=False)
        self.assertEqual(r["template"], "c1_ne5532_amp")
        self.assertEqual(r["source"], "rules")
        self.assertAlmostEqual(r["params"]["gain"], 4.0)
        self.assertAlmostEqual(r["params"]["bw_min"], 200000.0)

    def test_rule_parse_c2(self):
        r = reqspec.parse_requirement("用 NE5532 设计一个二阶带通滤波器，中心频率 20kHz，Q=10，中心增益 1.0", use_llm=False)
        self.assertEqual(r["template"], "c2_bpf_20k")
        self.assertAlmostEqual(r["params"]["f0"], 20000.0)
        self.assertAlmostEqual(r["params"]["q"], 10.0)

    def test_rule_parse_c3(self):
        r = reqspec.parse_requirement("用 NE5532 设计一个 Sallen-Key 二阶低通滤波器，截止频率约 650Hz", use_llm=False)
        self.assertEqual(r["template"], "c3_sk_lpf_1k")
        self.assertAlmostEqual(r["params"]["fc"], 650.0)

    def test_rule_parse_no_template_raises(self):
        with self.assertRaises(reqspec.NoTemplateError):
            reqspec.parse_requirement("做一个 555 定时器 LED 闪烁灯，1Hz，3.3V 供电", use_llm=False)

    def test_rule_parse_forced_template(self):
        r = reqspec.parse_requirement("中心频率 25kHz，Q=8，增益 1.5", use_llm=False, template="c2_bpf_20k")
        self.assertEqual(r["template"], "c2_bpf_20k")
        self.assertAlmostEqual(r["params"]["f0"], 25000.0)
        self.assertAlmostEqual(r["params"]["q"], 8.0)
        self.assertAlmostEqual(r["params"]["gain"], 1.5)

    def test_build_spec_c2(self):
        cases = os.path.join(ROOT, "cases")
        b = reqspec.build_spec("c2_bpf_20k", {"f0": 25000, "q": 8, "gain": 1.0}, cases)
        spec, opt = b["spec"], b["opt_spec"]
        self.assertIn("f0 >= 24750 and f0 <= 25250", spec["constraints"])
        self.assertIn("q >= 7.6 and q <= 8.4", spec["constraints"])
        self.assertIn("abs(f0 - 25000)", opt["objective"])
        self.assertIn("abs(q - 8)", opt["objective"])
        self.assertIn("R5", opt["params"])

    def test_build_spec_c1_and_c3(self):
        cases = os.path.join(ROOT, "cases")
        b1 = reqspec.build_spec("c1_ne5532_amp", {"gain": 5.0}, cases)
        self.assertTrue(any("gain_1k >= 4.75" in c for c in b1["spec"]["constraints"]))
        self.assertEqual(b1["spec"]["analyses"], ["ac", "tran"])
        b3 = reqspec.build_spec("c3_sk_lpf_1k", {"fc": 1000.0}, cases)
        self.assertIn("fc_3db >= 950 and fc_3db <= 1050", b3["spec"]["constraints"])


class TestReportAndCharts(unittest.TestCase):
    def test_md_to_html(self):
        md = "# 标题\n\n| a | b |\n|---|---|\n| 1 | **2** |\n\n- x `c`\n\n![图](assets/x.png)\n"
        h = rpt.md_to_html(md, asset_prefix="/api/asset/r1/")
        self.assertIn("<h1>标题</h1>", h)
        self.assertIn("<table>", h)
        self.assertIn("<strong>2</strong>", h)
        self.assertIn('<img alt="图" src="/api/asset/r1/assets/x.png">', h)
        self.assertIn("<li>x <code>c</code></li>", h)

    def test_bom_and_targets(self):
        bom = rpt.parse_bom(os.path.join(ROOT, "cases", "c1_ne5532_amp", "bom.csv"))
        self.assertEqual(len(bom), 4)
        self.assertEqual(bom[0]["Designator"], "C1,C2")
        items = rpt.target_items("c2_bpf_20k", {"f0": 20000, "q": 10, "gain": 1.0})
        self.assertEqual([i["key"] for i in items], ["f0", "q", "gain_20k"])
        self.assertTrue(rpt.row_passed(items[0], 20091.7))
        self.assertFalse(rpt.row_passed(items[0], 19793.2))

    def test_charts_from_existing_waveforms(self):
        sim_dir = os.path.join(ROOT, "runs", "sim")
        base = None
        if os.path.isdir(sim_dir):
            for n in sorted(os.listdir(sim_dir), reverse=True):
                p = os.path.join(sim_dir, n)
                if n.startswith("c1_ne5532_amp") and os.path.isfile(os.path.join(p, "ac.csv")):
                    base = p
                    break
        if not base:
            self.skipTest("no C1 simulation waveforms in runs/sim")
        td = tempfile.mkdtemp(prefix="lceda_charts_")
        try:
            b = charts.bode_chart(os.path.join(base, "ac.csv"), os.path.join(td, "b.png"), markers=[(1000.0, "1 kHz")])
            t = charts.tran_chart(os.path.join(base, "tran.csv"), os.path.join(td, "t.png"), window=[0.001, 0.003])
            c = charts.compare_chart({"f0": 19793.0, "q": 9.44, "gain_20k": 0.884},
                                     {"f0": 20091.7, "q": 9.985, "gain_20k": 0.9976},
                                     [{"key": "f0", "label": "f0", "target": 20000, "tol": 0.01},
                                      {"key": "q", "label": "Q", "target": 10, "tol": 0.05},
                                      {"key": "gain_20k", "label": "gain", "target": 1.0, "tol": 0.02}],
                                     os.path.join(td, "c.png"))
            for p in (b, t, c):
                self.assertTrue(os.path.getsize(p) > 5000, p)
        finally:
            shutil.rmtree(td, ignore_errors=True)


class TestWebServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("lceda_web_server", os.path.join(ROOT, "web", "server.py"))
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        from http.server import ThreadingHTTPServer
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 8799), cls.mod.Handler)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def _get(self, path):
        with urllib.request.urlopen("http://127.0.0.1:8799" + path, timeout=20) as r:
            return r.status, r.read().decode("utf-8")

    def test_bootstrap(self):
        code, body = self._get("/api/bootstrap")
        self.assertEqual(code, 200)
        d = json.loads(body)
        # templates = accepted designs in the template cache (free design is the default now)
        self.assertIsInstance(d["templates"], list)
        for t in d["templates"]:
            self.assertIn("id", t)
        self.assertGreaterEqual(len(d["examples"]), 4)
        self.assertIn("llm", d)

    def test_index_page(self):
        code, body = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn("愿成板", body)
        self.assertIn("WISHBOARD", body)
        self.assertIn("制造包", body)
        self.assertIn("/static/app.js", body)

    def test_static(self):
        code, body = self._get("/static/app.js")
        self.assertEqual(code, 200)
        self.assertIn("startRun", body)
        code, body = self._get("/static/style.css")
        self.assertIn("--cyan", body)

    def test_run_view_latest(self):
        runs = af.list_agent_runs(os.path.join(ROOT, "runs"))
        done = [r for r in runs if r["status"] in ("done", "waiting_approval")]
        if not done:
            self.skipTest("no finished agent runs")
        code, body = self._get("/api/run/" + done[0]["run_id"])
        self.assertEqual(code, 200)
        d = json.loads(body)
        self.assertIn(d["state"]["status"], ("done", "waiting_approval"))
        self.assertTrue(d["report_html"])
        self.assertTrue(any(x["label"] == "报告 Markdown" for x in d["downloads"]))


class TestLiveAgentRules(unittest.TestCase):
    def test_c3_rules_run(self):
        """Rule-mode run on C3 (no optimize, no PCB): spec -> sim -> report; then reject."""
        import tempfile
        runs_tmp = tempfile.mkdtemp(prefix="lceda_rules_runs_")
        res = af.run_agent("用 NE5532 设计一个 Sallen-Key 二阶低通滤波器，截止频率约 650Hz，通带增益 1.0",
                           os.path.join(ROOT, "cases"), runs_tmp,
                           use_llm=False, log=lambda *a, **k: None, design="off")
        self.assertEqual(res["status"], "waiting_approval", res.get("error"))
        self.assertEqual(res["case"], "c3_sk_lpf_1k")
        self.assertEqual(res["source"], "rules")
        self.assertTrue(res["base"]["passed"])
        run_dir = res["dir"]
        self.assertTrue(os.path.isfile(os.path.join(run_dir, "report.md")))
        self.assertTrue(os.path.isfile(os.path.join(run_dir, "assets", "bode_base.png")))
        self.assertTrue(os.path.isfile(os.path.join(run_dir, "assets", "compare.png")))
        md = open(os.path.join(run_dir, "report.md"), encoding="utf-8").read()
        for needle in ("技术指标", "电路方案", "仿真与优化", "BOM", "实物阶段注意事项"):
            self.assertIn(needle, md)
        rej = af.resume_agent(res["run_id"], os.path.join(ROOT, "cases"), runs_tmp,
                              approve=False, log=lambda *a, **k: None)
        self.assertEqual(rej["status"], "rejected")


class TestDesignStage(unittest.TestCase):
    def test_static_and_units(self):
        from lceda_sim_agent import designflow
        from lceda_sim_agent.models import map_ir
        from lceda_sim_agent.netlist import build_ir
        from lceda_sim_agent.spice import generate_deck
        # synthetic Protel netlist -> IR -> inline subckt mapping -> deck
        parts = [
            {"ref": "U1", "kind": "opamp_dual", "value": "NE5532", "lcsc": "C7426", "mpn": "NE5532", "footprint": "SOIC-8"},
            {"ref": "U9", "kind": "custom", "value": "MYCHIP", "lcsc": "C999", "mpn": "MYCHIP", "footprint": "DIP-8"},
            {"ref": "R1", "kind": "R", "value": "10k", "lcsc": "C1", "mpn": "10k", "footprint": "R0603"},
        ]
        nets = {"U1": {"1": "OUT", "2": "INN", "3": "GND", "8": "VCC", "4": "VEE"},
                "U9": {"1": "IN", "2": "OUT", "3": "GND", "4": "GND", "5": "GND", "6": "GND", "7": "GND", "8": "VCC"},
                "R1": {"1": "IN", "2": "OUT"}}
        text = designflow.synthetic_netlist(parts, nets)
        ir = build_ir("t", text)
        self.assertEqual({c["ref"] for c in ir["components"]}, {"U1", "U9", "R1"})
        dm = {"U9": {"model": "MYCHIP", "pins": [str(i) for i in range(1, 9)],
                     "text": ".subckt MYCHIP 1 2 3 4 5 6 7 8\nR1 1 2 1k\n.ends"}}
        m = map_ir(ir, device_models=dm)
        self.assertEqual(m["unmapped"], [])
        kinds = {it["ref"]: it["kind"] for it in m["items"]}
        self.assertEqual(kinds["U9"], "subckt")
        self.assertEqual(kinds["U1"], "opamp_dual")
        deck = generate_deck(ir, m, "tran", "tran.csv", ["v(out)"])
        self.assertIn("XU9 IN OUT 0 0 0 0 0 VCC MYCHIP", deck)
        # web + cli wiring
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
        self.assertIn("forceDesign", html)
        self.assertIn("模板缓存", html)
        self.assertNotIn("caseSel", html)
        self.assertIn("historyWrap", html)
        self.assertIn("生成历史", html)
        js = open(os.path.join(ROOT, "web", "app.js"), encoding="utf-8").read()
        self.assertIn('id: "design"', js)
        for needle in ("stepVersion", "toggleRun", "selectRun", "hist-rec", "verNewer"):
            self.assertIn(needle, js)
        self.assertNotIn("onHistoryWheel", js)
        self.assertNotIn('"wheel"', js)
        from lceda_sim_agent import cli
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                cli.main(["agent", "--help"])
            except SystemExit:
                pass
        self.assertIn("--design", buf.getvalue())

    def test_live_design_case(self):
        """Free-form LLM design -> fast sim -> LCEDA build -> real netlist verify (needs DEEPSEEK_API_KEY)."""
        from lceda_sim_agent import designflow, reqspec
        if not reqspec.available_provider():
            self.skipTest("no LLM API key in environment")
        import tempfile
        cases = tempfile.mkdtemp(prefix="lceda_design_cases_")
        runs = tempfile.mkdtemp(prefix="lceda_design_runs_")
        req = ("用 NE5532 设计一个反相一阶有源低通滤波器：通带（100Hz）增益 2 倍，"
               "-3dB 截止频率 1kHz，±12V 供电；输入 0.5V 峰值 1kHz 正弦时输出不削顶，直流失调小于 50mV。")
        d = designflow.design_case(req, cases, runs, use_llm=True, max_iter=4, log=lambda *a, **k: None)
        self.assertTrue(d["case"].startswith("auto_"))
        self.assertGreaterEqual(len(d["iterations"]), 1)
        self.assertTrue(d["iterations"][-1].get("all_ok"), d["iterations"][-1])
        self.assertTrue(os.path.isfile(os.path.join(cases, d["case"], "netlist.net")))
        self.assertTrue(os.path.isfile(os.path.join(cases, d["case"], "spec.json")))
        self.assertTrue(os.path.isfile(os.path.join(cases, d["case"], "case.json")))
        from lceda_sim_agent.simrun import run_sim_case
        res = run_sim_case(d["case"], cases, runs, spec_name=d["spec_path"], tag="test_real")
        self.assertTrue(res["passed"], res.get("constraints"))


class TestDfm(unittest.TestCase):
    @staticmethod
    def _make_xlsx(path, rows):
        import zipfile
        shared = []
        def sid(txt):
            if txt not in shared:
                shared.append(txt)
            return shared.index(txt)
        def col_letter(i):
            s = ""
            i += 1
            while i:
                i, r = divmod(i - 1, 26)
                s = chr(65 + r) + s
            return s
        xml_rows = []
        for ri, row in enumerate(rows):
            cells = []
            for ci, val in enumerate(row):
                if val == "":
                    continue
                cells.append(f'<c r="{col_letter(ci)}{ri + 1}" t="s"><v>{sid(str(val))}</v></c>')
            xml_rows.append(f'<row r="{ri + 1}">' + "".join(cells) + "</row>")
        sheet = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                 + "".join(xml_rows) + "</sheetData></worksheet>")
        sst = ('<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               + "".join(f"<si><t>{s}</t></si>" for s in shared) + "</sst>")
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("xl/sharedStrings.xml", sst)
            z.writestr("xl/worksheets/sheet1.xml", sheet)

    def _fixture(self, tmp, bad_gerber=False, bad_bom=False, mismatch=False):
        import zipfile
        fab = os.path.join(tmp, "fab")
        os.makedirs(os.path.join(fab, "gerber"), exist_ok=True)
        gz = os.path.join(fab, "gerber", "Auto_demo-Gerber.zip")
        entries = ["Gerber_TopLayer.GTL", "Gerber_BottomLayer.GBL", "Gerber_TopSolderMaskLayer.GTS",
                   "Gerber_BottomSolderMaskLayer.GBS", "Gerber_TopSilkscreenLayer.GTO",
                   "Gerber_BoardOutlineLayer.GKO", "Drill_PTH_Through.DRL"]
        if bad_gerber:
            entries.remove("Gerber_TopLayer.GTL")
        with zipfile.ZipFile(gz, "w") as z:
            for e in entries:
                z.writestr(e, "X" * 200)
        bom_rows = [["No.", "Quantity", "Comment", "Designator", "Footprint", "Value", "Manufacturer Part", "Manufacturer", "Supplier Part", "Supplier"],
                    ["1", "1", "10k", "R1", "R0603", "10k", "RC0603", "YAGEO", "" if bad_bom else "C25804", "LCSC"],
                    ["2", "1", "100nF", "C1", "C0603", "100nF", "CC0603", "TDK", "C14663", "LCSC"]]
        self._make_xlsx(os.path.join(fab, "BOM.xlsx"), bom_rows)
        pos = os.path.join(fab, "positions.csv")
        txt = "Designator\tDevice\tFootprint\tMid X\tMid Y\tRotation\tLayer\n"
        txt += '"R1"\t"RC0603"\t"R0603"\t"10.5mm"\t"-3.2mm"\t"0"\t"T"\n'
        txt += ('"C9"\t"CC0603"\t"C0603"\t"12mm"\t"1mm"\t"90"\t"T"\n' if mismatch else
                '"C1"\t"CC0603"\t"C0603"\t"12mm"\t"1mm"\t"90"\t"T"\n')
        with open(pos, "wb") as f:
            f.write(txt.encode("utf-16"))
        with open(os.path.join(fab, "netlist.net"), "w", encoding="utf-8") as f:
            f.write("[\nDESIGNATOR\nR1\n]\n[\nDESIGNATOR\nC1\n]\n")
        for fn in ("schematic.png", "report.md", "pcb.png"):
            with open(os.path.join(fab, fn), "w", encoding="utf-8") as f:
                f.write("x")
        inspect = {
            "board": {"x0": 0, "y0": 0, "x1": 1000, "y1": 800, "width_mm": 25.4, "height_mm": 20.32},
            "components": [{"ref": "R1", "rotation": 0}, {"ref": "C1", "rotation": -90.00000000000001}],
            "pads": [{"ref": "R1", "num": "1", "net": "A", "x": 100, "y": 100, "w": 30, "h": 30, "rotation": 0},
                     {"ref": "C1", "num": "1", "net": "A", "x": 300, "y": 300, "w": 30, "h": 30, "rotation": 90}],
            "vias": [{"x": 500, "y": 400, "hole": 12, "diameter": 24, "net": "A"}],
            "lines": [{"net": "A", "width": 10, "x1": 100, "y1": 100, "x2": 300, "y2": 100}],
            "pours": 0, "strings": 0,
        }
        pcb_res = {"fab_dir": fab, "files": ["gerber/Auto_demo-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png"],
                   "drc_passed": True, "drc_total": 0, "inspect": inspect}
        return fab, pcb_res

    def test_evaluate_pass_and_warn(self):
        from lceda_sim_agent import dfm
        tmp = tempfile.mkdtemp(prefix="dfm_")
        try:
            fab, pcb_res = self._fixture(tmp)
            rep = dfm.evaluate(fab, "auto_demo", pcb_res)
            by = {c["id"]: c for c in rep["checks"]}
            self.assertEqual(by["drc"]["status"], "pass")
            self.assertEqual(by["gerber"]["status"], "pass")
            self.assertEqual(by["bom"]["status"], "pass")
            self.assertEqual(by["pnp"]["status"], "pass")
            self.assertEqual(by["bom_pnp_match"]["status"], "pass")
            self.assertEqual(by["netlist"]["status"], "pass")
            self.assertEqual(by["min_trace"]["status"], "pass")
            self.assertEqual(by["via_size"]["status"], "pass")
            self.assertEqual(by["copper_edge"]["status"], "pass")
            self.assertEqual(by["rotation"]["status"], "pass")
            self.assertEqual(by["copper_pour"]["status"], "warn")
            self.assertEqual(by["mounting_holes"]["status"], "warn")
            self.assertEqual(rep["summary"]["fail"], 0)
            md = dfm.to_markdown(rep)
            self.assertIn("下单前自检报告", md)
            self.assertIn("GND 铺铜", md)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_evaluate_failures(self):
        from lceda_sim_agent import dfm
        for kw in ({"bad_gerber": True}, {"bad_bom": True}, {"mismatch": True}):
            tmp = tempfile.mkdtemp(prefix="dfm_")
            try:
                fab, pcb_res = self._fixture(tmp, **kw)
                rep = dfm.evaluate(fab, "auto_demo", pcb_res)
                self.assertGreaterEqual(rep["summary"]["fail"], 1, kw)
                self.assertTrue(rep["summary"]["blocked"])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    def test_geometry_rules(self):
        from lceda_sim_agent import dfm
        tmp = tempfile.mkdtemp(prefix="dfm_")
        try:
            fab, pcb_res = self._fixture(tmp)
            pcb_res["inspect"] = dict(pcb_res["inspect"])
            pcb_res["inspect"]["lines"] = [{"net": "A", "width": 4, "x1": 100, "y1": 100, "x2": 300, "y2": 100}]
            pcb_res["inspect"]["pads"] = [{"ref": "R1", "num": "1", "net": "A", "x": 2, "y": 100, "w": 30, "h": 30, "rotation": 0}]
            rep = dfm.evaluate(fab, "auto_demo", pcb_res)
            by = {c["id"]: c for c in rep["checks"]}
            self.assertEqual(by["min_trace"]["status"], "fail")
            self.assertEqual(by["copper_edge"]["status"], "fail")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_report_section_and_ui(self):
        from lceda_sim_agent import report as rpt
        rep = {"summary": {"pass": 3, "warn": 1, "fail": 0, "info": 1},
               "rules": {"process": "JLC 1-2 layer"},
               "checks": [{"category": "制造文件", "label": "Gerber 光绘文件", "status": "pass", "detail": "层齐全"},
                          {"category": "几何/工艺", "label": "GND 铺铜", "status": "warn", "detail": "未铺铜"}]}
        md = rpt.render({"title": "demo", "case": "auto_demo", "requirement": "demo", "items": [],
                         "base_metrics": {}, "after_metrics": {}, "optimized": False, "base_passed": True,
                         "after_passed": True, "base_constraints": [], "constraints": [], "charts": {},
                         "bom": [], "cautions": [], "verify": None, "pcb": None, "dfm": rep})
        self.assertIn("## 9. 下单前自检（DFM）", md)
        self.assertIn("GND 铺铜", md)
        js = open(os.path.join(ROOT, "web", "app.js"), encoding="utf-8").read()
        self.assertIn("dfmHTML", js)
        html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
        self.assertIn("制造包", html)

    def test_design_warnings(self):
        from lceda_sim_agent import designflow
        obj = {"name": "demo", "title": "demo", "description": "", "requirements": {},
               "cautions": [], "parts": [{"ref": "R1", "kind": "R", "value": "10k", "package": "0402"},
                                          {"ref": "U1", "kind": "custom", "value": "NE555"}],
               "nets": {"R1": {"1": "A", "2": "B"}, "U1": {"1": "A", "2": "B", "3": "C", "4": "D", "5": "E", "6": "F", "7": "G", "8": "VCC"}},
               "sources": [{"ref": "VCC", "pos": "VCC", "neg": "0", "spec": "DC 5"}],
               "analyses": ["tran"], "measures": {"m": {"analysis": "tran", "fn": "mean", "vector": "A"}},
               "constraints": ["abs(vcc_mean) > 0"], "models": {"U1": {"model": "NE555", "pins": ["1", "2", "3", "4", "5", "6", "7", "8"], "text": ".subckt NE555 1 2 3 4 5 6 7 8\nR1 1 2 1k\n.ends"}}}
        out = designflow._sanitize(obj, "demo")
        ws = out.get("design_warnings") or []
        self.assertTrue(any("0402" in w for w in ws), ws)
        self.assertTrue(any("search" in w for w in ws), ws)

    def test_budget_derating_and_placement_scripts(self):
        from lceda_sim_agent import designflow
        obj = {"name": "demo2", "title": "demo2", "description": "", "requirements": {}, "cautions": [],
               "parts": [{"ref": "R1", "kind": "R", "value": "10k", "package": "0603"},
                         {"ref": "C1", "kind": "C", "value": "100nF", "package": "0603", "rating": "10V"}],
               "nets": {"R1": {"1": "VCC", "2": "OUT"}, "C1": {"1": "VCC", "2": "GND"}},
               "sources": [{"ref": "VCC", "pos": "VCC", "neg": "0", "spec": "DC 12"}],
               "analyses": ["tran"], "measures": {"m": {"analysis": "tran", "fn": "mean", "vector": "OUT"}},
               "constraints": ["abs(vcc_mean) > 0"]}
        out = designflow._sanitize(obj, "demo2")
        ws = out.get("design_warnings") or []
        self.assertTrue(any("耐压" in w for w in ws), ws)
        self.assertEqual(out["estimate"]["supply_v"], 12.0)
        out2 = designflow._sanitize(obj, "demo2 面积不超过 2 mm²")
        self.assertTrue(any("面积" in w for w in (out2.get("design_warnings") or [])), out2.get("design_warnings"))
        js = open(os.path.join(ROOT, "src", "lceda_sim_agent", "js", "pcb_auto.js"), encoding="utf-8").read()
        for needle in ("lockedRefs", "moved_connectors", "isConnector"):
            self.assertIn(needle, js)
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "src", "lceda_sim_agent", "js", "pcb_mounting_holes.js")))
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "model_compare.py"),
                            "--config", os.path.join(ROOT, "config.models.example.json"), "--dry-run"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0)
        self.assertIn("deepseek-chat", r.stdout)

    def test_diagnose_hints(self):
        from lceda_sim_agent import designflow
        c = [{"expr": "abs(vout_mean) <= 0.001", "passed": False}]
        h = designflow._diagnose_hints({"vout_mean": -10.45, "vout_pp": 0, "gain_1k": 0}, c)
        self.assertTrue(any("饱和" in x for x in h), h)
        h2 = designflow._diagnose_hints({"vout_mean": 0.0, "vout_pp": 0, "gain_1k": 0}, c)
        self.assertTrue(any("信号链" in x for x in h2), h2)
        h3 = designflow._diagnose_hints({"vout_mean": -0.08, "vout_pp": 0.96, "gain_100": 1}, c)
        self.assertTrue(any("窗口" in x for x in h3), h3)
        c2 = [{"expr": "fc_3db >= 585 and fc_3db <= 715", "passed": False}]
        h4 = designflow._diagnose_hints({"vout_mean": 0, "vout_pp": 1, "fc_3db": 1118}, c2)
        self.assertTrue(any("Sallen-Key" in x for x in h4), h4)
        obj = {"parts": [{"ref": "U1", "kind": "opamp_dual", "value": "NE5532"},
                         {"ref": "C1", "kind": "C", "value": "100n"}],
               "nets": {"U1": {"1": "OUT", "2": "INN", "3": "INP", "8": "VCC", "4": "VEE"},
                        "C1": {"1": "A", "2": "A"}}}
        h5 = designflow._netlist_hints(obj)
        self.assertTrue(any("负反馈" in x for x in h5), h5)
        self.assertTrue(any("短路" in x for x in h5), h5)

    def test_regression_script_list(self):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "regression.py"), "--list"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0)
        self.assertIn("inv_amp_5v", r.stdout)
        self.assertIn("sk_lpf_650", r.stdout)


class TestFabPackage(unittest.TestCase):
    def test_pack_and_attach_report(self):
        import zipfile
        from lceda_sim_agent import pcb as pcbmod
        tmp = tempfile.mkdtemp(prefix="fab_")
        try:
            run_dir = os.path.join(tmp, "run")
            src = os.path.join(tmp, "src_fab")
            cases_dir = os.path.join(tmp, "cases")
            for d in (run_dir, os.path.join(src, "gerber"), os.path.join(cases_dir, "auto_demo")):
                os.makedirs(d, exist_ok=True)
            for rel, txt in (("gerber/Auto_auto_demo-Gerber.zip", "gerber-bytes"),
                             ("BOM.xlsx", "bom"), ("positions.csv", "ref,x,y\nR1,1,2\n"), ("pcb.png", "png")):
                with open(os.path.join(src, rel), "w", encoding="utf-8") as f:
                    f.write(txt)
            with open(os.path.join(cases_dir, "auto_demo", "netlist.net"), "w", encoding="utf-8") as f:
                f.write("netlist")
            os.makedirs(os.path.join(run_dir, "assets"), exist_ok=True)
            with open(os.path.join(run_dir, "assets", "schematic.png"), "wb") as f:
                f.write(b"png")
            with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8") as f:
                f.write("# draft\n")
            res = {"fab_dir": src, "files": ["gerber/Auto_auto_demo-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png"],
                   "board": {"width_mm": 20.0, "height_mm": 16.5}, "components": 8, "autoroute": "ok",
                   "route_ms": 1200, "writeback": "saved", "drc_passed": True, "drc_total": 0,
                   "stages": {"route": {"autoroute": "ok", "drc_total": 0}}, "seconds": 30.0, "passed": True}
            packed = pcbmod.pack_fab(run_dir, "auto_demo", res, cases_dir=cases_dir,
                                     report_md=os.path.join(run_dir, "report.md"),
                                     schematic_png=os.path.join(run_dir, "assets", "schematic.png"),
                                     log=lambda *a, **k: None)
            fab_dir = packed["fab_dir"]
            self.assertEqual(fab_dir, os.path.join(run_dir, "fab"))
            rels = {m["rel"] for m in packed["fab_manifest"]}
            self.assertTrue({"gerber/Auto_auto_demo-Gerber.zip", "BOM.xlsx", "positions.csv", "pcb.png",
                             "netlist.net", "schematic.png", "report.md", "制造说明.txt"} <= rels)
            self.assertTrue(os.path.isfile(packed["fab_zip"]))
            # final report is attached after _build_report and the zip is rebuilt
            with open(os.path.join(run_dir, "report.md"), "w", encoding="utf-8") as f:
                f.write("# final report\n")
            final = pcbmod.attach_fab_report(run_dir, "auto_demo", packed, os.path.join(run_dir, "report.md"),
                                             log=lambda *a, **k: None)
            with zipfile.ZipFile(final["fab_zip"]) as z:
                names = set(z.namelist())
                self.assertIn("gerber/Auto_auto_demo-Gerber.zip", names)
                self.assertIn("netlist.net", names)
                self.assertIn("制造说明.txt", names)
                self.assertEqual(z.read("report.md").decode("utf-8").replace("\r\n", "\n"), "# final report\n")
            with open(os.path.join(fab_dir, "report.md"), encoding="utf-8") as f:
                self.assertEqual(f.read().replace("\r\n", "\n"), "# final report\n")
            # report section 8 renders the manifest table
            md = rpt.render({"title": "demo", "case": "auto_demo", "requirement": "demo", "topology": "",
                             "items": [], "base_metrics": {"gain": 2.0}, "after_metrics": {"gain": 2.0},
                             "optimized": False, "base_passed": True, "after_passed": True,
                             "base_constraints": [], "constraints": [], "charts": {}, "bom": [], "cautions": [],
                             "verify": None, "pcb": dict(final, board_png="assets/pcb.png")})
            self.assertIn("PCB 与制造文件", md)
            self.assertIn("BOM.xlsx", md)
            self.assertIn("Gerber 光绘压缩包", md)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestTemplateCache(unittest.TestCase):
    def test_tokens_and_numbers(self):
        from lceda_sim_agent import template_cache as tc
        t = tc._tokens("用 NE5532 设计一个反相一阶有源低通滤波器，增益 2 倍，截止频率 1kHz")
        self.assertIn("ne5532", t)
        self.assertIn("反相", t)
        self.assertIn("1", t)
        self.assertEqual(tc._numbers("增益 2 倍，12V，0.5V 峰值，50mV"), ["0.5", "12", "2", "50"])

    def test_save_match_seed_and_reuse(self):
        from lceda_sim_agent import template_cache as tc, designflow
        from lceda_sim_agent.simrun import run_sim_case
        import tempfile
        old_dir = tc.CACHE_DIR
        tmp_cache = tempfile.mkdtemp(prefix="lceda_tpl_cache_")
        cases = tempfile.mkdtemp(prefix="lceda_tpl_cases_")
        runs = tempfile.mkdtemp(prefix="lceda_tpl_runs_")
        tc.CACHE_DIR = tmp_cache
        try:
            req = "设计一个 RC 低通，R=10k，C=15.9nF，截止约 1kHz，AC 1V"
            case = "auto_rc_lpf"
            os.makedirs(os.path.join(cases, case), exist_ok=True)
            parts = [{"ref": "R1", "kind": "R", "value": "10k", "lcsc": "C1", "mpn": "10k", "footprint": "R0603"},
                     {"ref": "C1", "kind": "C", "value": "15.9nF", "lcsc": "C2", "mpn": "15.9nF", "footprint": "C0603"}]
            nets = {"R1": {"1": "IN", "2": "OUT"}, "C1": {"1": "OUT", "2": "GND"}}
            with open(os.path.join(cases, case, "netlist.net"), "w", encoding="utf-8", newline="\n") as f:
                f.write(designflow.synthetic_netlist(parts, nets))
            spec = {"case": case, "analyses": ["ac"], "measures": {"db_1k": {"analysis": "ac", "vector": "OUT", "fn": "db_at", "freq": 1000}},
                    "constraints": ["db_1k >= -3.3 and db_1k <= -2.8"],
                    "sources": [{"ref": "VIN", "pos": "IN", "neg": "0", "spec": "DC 0 AC 1"}]}
            dump = json.dumps(spec, ensure_ascii=False)
            open(os.path.join(cases, case, "spec.json"), "w", encoding="utf-8").write(dump)
            open(os.path.join(cases, case, "case.json"), "w", encoding="utf-8").write(json.dumps({"id": case, "parts": parts, "nets": nets}))
            res = run_sim_case(case, cases, runs, spec_name=os.path.join(cases, case, "spec.json"), tag="t0")
            self.assertTrue(res["passed"], res.get("constraints"))
            state = {"case": case, "title": "RC 低通 1kHz", "requirement": req, "model": "test",
                     "design": {"name": "rc_lpf", "title": "RC 低通 1kHz", "description": "RC 低通",
                                "cautions": ["c1"], "requirements": {"fc": "1kHz"}, "parts": parts,
                                "nets": nets, "sources": spec["sources"], "measures": spec["measures"],
                                "constraints": spec["constraints"]}}
            tpl = tc.save_from_state(state, cases)
            self.assertTrue(tpl and tpl["id"].startswith("tpl_"))
            self.assertEqual([x["id"] for x in tc.list_templates()], [tpl["id"]])
            # same requirement -> high score, same targets, seed strips lcsc, reuse runs cached case
            tpl2, sc = tc.match(req)
            self.assertIsNotNone(tpl2)
            self.assertGreaterEqual(sc, 0.9)
            self.assertTrue(tc.same_targets(req, tpl2))
            self.assertFalse(tc.same_targets("RC 低通，R=10k，C=15.9nF，截止约 2kHz", tpl2))
            seed = tc.seed_design(tpl2)
            self.assertTrue(all("lcsc" not in p for p in seed["parts"]))
            self.assertIn("sources", seed)
            d = tc.reuse(tpl2, cases, runs)
            self.assertIsNotNone(d)
            self.assertTrue(d["reused"])
            self.assertEqual(d["case"], case)
            # unrelated requirement -> no match
            other, sc2 = tc.match("用 NE5532 设计一个单电源 5V 供电的反相放大器，增益 -4，输出偏置 2.5V")
            self.assertIsNone(other)
            # upsert does not duplicate
            tc.save_from_state(state, cases)
            self.assertEqual(len(tc.list_templates()), 1)
        finally:
            tc.CACHE_DIR = old_dir


if __name__ == "__main__":
    unittest.main(verbosity=2)
