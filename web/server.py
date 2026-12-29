# -*- coding: utf-8 -*-
"""Local web server for the lceda-sim-agent requirement -> report -> PCB agent.

Pure standard library (http.server).  Start:
    python web/server.py --open          (or double-click web/start.bat)
then open http://127.0.0.1:8765

API:
    GET  /                      -> web/index.html
    GET  /api/bootstrap         -> templates, LLM availability, examples, recent runs
    POST /api/clarify           -> {requirement} or {clarify_id, feedback} clarify vague requirement into a concrete spec
    GET  /api/clarify/<id>      -> saved clarification session
    POST /api/run               -> {requirement, case?, clarify_id?} start a run (background thread)
    GET  /api/run/<run_id>      -> state + rendered report HTML + downloads
    POST /api/approve           -> {run_id, approve} confirm the report -> write-back/verify/PCB
    GET  /api/asset/<run_id>/<path>  -> files under runs/agent/<run_id>/ (charts, schematic, pcb png)
    GET  /api/file?path=<rel>   -> download a file under the repo root (fab zip, BOM, ...)
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import __version__  # noqa: E402
from lceda_sim_agent import agentflow as af
from lceda_sim_agent import template_cache  # noqa: E402
from lceda_sim_agent import pcb as pcbmod  # noqa: E402
from lceda_sim_agent import report as rpt  # noqa: E402
from lceda_sim_agent import reqspec  # noqa: E402
from lceda_sim_agent import reqlab  # noqa: E402

CASES_DIR = os.path.join(ROOT, "cases")
RUNS_DIR = os.path.join(ROOT, "runs")
WEB_DIR = os.path.join(ROOT, "web")

_BUSY = set()
_LOCK = threading.Lock()

EXAMPLES = [
    "我想要一个交通灯模块",
    "用 NE5532 做一个两级同相放大电路，总增益 4 倍，±12V 供电，带宽至少 200kHz，输入 1V 峰值时输出 ±4V 峰值不失真，直流失调小于 50mV，输出接 47Ω 隔离电阻和 10kΩ 负载",
    "用 NE5532 设计一个二阶带通滤波器，中心频率 20kHz，Q=10，中心增益 1.0，±12V 供电",
    "用 NE5532 设计一个 Sallen-Key 二阶低通滤波器，−3dB 截止频率约 650Hz，通带增益 1.0，±12V 供电",
    "用 NE5532 设计一个反相一阶有源低通滤波器：通带（100Hz）增益 2 倍，-3dB 截止频率 1kHz，±12V 供电；输入 0.5V 峰值 1kHz 正弦时输出不削顶，直流失调小于 50mV",
    "用 NE5532 设计一个单电源 5V 供电的反相放大器：输入 0.2V 峰值 1kHz 正弦，输出增益 -4（幅度 4），输出静态工作点 2.5V，输出不削顶，带宽至少 50kHz，输出平均值与 2.5V 的偏差小于 0.15V",
]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def bootstrap():
    prov = reqspec.available_provider()
    tpls = template_cache.list_templates()
    return {
        "version": __version__,
        "llm": {"available": bool(prov), "provider": prov["provider"] if prov else None,
                "model": prov["model"] if prov else None},
        "templates": tpls,          # accepted designs in the template cache (free design is the default)
        "examples": EXAMPLES,
        "runs": af.list_agent_runs(RUNS_DIR, 200),
    }


def run_view(run_id: str):
    try:
        st = af.status_agent(run_id, RUNS_DIR)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    run_dir = os.path.join(RUNS_DIR, "agent", run_id)
    md_path = os.path.join(run_dir, "report.md")
    report_html = ""
    if os.path.isfile(md_path):
        with open(md_path, encoding="utf-8") as f:
            md = f.read()
        report_html = rpt.md_to_html(md, asset_prefix=f"/api/asset/{run_id}/")
    info = _read_json(os.path.join(run_dir, "report_info.json"))
    downloads = []
    if os.path.isfile(md_path):
        downloads.append({"label": "报告 Markdown", "url": f"/api/asset/{run_id}/report.md"})
    if os.path.isfile(os.path.join(run_dir, "assets", "schematic.png")):
        downloads.append({"label": "原理图 PNG", "url": f"/api/asset/{run_id}/assets/schematic.png"})
    pcb = st.get("pcb") or {}
    if pcb and not pcb.get("skipped"):
        fab_dir = pcb.get("fab_dir") or os.path.join(CASES_DIR, st.get("case") or "", "fab")
        case_fab = os.path.join(CASES_DIR, st.get("case") or "", "fab")

        def _fab(rel):
            for base in (fab_dir, case_fab):
                p = os.path.join(base, rel.replace("/", os.sep))
                if os.path.isfile(p):
                    return p
            return None

        def _dl(label, p):
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            downloads.append({"label": label, "url": "/api/file?path=" + urllib.parse.quote(rel)})

        if pcb.get("fab_zip") and os.path.isfile(pcb["fab_zip"]):
            _dl("制造包 zip（全部打板文件）", pcb["fab_zip"])
        for rel in (pcb.get("files") or []):
            base = os.path.basename(rel)
            if base.endswith("-Gerber.zip"):
                p = _fab(rel)
                if p:
                    _dl("Gerber 光绘 zip", p)
            elif base == "BOM.xlsx":
                p = _fab(rel)
                if p:
                    _dl("BOM (xlsx)", p)
            elif base == "positions.csv":
                p = _fab(rel)
                if p:
                    _dl("贴片坐标 (CSV)", p)
            elif base == "3D.step":
                p = _fab(rel)
                if p:
                    _dl("3D STEP", p)
            elif base == "pcb.png":
                downloads.append({"label": "PCB 板图", "url": f"/api/asset/{run_id}/assets/pcb.png"})
        p = _fab("netlist.net")
        if p:
            _dl("网表 net", p)
    return {"state": st, "report_html": report_html, "report_info": info, "downloads": downloads}


def pcb_job_view(jid: str):
    d = os.path.join(RUNS_DIR, "pcb", jid)
    p = os.path.join(d, "pcb.json")
    if not os.path.isfile(p):
        return {"job_id": jid, "status": "running"}
    res = _read_json(p) or {}
    status = "done" if res.get("passed") else ("failed" if res.get("error") else "blocked")
    fp = res.get("footprint") or {}
    out = {"job_id": jid, "status": status, "name": res.get("name"), "title": res.get("title"),
           "project": res.get("project"), "board": res.get("board"), "drc_passed": res.get("drc_passed"),
           "footprint_blocked": bool(res.get("footprint_blocked")),
           "footprint": {"assigned": fp.get("assigned") or [], "kept": fp.get("kept"),
                         "unresolved": fp.get("unresolved") or [], "failed": fp.get("failed") or [],
                         "error": fp.get("error")},
           "drc_total": ((res.get("stages") or {}).get("route") or {}).get("drc_total"),
           "drc_violations": (((res.get("stages") or {}).get("route") or {}).get("drc_violations") or [])[:10],
           "writeback": ((res.get("stages") or {}).get("route") or {}).get("writeback"),
           "layout": ((res.get("stages") or {}).get("auto") or {}).get("layout"),
           "layout_ms": ((res.get("stages") or {}).get("auto") or {}).get("layout_ms"),
           "components": ((res.get("stages") or {}).get("auto") or {}).get("count"),
           "route_ms": ((res.get("stages") or {}).get("route") or {}).get("route_ms"),
           "seconds": res.get("seconds"), "error": res.get("error"), "files": res.get("files") or []}
    if os.path.isfile(os.path.join(d, "pcb.png")):
        out["png_url"] = f"/api/pcbasset/{jid}/pcb.png"
    if res.get("fab_zip") and os.path.isfile(res["fab_zip"]):
        rel = os.path.relpath(res["fab_zip"], ROOT).replace("\\", "/")
        out["zip_url"] = "/api/file?path=" + urllib.parse.quote(rel)
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "LcedaSimAgent/" + __version__

    def log_message(self, fmt, *args):  # keep the console quiet
        return

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _file(self, path, download=False):
        if not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as f:
            data = f.read()
        extra = {}
        if download:
            fn = os.path.basename(path)
            extra["Content-Disposition"] = "attachment; filename*=UTF-8''" + urllib.parse.quote(fn)
        return self._send(200, data, ctype, extra)

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return {}

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path, qs = u.path, urllib.parse.parse_qs(u.query)
        try:
            if path in ("/", "/index.html"):
                return self._file(os.path.join(WEB_DIR, "index.html"))
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                fp = os.path.abspath(os.path.join(WEB_DIR, rel))
                if not fp.startswith(os.path.abspath(WEB_DIR) + os.sep):
                    return self._send(403, {"error": "forbidden"})
                return self._file(fp)
            if path == "/api/bootstrap":
                return self._send(200, bootstrap())
            if path.startswith("/api/clarify/"):
                cid = path.split("/")[-1]
                try:
                    return self._send(200, reqlab.load_session(cid, RUNS_DIR))
                except FileNotFoundError:
                    return self._send(404, {"error": "clarify session not found"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if path == "/api/runs":
                return self._send(200, {"runs": af.list_agent_runs(RUNS_DIR, 20)})
            if path.startswith("/api/run/"):
                rid = path.split("/")[-1]
                return self._send(200, run_view(rid))
            if path.startswith("/api/asset/"):
                parts = path.split("/")
                rid = parts[3] if len(parts) > 3 else ""
                rel = "/".join(parts[4:])
                base = os.path.abspath(os.path.join(RUNS_DIR, "agent", rid))
                fp = os.path.abspath(os.path.join(base, rel))
                if not fp.startswith(base + os.sep) or not os.path.isfile(fp):
                    return self._send(404, {"error": "not found"})
                dl = os.path.splitext(fp)[1].lower() not in (".png", ".svg", ".jpg", ".md", ".html")
                return self._file(fp, download=dl)
            if path.startswith("/api/pcbasset/"):
                parts = path.split("/")
                jid = parts[3] if len(parts) > 3 else ""
                rel = "/".join(parts[4:])
                base = os.path.abspath(os.path.join(RUNS_DIR, "pcb", jid))
                fp = os.path.abspath(os.path.join(base, rel))
                if not fp.startswith(base + os.sep) or not os.path.isfile(fp):
                    return self._send(404, {"error": "not found"})
                return self._file(fp)
            if path.startswith("/api/pcb/"):
                jid = path.split("/")[-1]
                return self._send(200, pcb_job_view(jid))
            if path == "/api/file":
                rel = (qs.get("path") or [""])[0]
                fp = os.path.abspath(os.path.join(ROOT, rel))
                if not fp.startswith(os.path.abspath(ROOT) + os.sep) or not os.path.isfile(fp):
                    return self._send(404, {"error": "not found"})
                return self._file(fp, download=True)
            return self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        body = self._body()
        try:
            if path == "/api/clarify":
                req = (body.get("requirement") or "").strip()
                cid = (body.get("clarify_id") or "").strip() or None
                feedback = body.get("feedback") or ""
                if not cid and not req:
                    return self._send(400, {"error": "requirement is empty"})
                try:
                    sess = reqlab.start_or_revise(req, feedback=feedback, clarify_id=cid, runs_dir=RUNS_DIR)
                    return self._send(200, sess)
                except FileNotFoundError:
                    return self._send(404, {"error": "clarify session not found"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                except Exception as e:  # noqa: BLE001
                    return self._send(502, {"error": f"{type(e).__name__}: {e}"})
            if path == "/api/run":
                text = (body.get("requirement") or "").strip()
                if not text:
                    return self._send(400, {"error": "requirement is empty"})
                clarify_id = (body.get("clarify_id") or "").strip() or None
                if clarify_id:
                    reqlab.mark_accepted(clarify_id, text, RUNS_DIR)
                case_hint = body.get("case") or None
                design_mode = body.get("design") or "auto"
                if body.get("force_design") or case_hint == "__design__":
                    design_mode = "force"
                    case_hint = None
                elif case_hint and case_hint in reqspec.TEMPLATES:
                    design_mode = "off"          # legacy API callers explicitly selecting a built-in template
                elif case_hint and case_hint not in reqspec.TEMPLATES:
                    case_hint = None
                with _LOCK:
                    rid = "agent_" + time.strftime("%Y%m%d_%H%M%S")
                    n = 1
                    while rid in _BUSY or os.path.isdir(os.path.join(RUNS_DIR, "agent", rid)):
                        n += 1
                        rid = "agent_" + time.strftime("%Y%m%d_%H%M%S") + f"_{n}"
                    _BUSY.add(rid)

                def worker():
                    try:
                        af.run_agent(text, CASES_DIR, RUNS_DIR, case_hint=case_hint, use_llm=True,
                                     log=lambda *a, **k: None, run_id=rid, design=design_mode)
                    finally:
                        with _LOCK:
                            _BUSY.discard(rid)

                threading.Thread(target=worker, daemon=True).start()
                return self._send(200, {"run_id": rid})
            if path == "/api/approve":
                rid = str(body.get("run_id") or "")
                approve = bool(body.get("approve", True))
                if not rid or not os.path.isfile(os.path.join(RUNS_DIR, "agent", rid, "state.json")):
                    return self._send(404, {"error": "run not found"})
                with _LOCK:
                    if rid in _BUSY:
                        return self._send(409, {"error": "run is busy"})
                    _BUSY.add(rid)

                def worker2():
                    try:
                        af.resume_agent(rid, CASES_DIR, RUNS_DIR, approve=approve, log=lambda *a, **k: None)
                    finally:
                        with _LOCK:
                            _BUSY.discard(rid)

                threading.Thread(target=worker2, daemon=True).start()
                return self._send(200, {"ok": True, "run_id": rid})
            if path == "/api/pcb":
                project = (body.get("project") or "").strip()
                if not project:
                    return self._send(400, {"error": "project is empty"})
                with _LOCK:
                    jid = "pcb_" + time.strftime("%Y%m%d_%H%M%S")
                    n = 1
                    while jid in _BUSY or os.path.isdir(os.path.join(RUNS_DIR, "pcb", jid)):
                        n += 1
                        jid = "pcb_" + time.strftime("%Y%m%d_%H%M%S") + f"_{n}"
                    _BUSY.add(jid)

                fp_map = body.get("footprint_map") or {}
                if isinstance(fp_map, str):
                    parsed = {}
                    for part in fp_map.replace("，", ",").replace("；", ",").replace(";", ",").split(","):
                        if "=" in part:
                            k, v = part.split("=", 1)
                            if k.strip() and v.strip():
                                parsed[k.strip()] = v.strip()
                    fp_map = parsed

                def worker_pcb():
                    try:
                        pcbmod.pcb_from_project(project, out_dir=os.path.join(RUNS_DIR, "pcb", jid),
                                                width_mm=body.get("width_mm") or None,
                                                height_mm=body.get("height_mm") or None,
                                                spread=float(body.get("spread") or 1.35),
                                                auto_footprint=bool(body.get("auto_footprint", True)),
                                                footprint_map=(fp_map or None),
                                                log=lambda *a, **k: None)
                    finally:
                        with _LOCK:
                            _BUSY.discard(jid)

                threading.Thread(target=worker_pcb, daemon=True).start()
                return self._send(200, {"job_id": jid})
            return self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})


def main():
    ap = argparse.ArgumentParser(description="lceda-sim-agent web UI")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open the browser automatically")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    url = f"http://{args.host}:{args.port}/"
    print(f"lceda-sim-agent web UI: {url}  (Ctrl+C to stop)")
    if args.open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
