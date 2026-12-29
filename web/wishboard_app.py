# -*- coding: utf-8 -*-
"""WishBoard 桌面启动器（独立窗口，不打开浏览器）。

双击 WishBoard.exe 后：
  1. 在 127.0.0.1:8765 启动本地后端（若已在运行则直接复用）；
  2. 用内嵌 WebView2 的桌面窗口载入 Web Agent 界面；
  3. 关闭窗口时自动停止由本启动器拉起的后端进程。

构建：powershell -ExecutionPolicy Bypass -File scripts\\build_desktop.ps1
开发调试：python web\\wishboard_app.py
"""
from __future__ import annotations

import ctypes
import html
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

APP_NAME = "愿成板 WishBoard"
HOST = "127.0.0.1"
PORT = int(os.environ.get("WISHBOARD_PORT", "8765"))
URL = f"http://{HOST}:{PORT}/"
TITLE_MARK = "WishBoard"

SPLASH_HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0a1020;color:#e6f1ff;font-family:'Microsoft YaHei UI','Segoe UI',sans-serif;overflow:hidden;user-select:none}
.wrap{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;border:1px solid #1d3557;box-sizing:border-box;border-radius:14px;background:radial-gradient(circle at 50% 25%,#12294a 0%,#0a1020 65%)}
.logo{width:64px;height:64px;border-radius:16px;border:2px solid #38bdf8;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:800;color:#38bdf8;box-shadow:0 0 24px #0ea5e955}
h1{margin:0;font-size:21px;letter-spacing:1px;font-weight:600}
.sub{font-size:12px;color:#8aa4c8;letter-spacing:.5px}
.spin{width:22px;height:22px;border:3px solid #1e3a5f;border-top-color:#38bdf8;border-radius:50%;animation:s 1s linear infinite;margin-top:6px}
@keyframes s{to{transform:rotate(360deg)}}
</style></head><body><div class="wrap">
<div class="logo">W</div>
<h1>愿成板 WishBoard</h1>
<div class="sub">正在启动本地 Agent 服务（嘉立创EDA + ngspice）…</div>
<div class="spin"></div>
</div></body></html>"""


def _error_html(message: str, log_path: str = "") -> str:
    esc = html.escape(message)
    log_line = f'<div class="log">{html.escape(log_path)}</div>' if log_path else ""
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
html,body{{margin:0;height:100%;background:#0a1020;color:#e6f1ff;font-family:'Microsoft YaHei UI','Segoe UI',sans-serif}}
.wrap{{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;padding:28px;box-sizing:border-box;text-align:center;border:1px solid #7f1d1d;border-radius:14px}}
h1{{margin:0;font-size:19px;color:#fca5a5}} .msg{{font-size:13px;line-height:1.7;color:#cbd5e1;white-space:pre-wrap;max-width:560px}}
.log{{font-size:11px;color:#8aa4c8;word-break:break-all}} .hint{{font-size:12px;color:#8aa4c8;margin-top:5px}}
</style></head><body><div class="wrap"><h1>WishBoard 启动失败</h1><div class="msg">{esc}</div>{log_line}
<div class="hint">请检查 docs/DEPENDENCIES.md 中的 Python / ngspice / 嘉立创EDA 依赖后重试。</div></div></body></html>"""


def _msgbox(err: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, err, APP_NAME, 0x10)
    except Exception:  # noqa: BLE001
        print(err, file=sys.stderr)


def find_root() -> Path | None:
    """Locate the repository root from either source mode or the frozen exe."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.extend([exe_dir, exe_dir.parent])
    candidates.append(Path(__file__).resolve().parent.parent)
    candidates.append(Path.cwd())
    checked: set[Path] = set()
    for base in candidates:
        for p in (base, *base.parents[:3]):
            if p in checked:
                continue
            checked.add(p)
            if (p / "web" / "server.py").is_file() and (p / "src" / "lceda_sim_agent" / "__init__.py").is_file():
                return p
    return None


def _valid_python(candidate: str) -> bool:
    if not candidate or not Path(candidate).is_file():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(
            [candidate, "-c", "import sys; assert sys.version_info >= (3, 10); import numpy, yaml"],
            capture_output=True, timeout=15, creationflags=flags,
        )
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def find_python(root: Path) -> str | None:
    """Find a Python 3.10+ interpreter that has the core dependencies installed."""
    candidates: list[str] = []
    env_py = os.environ.get("WISHBOARD_PYTHON", "").strip()
    if env_py:
        candidates.append(env_py)
    candidates.append(str(root / ".venv" / "Scripts" / "python.exe"))
    candidates.append("E:/python/python.exe")
    for name in ("python.exe", "python"):
        w = shutil.which(name)
        if w:
            candidates.append(w)
    if not getattr(sys, "frozen", False):
        candidates.append(sys.executable)
    seen: set[str] = set()
    for c in candidates:
        c = os.path.abspath(c)
        if c in seen:
            continue
        seen.add(c)
        if _valid_python(c):
            return c
    return None


def is_ready() -> bool:
    try:
        with urllib.request.urlopen(URL, timeout=1.2) as r:
            body = r.read(4096).decode("utf-8", "ignore")
            return r.status == 200 and TITLE_MARK in body
    except Exception:  # noqa: BLE001
        return False


def read_log_tail(log_path: Path, lines: int = 8) -> str:
    try:
        data = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(data[-lines:])
    except Exception:  # noqa: BLE001
        return ""


def ensure_server(root: Path) -> subprocess.Popen | None:
    """Reuse an already-running server, otherwise start one hidden. Returns the spawned process (or None)."""
    if is_ready():
        return None

    py = find_python(root)
    if not py:
        raise RuntimeError(
            "未找到可用的 Python 3.10+（或缺少 numpy / PyYAML 等依赖）。\n"
            "请先执行：pip install -r requirements.txt\n"
            "可用环境变量 WISHBOARD_PYTHON 指定 python.exe 路径。"
        )

    log_dir = root / "runs" / "desktop"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "server.log"
    logf = open(log_path, "a", encoding="utf-8", errors="ignore")
    logf.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} launch {py} =====\n")
    logf.flush()

    env = os.environ.copy()
    src = str(root / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [py, str(root / "web" / "server.py"), "--host", HOST, "--port", str(PORT)],
        cwd=str(root), env=env, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    logf.close()

    deadline = time.time() + 45
    while time.time() < deadline:
        if is_ready():
            return proc
        if proc.poll() is not None:
            tail = read_log_tail(log_path)
            raise RuntimeError(f"本地服务启动失败（退出码 {proc.returncode}）。\n{tail}")
        time.sleep(0.25)

    # Timeout: kill the child we just spawned and report.
    if proc.poll() is None:
        proc.terminate()
    tail = read_log_tail(log_path)
    raise RuntimeError(f"等待本地服务超时（{URL} 未响应）。\n{tail}")


def main() -> int:
    try:
        if os.name == "nt":
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass

    root = find_root()
    if root is None:
        _msgbox("找不到项目目录（web/server.py 与 src/lceda_sim_agent）。\n请将 WishBoard.exe 放在项目根目录或 dist 目录后再运行。")
        return 1

    try:
        import webview  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        _msgbox(f"缺少桌面窗口组件 pywebview：{e}\n请重新安装可执行文件，或执行 pip install -r requirements-desktop.txt。")
        return 1

    state: dict[str, object] = {"proc": None}
    log_path = root / "runs" / "desktop" / "server.log"

    main_win = webview.create_window(
        APP_NAME, html=SPLASH_HTML, hidden=True, width=1360, height=780,
        min_size=(1024, 680), background_color="#0a1020", text_select=True, zoomable=True,
        confirm_close=False,
    )
    splash = webview.create_window(
        APP_NAME, html=SPLASH_HTML, width=460, height=280, frameless=True,
        easy_drag=True, on_top=True, background_color="#0a1020",
    )

    def boot() -> None:
        try:
            proc = ensure_server(root)
            state["proc"] = proc
            main_win.load_url(URL)
            time.sleep(0.6)
            main_win.show()
            try:
                splash.destroy()
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001
            try:
                splash.load_html(_error_html(str(e), str(log_path)))
            except Exception:  # noqa: BLE001
                _msgbox(str(e))

    try:
        webview.start(boot, gui="edgechromium", debug=False)
    finally:
        proc = state.get("proc")
        if isinstance(proc, subprocess.Popen) and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                proc.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
