# -*- coding: utf-8 -*-
"""Tests for the requirement clarification chain (reqlab + /api/clarify)."""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import reqlab  # noqa: E402


def _proposal(title="交通灯控制模块", refined="5V 供电，NE555 提供 1Hz 时钟，CD4017 十进制计数分配驱动红黄绿 LED，红灯 3 拍、黄灯 1 拍、绿灯 2 拍，LED 串 330Ω 限流电阻", **over):
    p = {
        "title": title,
        "clarity": "vague",
        "summary": "单方向三灯交通灯演示模块（默认方案）",
        "spec": {
            "function": "红、黄、绿三灯按固定节拍循环点亮",
            "supply": "单电源 +5V",
            "topology": "NE555 多谐振荡器 + CD4017 十进制计数器 + 限流电阻驱动 LED",
            "key_parameters": [
                {"name": "供电", "value": "5", "unit": "V", "rationale": "常用逻辑供电"},
                {"name": "时钟频率", "value": "1", "unit": "Hz", "rationale": "每秒切换一拍"},
                {"name": "红灯时长", "value": "3", "unit": "s", "rationale": "默认简化配比"},
            ],
            "interfaces": "2P 电源端子，3 颗 5mm LED（红/黄/绿）",
            "assumptions": ["单方向三灯", "夜间闪烁模式暂不实现"],
            "out_of_scope": ["双方向十字路口", "MCU 固件"],
        },
        "questions": [
            {"id": "q1", "question": "是否需要双方向（十字路口）？", "options": ["先做单方向演示", "需要双方向"], "default": "先做单方向演示"},
        ],
        "refined_requirement": refined,
    }
    p.update(over)
    return p


class TestNormalize(unittest.TestCase):
    def test_normalize_messy_proposal(self):
        raw = {
            "title": "RC 低通",
            "clarity": "weird",
            "spec": {
                "function": "滤除高频",
                "supply": "±12V",
                "topology": "NE5532 Sallen-Key",
                "key_parameters": {"截止频率": "1kHz", "通带增益": "1"},
                "assumptions": "电源 ±12V；室温",
                "out_of_scope": "不含 PCB 外壳",
            },
            "questions": [
                "截止频率按 1kHz 可以吗？",
                {"question": "输出负载？", "options": [{"label": "10kΩ"}, "100kΩ", "1MΩ"], "default": "不存在"},
                {"question": "第3问", "options": ["A", "B"]},
                {"question": "第4问应被截断", "options": ["X"]},
            ],
            "refined_requirement": "",
        }
        p = reqlab.normalize_proposal(raw, "我想要一个低通滤波器")
        self.assertEqual(p["title"], "RC 低通")
        self.assertEqual(p["clarity"], "vague")
        self.assertEqual(len(p["spec"]["key_parameters"]), 2)
        self.assertEqual(p["spec"]["key_parameters"][0]["name"], "截止频率")
        self.assertEqual(p["spec"]["key_parameters"][0]["value"], "1kHz")
        self.assertEqual(len(p["questions"]), 3)
        self.assertEqual(p["questions"][0]["options"], [])
        self.assertEqual(p["questions"][1]["default"], "10kΩ")
        self.assertEqual([q["id"] for q in p["questions"]], ["q1", "q2", "q3"])
        self.assertIn("我想要一个低通滤波器", p["refined_requirement"])
        self.assertIn("截止频率=1kHz", p["refined_requirement"])
        self.assertTrue(p["spec"]["assumptions"])

    def test_normalize_rejects_non_dict(self):
        with self.assertRaises(ValueError):
            reqlab.normalize_proposal(["not", "dict"], "x")


class TestSessions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="reqlab_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_revise_accept(self):
        p1, p2 = _proposal(), _proposal(title="交通灯（双方向修改版）", refined="双方向 5V 交通灯，红灯 30s，绿灯 25s，黄灯 5s")
        with mock.patch.object(reqlab, "propose_spec", side_effect=[p1, p2]) as m:
            s1 = reqlab.start_or_revise("我想要一个交通灯模块", runs_dir=self.tmp)
            cid = s1["clarify_id"]
            self.assertTrue(cid.startswith("clarify_"))
            self.assertEqual(s1["round"], 1)
            self.assertEqual(s1["status"], "proposed")
            self.assertEqual(s1["proposal"]["title"], "交通灯控制模块")
            self.assertTrue(os.path.isfile(reqlab._session_path(cid, self.tmp)))
            # no feedback => return existing session without calling LLM
            s_same = reqlab.start_or_revise(clarify_id=cid, runs_dir=self.tmp)
            self.assertEqual(s_same["round"], 1)
            self.assertEqual(m.call_count, 1)
            # feedback => revision
            s2 = reqlab.start_or_revise(feedback="要双方向，30/25/5 秒", clarify_id=cid, runs_dir=self.tmp)
            self.assertEqual(s2["round"], 2)
            self.assertEqual(s2["proposal"]["title"], "交通灯（双方向修改版）")
            self.assertEqual(len(s2["history"]), 2)
            self.assertEqual(m.call_count, 2)
            self.assertEqual(m.call_args.kwargs["previous"]["title"], "交通灯控制模块")
            # accept
            acc = reqlab.mark_accepted(cid, s2["proposal"]["refined_requirement"], self.tmp)
            self.assertEqual(acc["status"], "accepted")
            again = reqlab.load_session(cid, self.tmp)
            self.assertEqual(again["status"], "accepted")
            self.assertEqual(again["final_requirement"], p2["refined_requirement"])

    def test_bad_id_and_empty(self):
        with self.assertRaises(ValueError):
            reqlab.load_session("../evil", self.tmp)
        with self.assertRaises(ValueError):
            reqlab.start_or_revise("", runs_dir=self.tmp)
        with self.assertRaises(FileNotFoundError):
            reqlab.load_session("clarify_20990101_000000", self.tmp)

    def test_markdown(self):
        md = reqlab.proposal_to_markdown(_proposal())
        for needle in ("交通灯控制模块", "关键参数", "默认假设", "本次不包含", "确认后的完整需求", "NE555"):
            self.assertIn(needle, md)


class TestClarifyAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="reqlab_api_")
        spec = importlib.util.spec_from_file_location("lceda_web_server_reqlab", os.path.join(ROOT, "web", "server.py"))
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)
        cls.orig_runs = cls.mod.RUNS_DIR
        cls.mod.RUNS_DIR = cls.tmp
        from http.server import ThreadingHTTPServer
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 8798), cls.mod.Handler)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.4)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.mod.RUNS_DIR = cls.orig_runs
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _req(self, path, body=None):
        url = "http://127.0.0.1:8798" + path
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")

    def test_clarify_roundtrip(self):
        p1, p2 = _proposal(), _proposal(title="交通灯 v2")
        with mock.patch.object(reqlab, "propose_spec", side_effect=[p1, p2]):
            code, d = self._req("/api/clarify", {"requirement": "我想要一个交通灯模块"})
            self.assertEqual(code, 200)
            self.assertEqual(d["status"], "proposed")
            cid = d["clarify_id"]
            self.assertIn("NE555", d["proposal"]["refined_requirement"])
            self.assertTrue(os.path.isfile(os.path.join(self.tmp, "clarify", cid + ".json")))
            # GET session
            code, g = self._req("/api/clarify/" + cid)
            self.assertEqual(code, 200)
            self.assertEqual(g["clarify_id"], cid)
            # revise
            code, d2 = self._req("/api/clarify", {"clarify_id": cid, "feedback": "改成双方向"})
            self.assertEqual(code, 200)
            self.assertEqual(d2["round"], 2)
            self.assertEqual(d2["proposal"]["title"], "交通灯 v2")
            # mark accepted via /api/run is tested at unit level; simulate directly
            reqlab.mark_accepted(cid, d2["proposal"]["refined_requirement"], self.tmp)
            code, g2 = self._req("/api/clarify/" + cid)
            self.assertEqual(g2["status"], "accepted")

    def test_clarify_errors(self):
        code, d = self._req("/api/clarify", {"requirement": ""})
        self.assertEqual(code, 400)
        self.assertIn("error", d)
        code, d = self._req("/api/clarify/../bad")
        self.assertIn(code, (400, 404))


if __name__ == "__main__":
    unittest.main()