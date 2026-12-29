# -*- coding: utf-8 -*-
"""Streamable-HTTP bridge for mcp_server.py (for clients that do not support stdio, e.g. 豆包).

Doubao's custom connector UI asks for: 服务器名称 / 传输类型 HTTP / 服务器 URL / 自定义 Headers.
It speaks MCP over Streamable HTTP (POST JSON-RPC to /mcp).  This script exposes the lceda
tools (mcp_server.py) plus, when present, the KiCad studio MCP tools on http://127.0.0.1:8766/mcp
(local only; /mcp/lceda and /mcp/kicad restrict to one server).  No wildcard CORS header is sent
and tools/call is serialized per server module (see CALL_LOCKS).

Usage:
  E:/python/python.exe scripts/mcp_http.py --port 8766
  # 豆包：插件·技能 → 连接器 → 新建自定义连接器
  #   服务器名称: lceda-sim-agent
  #   传输类型:   HTTP
  #   服务器 URL: http://127.0.0.1:8766/mcp
  #   自定义 Headers: 留空
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src"))

import mcp_server  # noqa: E402

# --- optional KiCad studio MCP (multism新工作室) merged into the same HTTP endpoint ---
STUDIO_ROOT = os.path.join(os.path.dirname(ROOT), "multism新工作室")
STUDIO_PY = os.path.join(STUDIO_ROOT, "mcp_server.py")
studio = None
if os.path.isfile(STUDIO_PY):
    try:
        os.environ.setdefault("MULTISM_STUDIO_ROOT", STUDIO_ROOT)
        import importlib.util
        _spec = importlib.util.spec_from_file_location("multism_mcp_server", STUDIO_PY)
        studio = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(studio)
    except Exception as _e:  # noqa: BLE001
        studio = None
        print(f"[mcp_http] studio MCP not loaded: {_e}", flush=True)

SERVERS = {"lceda": mcp_server}
if studio is not None:
    SERVERS["kicad"] = studio
TOOL_OWNER = {}
for _srv_name, _mod in SERVERS.items():
    for _t in getattr(_mod, "TOOLS", []):
        _n = _t.get("name")
        if _n and _n not in TOOL_OWNER:
            TOOL_OWNER[_n] = _srv_name

# Hardening (2026-12-29): one in-flight tools/call per server module.  The LCEDA desktop
# session is a single shared GUI instance, so concurrent heavy calls (pcb_project / sim_*)
# from a client that parallelises tool calls would collide; queue them instead.
CALL_LOCKS = {name: threading.Lock() for name in SERVERS}


def _servers_for_path(path: str):
    p = path.split("?")[0].rstrip("/")
    if p == "/mcp/kicad":
        return ["kicad"] if "kicad" in SERVERS else []
    if p == "/mcp/lceda":
        return ["lceda"]
    return list(SERVERS.keys())


def _tools_for(names):
    out = []
    seen = set()
    for n in names:
        for t in getattr(SERVERS[n], "TOOLS", []):
            nm = t.get("name")
            if nm and nm not in seen:
                seen.add(nm)
                out.append(t)
    return out


def _log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(os.path.join(ROOT, "runs", "mcp_http.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001
        pass


class Handler(BaseHTTPRequestHandler):
    server_version = "LcedaSimAgentMCP/" + mcp_server.VERSION

    def log_message(self, fmt, *args):  # keep console quiet; we log summaries ourselves
        return

    def _send(self, code: int, body: bytes | str | dict = b"", ctype: str = "application/json; charset=utf-8",
              extra: dict | None = None) -> None:
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # NOTE: no Access-Control-Allow-Origin here on purpose.  The bridge is a local-only
        # (127.0.0.1) MCP endpoint for desktop connectors; a wildcard CORS header would let any
        # web page the user visits POST JSON-RPC to it.  Native HTTP clients don't need CORS.
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except Exception:  # noqa: BLE001
                pass

    def do_OPTIONS(self):  # noqa: N802
        self._send(204, b"")

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/", "/health"):
            return self._send(200, {
                "ok": True, "name": "wishboard-mcp-bridge", "version": mcp_server.VERSION,
                "transport": "streamable-http", "endpoint": "/mcp",
                "servers": {n: {"tools": len(getattr(m, "TOOLS", [])), "version": getattr(m, "VERSION", None) or "1.6.0"}
                            for n, m in SERVERS.items()},
                "tools": len(_tools_for(list(SERVERS.keys()))),
                "endpoints": ["/mcp", "/mcp/lceda", "/mcp/kicad"],
            })
        if path in ("/mcp", "/mcp/", "/mcp/lceda", "/mcp/kicad"):
            # Streamable HTTP: GET is optional (server-initiated SSE). We do not push; 405 is allowed.
            return self._send(405, {"error": "SSE stream not offered; POST JSON-RPC to /mcp"})
        return self._send(404, {"error": "not found"})

    def do_DELETE(self):  # noqa: N802
        return self._send(204, b"")

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path.rstrip("/") not in ("/mcp", "/mcp/lceda", "/mcp/kicad"):
            return self._send(404, {"error": "not found"})
        active = _servers_for_path(path)
        if not active:
            return self._send(404, {"error": "server not available"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n).decode("utf-8") if n else "{}"
            msg = json.loads(raw)
        except Exception as e:  # noqa: BLE001
            return self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"parse error: {e}"}})
        batch = isinstance(msg, list)
        msgs = msg if batch else [msg]
        out = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            method = m.get("method")
            params = m.get("params") or {}
            try:
                if method == "initialize":
                    _log(f"initialize servers={','.join(active)}")
                    resp = {"jsonrpc": "2.0", "id": m.get("id"), "result": {
                        "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "wishboard-mcp-bridge", "version": mcp_server.VERSION},
                        "instructions": "愿成板（WishBoard）EDA Agent + KiCad Studio MCP：lceda 工具负责立创EDA 设计/仿真/PCB/DFM，kicad/studio 工具负责 KiCad 原理图/ERC/网表/仿真/项目流程。",
                    }}
                elif method == "tools/list":
                    _log(f"tools/list servers={','.join(active)}")
                    resp = {"jsonrpc": "2.0", "id": m.get("id"), "result": {"tools": _tools_for(active)}}
                elif method == "tools/call":
                    name = params.get("name")
                    owner = TOOL_OWNER.get(name)
                    if owner not in active:
                        raise RuntimeError(f"tool {name!r} not available on this endpoint ({','.join(active)})")
                    _log(f"tools/call [{owner}] {name} args={json.dumps(params.get('arguments') or {}, ensure_ascii=False)[:200]}")
                    t_in = time.time()
                    with CALL_LOCKS[owner]:
                        waited = time.time() - t_in
                        resp = SERVERS[owner].handle(m)
                        took = time.time() - t_in - waited
                    if waited > 1.0 or took > 5.0:
                        _log(f"tools/call [{owner}] {name} done: took={took:.1f}s queued={waited:.1f}s")
                elif method in ("notifications/initialized", "initialized"):
                    resp = None
                elif method == "ping":
                    resp = {"jsonrpc": "2.0", "id": m.get("id"), "result": {}}
                elif method in ("resources/list", "prompts/list"):
                    key = method.split("/")[0]
                    resp = {"jsonrpc": "2.0", "id": m.get("id"), "result": {key: []}}
                else:
                    resp = mcp_server.handle(m) if active == ["lceda"] else (
                        SERVERS[active[0]].handle(m) if len(active) == 1 else mcp_server.handle(m))
            except Exception as e:  # noqa: BLE001
                resp = {"jsonrpc": "2.0", "id": m.get("id"), "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
            if resp is not None:
                if isinstance(resp.get("result"), dict) and method == "tools/call":
                    resp["result"].setdefault("resultType", "complete")
                out.append(resp)
        if not out:
            # notifications only (e.g. notifications/initialized) -> 202 Accepted
            return self._send(202, b"")
        extra = {}
        if any(isinstance(m, dict) and m.get("method") == "initialize" for m in msgs):
            extra["Mcp-Session-Id"] = uuid.uuid4().hex
        body = out if batch else out[0]
        accept = (self.headers.get("Accept") or "").lower()
        if "text/event-stream" in accept and "application/json" not in accept:
            # legacy/SSE-only client: wrap the JSON-RPC response as a single SSE message
            data = "event: message\ndata: " + json.dumps(body, ensure_ascii=False, default=str) + "\n\n"
            return self._send(200, data, ctype="text/event-stream; charset=utf-8", extra=extra)
        return self._send(200, body, extra=extra)


def main() -> int:
    ap = argparse.ArgumentParser(description="Streamable-HTTP MCP bridge for 豆包 / other HTTP MCP clients")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8766)
    args = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "runs"), exist_ok=True)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    total = len(_tools_for(list(SERVERS.keys())))
    _log(f"wishboard MCP HTTP listening on http://{args.host}:{args.port}/mcp (servers={','.join(SERVERS.keys())}, tools={total}, version={mcp_server.VERSION})")
    print(f"Doubao connector -> name: wishboard-eda | type: HTTP | url: http://{args.host}:{args.port}/mcp | headers: (empty)", flush=True)
    print(f"  combined: /mcp ({total} tools) | lceda only: /mcp/lceda | kicad studio only: /mcp/kicad", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
