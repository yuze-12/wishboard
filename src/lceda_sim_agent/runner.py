# -*- coding: utf-8 -*-
"""ngspice batch runner + wrdata CSV parser (W3)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODELS_DIR = os.path.join(ROOT, "models")


class SimError(RuntimeError):
    pass


def hidden_kwargs() -> Dict[str, Any]:
    kw: Dict[str, Any] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        kw["startupinfo"] = si
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return kw


def ngspice_path() -> str:
    """Find ngspice: env NGSPICE -> config.local.json -> PATH."""
    env = os.environ.get("NGSPICE")
    if env and os.path.exists(env):
        return env
    cfg = os.path.join(ROOT, "config.local.json")
    if os.path.exists(cfg):
        try:
            with open(cfg, encoding="utf-8") as f:
                p = (json.load(f) or {}).get("ngspice")
            if p and os.path.exists(p):
                return p
        except Exception:
            pass
    w = shutil.which("ngspice") or shutil.which("ngspice.exe")
    if w:
        return w
    raise SimError("ngspice not found; set NGSPICE env var or config.local.json {'ngspice': '<path>'}")


def lib_paths() -> List[str]:
    return [os.path.join(MODELS_DIR, "opamp.lib"), os.path.join(MODELS_DIR, "discrete.lib")]


def parse_wrdata(path: str) -> Tuple[Any, Dict[str, Any]]:
    """Parse ngspice wrdata output (set wr_singlescale + set wr_vecnames).

    Complex vectors appear as two consecutive columns sharing a header name.
    Returns (scale, {vector_name_lower: ndarray}).
    """
    import numpy as np

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        header = f.readline().split()
    if len(header) < 2:
        raise SimError(f"empty wrdata file: {path}")
    data = np.loadtxt(path, skiprows=1, ndmin=2)
    scale = data[:, 0]
    names = [h.lower() for h in header[1:]]
    vecs: Dict[str, Any] = {}
    col = 1
    i = 0
    while i < len(names):
        j = i
        while j + 1 < len(names) and names[j + 1] == names[i]:
            j += 1
        n = j - i + 1
        block = data[:, col:col + n]
        col += n
        nm = names[i]
        if n == 1:
            vecs[nm] = block[:, 0]
        elif n == 2:
            vecs[nm] = block[:, 0] + 1j * block[:, 1]
        else:
            vecs[nm] = block
        i = j + 1
    return scale, vecs


def run_deck(deck: str, work_dir: str, timeout: float = 180) -> Dict[str, Any]:
    """Write netlist.cir + run `ngspice -b -o ngspice.log netlist.cir` in work_dir."""
    os.makedirs(work_dir, exist_ok=True)
    with open(os.path.join(work_dir, "netlist.cir"), "w", encoding="utf-8", newline="\n") as f:
        f.write(deck)
    t0 = time.time()
    try:
        r = subprocess.run(
            [ngspice_path(), "-b", "-o", "ngspice.log", "netlist.cir"],
            cwd=work_dir, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", **hidden_kwargs(),
        )
        rc = r.returncode
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": None, "seconds": round(time.time() - t0, 2),
                "error": f"ngspice timeout after {timeout}s"}
    log_path = os.path.join(work_dir, "ngspice.log")
    log = ""
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            log = f.read()
    errs = [ln.strip() for ln in log.splitlines()
            if re.search(r"^\s*(error|fatal)\b|aborted|timestep too small|could not be simulated|singular matrix", ln, re.I)]
    ok = (rc == 0) and not errs
    err = "; ".join(errs[:5]) if errs else (None if rc == 0 else f"ngspice exit {rc}")
    return {"ok": ok, "returncode": rc, "seconds": round(time.time() - t0, 2),
            "error": err, "log_tail": log[-1200:]}
