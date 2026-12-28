# -*- coding: utf-8 -*-
"""Bridge to the JLCEDA Pro (嘉立创EDA 专业版) built-in CLI `lceda-pro`.

W1 scope:
  - locate the CLI, open a session (headless by default), invoke JS snippets
  - export netlist / BOM / ERC, save and close sessions
  - every call is logged to JSON so runs stay auditable

No third-party dependencies (stdlib only).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from typing import Any, Dict, Iterable, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
JS_DIR = os.path.join(HERE, "js")

# Candidate install locations (Windows). Override with env LCEDA_CLI.
_CANDIDATES = [
    r"E:\LCEDA-Pro\lceda-pro.exe",
    r"C:\Program Files\LCEDA-Pro\lceda-pro.exe",
    r"C:\Program Files (x86)\LCEDA-Pro\lceda-pro.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\LCEDA-Pro\lceda-pro.exe"),
]


class LcedaError(RuntimeError):
    pass


def hidden_kwargs() -> Dict[str, Any]:
    """Start child processes without a visible console window on Windows."""
    kw: Dict[str, Any] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        kw["startupinfo"] = si
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return kw


def find_cli() -> str:
    env = os.environ.get("LCEDA_CLI")
    if env and os.path.exists(env):
        return env
    w = shutil.which("lceda-pro") or shutil.which("lceda-pro.exe")
    if w:
        return w
    for c in _CANDIDATES:
        if c and os.path.exists(c):
            return c
    raise LcedaError(
        "lceda-pro not found; install JLCEDA Pro desktop (v4.1.70+) or set LCEDA_CLI"
    )


def parse_json(text: str) -> Dict[str, Any]:
    """lceda-pro stdout may include Electron noise lines; parse from first '{'."""
    if not text:
        raise LcedaError("empty output from lceda-pro")
    i = text.find("{")
    if i < 0:
        raise LcedaError("no JSON in output: " + text[:200])
    blob = text[i:]
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        # trim trailing junk after the last '}'
        j = blob.rfind("}")
        if j > 0:
            return json.loads(blob[: j + 1])
        raise


class Lceda:
    def __init__(self, cli: Optional[str] = None):
        self.cli = cli or find_cli()
        self.log: List[Dict[str, Any]] = []

    # -- raw -----------------------------------------------------------
    def _run(self, args: List[str], timeout: float = 180) -> Dict[str, Any]:
        t0 = time.time()
        cmd = [self.cli] + list(args)
        try:
            r = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **hidden_kwargs(),
            )
        except subprocess.TimeoutExpired:
            raise LcedaError(f"lceda-pro {' '.join(args[:2])} timed out after {timeout}s")
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        rec = {
            "cmd": args[:2],
            "rc": r.returncode,
            "seconds": round(time.time() - t0, 2),
            "stdout_tail": out[-800:],
            "stderr_tail": err[-800:],
        }
        self.log.append(rec)
        try:
            data = parse_json(out)
        except Exception:
            data = None
        if data is None:
            raise LcedaError(
                f"lceda-pro {args[:2]} returned no JSON (rc={r.returncode}): "
                f"{(err or out)[:400]}"
            )
        rec["ok"] = bool(data.get("ok"))
        return data

    # -- session -------------------------------------------------------
    def doctor(self) -> Dict[str, Any]:
        d = self._run(["doctor"], timeout=60)
        return d.get("value") or {}

    def version(self) -> str:
        r = subprocess.run(
            [self.cli, "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            **hidden_kwargs(),
        )
        for line in (r.stdout or "").splitlines():
            if "JLCEDA Pro" in line:
                return line.strip()
        return "unknown"

    def sessions(self) -> List[Dict[str, Any]]:
        d = self._run(["session", "list"], timeout=60)
        v = d.get("value")
        return v if isinstance(v, list) else []

    def open(self, path: Optional[str] = None, headless: bool = True, timeout: float = 240) -> str:
        """Open a project (or bare editor) and return the session id."""
        args = ["open"]
        if path:
            args += ["--path", os.path.abspath(path).replace("\\", "/")]
        if not headless:
            args.append("--no-headless")
        d = self._run(args, timeout=timeout)
        if not d.get("ok"):
            raise LcedaError("open failed: " + json.dumps(d.get("error"), ensure_ascii=False)[:400])
        v = d.get("value") or {}
        sid = v.get("sessionId") or v.get("session")
        if not sid:
            raise LcedaError("open returned no sessionId: " + json.dumps(v, ensure_ascii=False)[:300])
        return str(sid)

    def close(self, session: str, destroy: bool = True) -> None:
        args = ["session", "close", "--session", str(session)]
        if destroy:
            args.append("--destroy")
        try:
            self._run(args, timeout=60)
        except LcedaError:
            pass

    # -- invoke --------------------------------------------------------
    def invoke(
        self,
        session: str,
        code: Optional[str] = None,
        code_file: Optional[str] = None,
        args: Optional[Dict[str, Any]] = None,
        timeout_ms: int = 480000,
    ) -> Dict[str, Any]:
        if not code and not code_file:
            raise LcedaError("invoke needs code or code_file")
        cmd = ["invoke", "--session", str(session)]
        if code_file:
            p = code_file if os.path.isabs(code_file) else os.path.join(JS_DIR, code_file)
            cmd += ["--code-file", p.replace("\\", "/")]
        else:
            cmd += ["--code", code]  # type: ignore[list-item]
        if args is not None:
            cmd += ["--args", json.dumps(args, ensure_ascii=False)]
        cmd += ["--timeout", str(int(timeout_ms))]
        d = self._run(cmd, timeout=max(120, timeout_ms / 1000.0 + 60))
        if not d.get("ok"):
            raise LcedaError(
                f"invoke failed: {json.dumps(d.get('error'), ensure_ascii=False)[:600]}"
            )
        return d

    def invoke_file(self, session: str, name: str, args: Optional[Dict[str, Any]] = None,
                    timeout_ms: int = 480000) -> Any:
        d = self.invoke(session, code_file=name, args=args, timeout_ms=timeout_ms)
        return d.get("value")

    # -- high level helpers -------------------------------------------
    def activate(self, session: str, timeout_ms: int = 120000) -> Any:
        """Activate the first schematic page (needed after opening an existing project)."""
        return self.invoke_file(session, "activate_schematic.js", timeout_ms=timeout_ms)

    def save(self, session: str) -> Any:
        return self.invoke_file(session, "save.js")

    def check(self, session: str) -> Dict[str, Any]:
        """ERC check; returns {'erc': [...], 'passed': bool}."""
        return self.invoke_file(session, "check_erc.js")

    def netlist_text(self, session: str, name: str = "netlist") -> str:
        """Return Protel2 netlist as text."""
        d = self.invoke(
            session,
            code_file="export_netlist.js",
            args={"name": name},
        )
        v = d.get("value") or {}
        txt = v.get("text")
        if not isinstance(txt, str) or not txt.strip():
            raise LcedaError("empty netlist returned")
        return txt


def js_file(name: str) -> str:
    return os.path.join(JS_DIR, name)
