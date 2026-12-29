# -*- coding: utf-8 -*-
"""MCP (Model Context Protocol) stdio server for lceda-sim-agent.

Any MCP-capable AI client (WorkBuddy / Claude / Cursor / VS Code ...) can call
these tools to run SPICE verification, optimisation, tolerance Monte Carlo and
gated write-back flows on JLCEDA Pro (.eprj3) projects. Every tool shells out
to `python -m lceda_sim_agent <cmd> ...` and returns JSON text.

Protocol: JSON-RPC 2.0, one message per line on stdin/stdout (MCP stdio transport).
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Repo root: default = this file's directory. The WorkBuddy plugin ships a copy of this
# server inside the plugin folder and points LCEDA_SIM_ROOT / LCEDA_SIM_PYTHON here.
ROOT = os.environ.get("LCEDA_SIM_ROOT") or HERE
PY = os.environ.get("LCEDA_SIM_PYTHON") or sys.executable
VERSION = "0.9.3"

if os.name == "nt":
    _si = subprocess.STARTUPINFO()
    _si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _si.wShowWindow = 0
    HIDDEN = {"creationflags": 0x08000000, "startupinfo": _si}
else:
    HIDDEN = {}


def _env():
    env = os.environ.copy()
    src = os.path.join(ROOT, "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _parse_json(out):
    """Parse the first JSON object in `out` (CLI may print a trailing note line)."""
    out = (out or "").strip().lstrip("\ufeff")
    if not out:
        return None
    try:
        return json.loads(out)
    except Exception:
        pass
    i = out.find("{")
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(out[i:])
        return obj
    except Exception:
        return None


def run_cli(argv, timeout=300):
    """Run `python -m lceda_sim_agent <argv>`; return (parsed_json_or_None, error_text_or_None)."""
    cmd = [PY, "-m", "lceda_sim_agent"] + [str(x) for x in argv]
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=_env(), capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, **HIDDEN)
    except subprocess.TimeoutExpired:
        return None, f"timeout after {timeout}s: {' '.join(cmd)}"
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    data = _parse_json(out)
    if data is not None:
        return data, None
    msg = (out or err or f"exit code {r.returncode}")
    return None, msg[-1500:]


# --------------------------------------------------------------------------- helpers
def _cases_dir():
    return os.path.join(ROOT, "cases")


def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _num(v):
    if isinstance(v, float):
        return float(f"{v:.6g}")
    return v


def _metrics_brief(m):
    if not isinstance(m, dict):
        return None
    keep = ("gain_1k", "gain_db_1k", "gain_20k", "gain_100", "bw3db", "fc_3db", "f0", "q",
            "peak_gain", "vout_pp", "vout_offset", "vout_clip")
    out = {k: _num(m[k]) for k in keep if k in m}
    return out or {k: _num(v) for k, v in list(m.items())[:12]}


def list_cases():
    base = _cases_dir()
    rows = []
    if not os.path.isdir(base):
        return rows
    for cid in sorted(os.listdir(base)):
        d = os.path.join(base, cid)
        case = _read_json(os.path.join(d, "case.json"))
        if not case:
            continue
        row = {
            "case": cid,
            "title": case.get("title"),
            "parts": len(case.get("parts") or []),
            "nets": len(case.get("nets") or {}),
            "targets": case.get("targets") or {},
        }
        spec = _read_json(os.path.join(d, "spec.json")) or {}
        row["constraints"] = spec.get("constraints") or []
        met = _read_json(os.path.join(d, "metrics.json"))
        if met:
            row["metrics_passed"] = met.get("passed")
            row["metrics"] = _metrics_brief(met.get("metrics"))
            row["failed_constraints"] = [c.get("expr") for c in (met.get("constraints") or [])
                                         if not c.get("passed")]
        opt = _read_json(os.path.join(d, "opt.json"))
        if opt:
            row["opt"] = {"best_params": opt.get("best_params"), "spec_passed": opt.get("spec_passed"),
                          "objective": _num(opt.get("objective"))}
        mc = _read_json(os.path.join(d, "mc.json"))
        if mc:
            row["mc"] = {"yield_pct": mc.get("yield_pct"), "n": mc.get("n"),
                         "most_sensitive": mc.get("most_sensitive")}
        ver = _read_json(os.path.join(d, "verify.json"))
        if ver:
            row["verify"] = {"passed": ver.get("passed"), "max_deviation": ver.get("max_deviation")}
        pcb = _read_json(os.path.join(d, "pcb.json"))
        if pcb:
            row["pcb"] = {"passed": pcb.get("passed"), "drc_passed": pcb.get("drc_passed"),
                          "board": pcb.get("board"), "seconds": pcb.get("seconds"),
                          "fab_zip": os.path.basename(pcb.get("fab_zip") or "") or None}
        rows.append(row)
    return rows


def case_info(cid):
    d = os.path.join(_cases_dir(), cid)
    case = _read_json(os.path.join(d, "case.json"))
    if not case:
        return None
    info = {
        "case": cid,
        "title": case.get("title"),
        "description": case.get("description"),
        "targets": case.get("targets"),
        "notes": case.get("notes"),
        "parts": [{"ref": p.get("ref"), "lcsc": p.get("lcsc"), "unit": p.get("unit", 1)} for p in case.get("parts") or []],
        "nets": case.get("nets"),
    }
    spec = _read_json(os.path.join(d, "spec.json")) or {}
    info["spec"] = {"analyses": spec.get("analyses"), "measures": spec.get("measures"),
                    "constraints": spec.get("constraints")}
    for name in ("opt_spec.json", "mc_spec.json", "mc_spec_improved.json"):
        p = os.path.join(d, name)
        if os.path.exists(p):
            info.setdefault("specs", {})[name] = _read_json(p)
    met = _read_json(os.path.join(d, "metrics.json"))
    if met:
        info["metrics"] = {"passed": met.get("passed"), "values": _metrics_brief(met.get("metrics")),
                           "constraints": met.get("constraints"), "run_dir": met.get("run_dir")}
    for name in ("opt.json", "mc.json", "mc_improved.json", "verify.json"):
        p = os.path.join(d, name)
        if os.path.exists(p):
            info.setdefault("artifacts", {})[name] = os.path.relpath(p, ROOT).replace("\\", "/")
    opt = _read_json(os.path.join(d, "opt.json"))
    if opt:
        info["opt"] = {"best_params": opt.get("best_params"), "spec_passed": opt.get("spec_passed"),
                       "objective": _num(opt.get("objective")), "e96": opt.get("e96"),
                       "best_metrics": _metrics_brief(opt.get("best_metrics"))}
    mc = _read_json(os.path.join(d, "mc.json"))
    if mc:
        info["mc"] = {"yield_pct": mc.get("yield_pct"), "n": mc.get("n"), "passed": mc.get("passed"),
                      "failed": mc.get("failed"), "most_sensitive": mc.get("most_sensitive")}
    mc2 = _read_json(os.path.join(d, "mc_improved.json"))
    if mc2:
        info["mc_improved"] = {"yield_pct": mc2.get("yield_pct"), "n": mc2.get("n")}
    ver = _read_json(os.path.join(d, "verify.json"))
    if ver:
        info["verify"] = {"passed": ver.get("passed"), "max_deviation": ver.get("max_deviation"),
                          "tolerance": ver.get("tolerance"), "metrics": _metrics_brief(ver.get("metrics"))}
    pcb = _read_json(os.path.join(d, "pcb.json"))
    pcb_files = []
    if pcb:
        psteps = pcb.get("steps") or {}
        route = psteps.get("route") or {}
        prep = psteps.get("prep") or {}
        info["pcb"] = {
            "passed": pcb.get("passed"), "drc_passed": pcb.get("drc_passed"),
            "board": pcb.get("board"), "components": prep.get("count"), "refs": prep.get("refs"),
            "autoroute": route.get("autoroute"), "route_ms": route.get("route_ms"),
            "writeback": route.get("writeback"), "drc_total": route.get("drc_total"),
            "drc_violations": (route.get("drc_violations") or [])[:10],
            "files": pcb.get("files"), "fab_zip": pcb.get("fab_zip"), "seconds": pcb.get("seconds"),
        }
        info.setdefault("artifacts", {})["pcb.json"] = os.path.relpath(os.path.join(d, "pcb.json"), ROOT).replace("\\", "/")
        for f in pcb.get("files") or []:
            pcb_files.append("fab/" + f)
        if pcb.get("fab_zip"):
            pcb_files.append("fab/" + os.path.basename(pcb["fab_zip"]))
    files = []
    for fn in ("netlist.net", "circuit_ir.json", "mapping.json", "sim_ac.cir", "sim_tran.cir",
               "bom.csv", "build.json", "netlist_verified.net"):
        if os.path.exists(os.path.join(d, fn)):
            files.append(fn)
    rep = os.path.join(d, "reports")
    if os.path.isdir(rep):
        files += ["reports/" + x for x in sorted(os.listdir(rep))]
    files += pcb_files
    info["files"] = files
    if case.get("board"):
        info["board"] = case.get("board")
    return info


def flows_for_case(cid):
    data, err = run_cli(["flow", "list", "--json"], timeout=60)
    if not data:
        return []
    return [f for f in data.get("flows") or [] if f.get("case") == cid]


RECIPES = [
    {"say": "C1 现在增益、带宽、失调达标吗？", "do": "sim_run(case='c1_ne5532_amp')"},
    {"say": "C2 带通优化到 20 kHz、Q=10、增益 1", "do": "sim_optimize(case='c2_bpf_20k')"},
    {"say": "把 C2 的优化结果写回原理图并复验", "do": "sim_flow_run(flow='c2_optimize_apply') → 停在 apply 时汇报将改值并等用户确认 → sim_flow_resume(run_id)"},
    {"say": "C3 在 1% 电阻 / 5% 电容下良率多少？", "do": "sim_montecarlo(case='c3_sk_lpf_1k')"},
    {"say": "C3 换 ±2% C0G 电容再验一次", "do": "sim_montecarlo(case='c3_sk_lpf_1k', spec='cases/c3_sk_lpf_1k/mc_spec_improved.json')"},
    {"say": "故意改坏 R5，验证门禁拦截和自动回滚", "do": "sim_flow_run(flow='c2_corrupt_rollback')"},
    {"say": "刚才那次流程怎样了 / 继续", "do": "sim_flow_status(run_id) / sim_flow_resume(run_id)"},
    {"say": "这个案例有哪些约束、测量项和当前指标？", "do": "case_info(case='c1_ne5532_amp')"},
    {"say": "搜一下 NE5532DR 或 0603 10k 的立创料号", "do": "lceda_search(queries=['NE5532DR'])（需要 lceda-pro）"},
    {"say": "重建 C1 工程并导出网表", "do": "lceda_build(case='c1_ne5532_amp', rebuild=True)（需要 lceda-pro）"},
    {"say": "有哪些案例、各自什么状态？", "do": "list_cases()"},
    {"say": "给 C1 画 PCB 并出 Gerber（同步→布局→自动布线→DRC→导出）", "do": "pcb_build(case='c1_ne5532_amp')"},
    {"say": "只同步 PCB 并检查布局布线（不导出）", "do": "pcb_build(case='c1_ne5532_amp', stages='prep,place,route')"},
    {"say": "看 C1 的板子/制造包在哪", "do": "case_info(case='c1_ne5532_amp') → pcb.fab_zip / files（fab/pcb.png、Gerber、BOM、positions）"},
    {"say": "给任意一个嘉立创EDA 工程出 PCB（不用 case.json，自动配封装+自动布局+自动板框+布线+DRC+Gerber）", "do": "pcb_project(project='C:/path/to/xxx.eprj3') 或 pcb_project(project='工程名')"},
    {"say": "原理图里有没配封装的符号器件，出板前自动配封装", "do": "pcb_project(project='...') 默认自动配封装；只出板不改原理图传 auto_footprint=false"},
    {"say": "任意模拟电路需求（不是模板）要设计+仿真+报告+PCB", "do": "Web Agent（http://127.0.0.1:8765）输入需求即可：默认全自由设计；确认报告即存为模板；CLI: agent run \"<需求>\" [--design auto|force|off]"},
    {"say": "自动配封装有几个配不上 / 用户指定了某个位号的料号", "do": "看返回的 footprint.unresolved（ref/category/value/pins/reason）并原样告诉用户；用户给料号后 pcb_project(project='...', footprint_map={'R7': 'C25804'}) 重跑"},
]

RULES = [
    "改工程前必须得到用户明确同意：flow 的 apply 步骤会停在 waiting_approval；先告诉用户将改哪些位号、原值→新值、复验判据，用户同意后才 sim_flow_resume。",
    "门禁失败如实报告（哪条约束、实际值 vs 目标、是否自动回滚），不得绕过，不得把 blocked 说成 ok。",
    "不臆造数字：指标、passed、路径都来自工具返回。",
    "默认 save=false（不覆盖 cases/<id>/ 下已提交的基线产物）；用户明确要求更新基线时才 save=true。",
    "汇报格式：一句结论 + 关键数字（前→后）+ 产物路径。",
    "PCB 操作会改工程（同步/布局/布线）：优先走流程 sim_flow_run(flow='c1_pcb_fab')（带快照 + 仿真门禁 + DRC 门禁 + 失败回滚）；直接 pcb_build 前先告知用户；DRC 失败如实报告违规明细。",
    "pcb_project 面向任意 .eprj3 工程：会先自动配封装（原理图里没有封装的器件按位号类别+值+封装线索搜索立创器件库并替换为带封装的器件；改原理图前工程会备份到 <out_dir>/project_backup）、自动布局（LCEDA startAutoLayout + 扩散系数 spread）、按器件包围盒自动定板框、自动布线、DRC、导出 Gerber/BOM/坐标/板图到 runs/pcb/<name>_<ts>/；会修改该工程（原理图封装/新板框/布局/走线），调用前告知用户；自动配封装结果在返回的 footprint 字段（assigned/kept/unresolved/failed，含 net_ok 校验）。",
    "NE5532 是行为级模型不是 TI 官方模型；新器件需先在 models.py 加映射。",
]


def guide():
    cases = list_cases()
    flows, _ = run_cli(["flow", "list", "--json"], timeout=60)
    return {
        "name": "lceda-sim-agent",
        "version": VERSION,
        "root": ROOT,
        "purpose": "愿成板（WishBoard，工程名 lceda-sim-agent）：嘉立创EDA (.eprj3) 工程：SPICE 仿真验证 → 约束门禁 → E96 优化 → 容差蒙特卡洛 → 回写原理图 → 复验 → 失败回滚 → PCB（任意工程自动配封装/自动布局/去耦电容规则布局/连接器靠边朝外/自动板框/电源网加粗/自动布线重试/DRC/GND 铺铜/安装孔）→ 制造包（Gerber/BOM/贴片坐标/网表/原理图/报告 zip）+ 下单前 DFM 自检（板框/线宽/过孔/板边距/贴片角度/铺铜/安装孔/BOM↔坐标一致）；Web Agent 默认全自由设计（LLM 设计任意电路 → 立创EDA 建图 → 仿真迭代 → 报告 → 用户确认即可用则自动存为模板缓存，下次同类需求复用/改写）",
        "cases": cases,
        "flows": (flows or {}).get("flows") or [],
        "recipes": RECIPES,
        "rules": RULES,
        "limits": [
            "PCB：任意 .eprj3 工程可用 pcb_project 自动配封装（无封装器件按位号+值+封装匹配立创器件并替换，默认 R/C/L/LED 0603；无法匹配的列在 footprint.unresolved）+ 自动布局（LCEDA 自动布局引擎 + 扩散）+ 自动板框（器件包围盒 + 边距，最小 20×15 mm）+ 自动布线 + DRC + Gerber；C1/C2/C3 的固定布局板仍用 pcb_build（C1 30×20 mm 已通，C2/C3 未定义 board）",
            "自动配封装只处理“没有绑定封装”的器件，不会替换已有封装；多引脚器件按封装焊盘号与符号引脚号一致性校验；匹配失败（值/封装/焊盘数不符）不猜、列为 unresolved；只要还有 unresolved/failed，pcb_project 会停止出板（footprint_blocked=true，不动 PCB）并把位号/类别/值/引脚/原因列在 footprint.unresolved 与 error 里告诉用户，用户补值/封装或用 footprint_map（如 {\"R7\": \"C25804\"}）指定料号后重跑；自动配封装改原理图前会把工程备份到 <out_dir>/project_backup",
            "自动布局偏紧凑（spread 默认 1.35 可调大）；出板默认带底层 GND 实心铺铜（pcb_PrimitiveFill + 缝合过孔，DRC 失败自动回滚，CLI --no-pour 可关）、四角 NPTH 安装孔（角落被占会内缩/滑动/缩孔 3.0→2.5→2.2 mm）、连接器移到最近板边并尽量旋转朝外、电源网（VCC/VDD/VEE/VBUS/±12V 等，不含 GND）24 mil 加粗（细颈 10 mil）、电阻按封装额定功率 50% 降额提醒、BOM 经验单价估算（非实时报价）；丝印压焊盘只做 Gerber 重叠检测提醒，不自动挪位；复杂板（多页/电源/差分/高速）仍需人工复核",
            "NE5532 行为级模型（GBW 10 MHz、SR 9 V/us、Vos 0.5 mV），非 TI 官方 SPICE 模型",
            "器件映射白名单：R/C/L、NE5532(C7426)、二极管、三极管；未识别会报 unmapped",
            "MCP 的 sim_* 工具与 pcb_build 仍基于 3 个已建模板案例（c1/c2/c3），pcb_project 支持任意 .eprj3 工程；Web Agent（web/server.py + CLI agent run）默认全自由设计：LLM 设计任意电路 → 立创EDA 建图 → 仿真迭代 → 报告 → 确认可用则自动存为模板缓存（designs_cache/），同类需求复用（0.4 s，不调 LLM）或基于模板改写，--design force / 勾选忽略模板缓存则从零重新设计；自由设计器件需有仿真模型（R/C/L、NE5532/TL072/OP07 内置；其它器件由 LLM 写内联 .subckt）",
            "回写只改 Value，不改立创料号；仓库 cases/<id>/project 是镜像（PCB 完成后会同步回来），回写后的工程在 ~/Documents/LCEDA-Pro/projects/<工程名>/",
            "分析仅 AC/TRAN；无 DC/噪声/温度/FFT/参数扫描网格；优化只改无源器件值",
            "lceda_* 与 pcb_build 需要嘉立创EDA 专业版桌面客户端；纯仿真/优化/容差不需要",
        ],
    }


# --------------------------------------------------------------------------- tools
TOOLS = [
    {"name": "sim_guide",
     "description": "Read this first: conversational handbook — cases with current status, flows, 'user says → call this' recipes and hard rules for lceda-sim-agent.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_cases",
     "description": "List the simulation cases (c1_ne5532_amp, c2_bpf_20k, c3_sk_lpf_1k) with title, constraints, metrics.passed, opt/mc/verify summaries.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "case_info",
     "description": "Full detail of one case: case.json (parts/nets/targets), spec.json (measures + constraints), specs (opt/mc), current metrics and artifact paths.",
     "inputSchema": {"type": "object", "properties": {"case": {"type": "string", "description": "case id, e.g. c1_ne5532_amp"}},
                     "required": ["case"]}},
    {"name": "sim_run",
     "description": "Run AC / TRAN simulation with ngspice on a case, compute metrics and evaluate spec.json constraint gates. "
                    "Returns metrics, per-constraint pass/fail, overall passed and run_dir. By default does NOT overwrite the committed cases/<id>/metrics.json (save=false).",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string"},
         "analyses": {"type": "string", "description": "comma list, e.g. 'ac' or 'ac,tran'; default from spec.json"},
         "save": {"type": "boolean", "default": False, "description": "true = overwrite cases/<id>/metrics.json"},
         "timeout": {"type": "number", "description": "seconds per analysis (default 180)"}},
         "required": ["case"]}},
    {"name": "sim_optimize",
     "description": "Optimise passive component values: Nelder-Mead on log params then E96 snapping + E96 grid search. "
                    "Reads cases/<id>/opt_spec.json (params/objective/constraints) and returns best_params, best_metrics, objective, spec_passed. ~40 s for C2.",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string"},
         "spec": {"type": "string", "description": "optional path to opt_spec.json (default cases/<id>/opt_spec.json)"},
         "max_iter": {"type": "integer"},
         "save": {"type": "boolean", "default": False, "description": "true = overwrite cases/<id>/opt.json"}},
         "required": ["case"]}},
    {"name": "sim_montecarlo",
     "description": "Tolerance Monte Carlo + one-at-a-time sensitivity. Reads cases/<id>/mc_spec.json (param tolerances, n, seed, constraints). "
                    "Returns yield_pct, passed/failed counts, stats (mean/std/p05/p95), most_sensitive parts and report path.",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string"},
         "spec": {"type": "string", "description": "optional path to mc_spec.json, e.g. cases/c3_sk_lpf_1k/mc_spec_improved.json"},
         "n": {"type": "integer"},
         "seed": {"type": "integer"},
         "save": {"type": "boolean", "default": False, "description": "true = overwrite cases/<id>/mc.json"}},
         "required": ["case"]}},
    {"name": "sim_flow_list",
     "description": "List built-in YAML workflows (c2_optimize_apply, c2_corrupt_rollback, c2_verify_only) with case and steps.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "sim_flow_run",
     "description": "Run a fixed workflow end-to-end. Returns status (ok|blocked|failed|waiting_approval), per-step results, pending approval step, gate_failures and rolled_back_to. "
                    "If status is waiting_approval: tell the user exactly which components/values will be written and the verify criterion, then call sim_flow_resume after they confirm.",
     "inputSchema": {"type": "object", "properties": {
         "flow": {"type": "string", "description": "flow name, e.g. c2_optimize_apply"},
         "dry_run": {"type": "boolean", "default": False},
         "auto_approve": {"type": "boolean", "default": False, "description": "only when the user explicitly said not to ask"}},
         "required": ["flow"]}},
    {"name": "sim_flow_status",
     "description": "Get the state of a flow run by run_id (from runs/flows/<run_id>/state.json).",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "sim_flow_resume",
     "description": "Approve the pending step of a waiting_approval flow run and continue (write-back → verify → report). Returns the updated state.",
     "inputSchema": {"type": "object", "properties": {
         "run_id": {"type": "string"},
         "auto_approve": {"type": "boolean", "default": False}},
         "required": ["run_id"]}},
    {"name": "lceda_doctor",
     "description": "Check the lceda-pro CLI and bridge state (version, connected, versionMatch). Needs the JLCEDA Pro desktop client installed.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "lceda_search",
     "description": "Search the LCSC (立创商城) device library through lceda-pro; returns lcsc id, name, footprint, description per query. Needs the desktop client.",
     "inputSchema": {"type": "object", "properties": {
         "queries": {"type": "array", "items": {"type": "string"}},
         "limit": {"type": "integer", "default": 5}},
         "required": ["queries"]}},
    {"name": "lceda_build",
     "description": "Create (or with rebuild=true, clear and rebuild) a case .eprj3 project in JLCEDA Pro from cases/<id>/case.json: place parts, wire nets, mark NC, ERC, export netlist + BOM. Needs the desktop client; ~25-35 s.",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string"}, "rebuild": {"type": "boolean", "default": False}},
         "required": ["case"]}},
    {"name": "lceda_inspect",
     "description": "Open an existing case .eprj3 project, run ERC and export the netlist (updates cases/<id>/netlist.net). Needs the desktop client.",
     "inputSchema": {"type": "object", "properties": {"case": {"type": "string"}}, "required": ["case"]}},
    {"name": "pcb_build",
     "description": "Build the PCB for a case from its schematic (JLCEDA Pro): open PCB -> board outline -> import schematic changes -> place components per case.json board.positions_mil -> "
                    "ultra-fast autoroute -> DRC -> export Gerber zip / BOM xlsx / pick&place csv / PCB png -> package zip. Returns passed, drc_passed, route writeback, files and fab_zip. ~30 s. Needs the desktop client.",
     "inputSchema": {"type": "object", "properties": {
         "case": {"type": "string"},
         "stages": {"type": "string", "description": "optional comma list: prep,place,route,export (default all)"},
         "step": {"type": "boolean", "default": False, "description": "also export 3D STEP"},
         "force": {"type": "boolean", "default": False, "description": "re-create outline and re-import schematic changes"}},
         "required": ["case"]}},
    {"name": "pcb_project",
     "description": "Generic PCB for ANY JLCEDA Pro project (no case.json / layout needed): auto-assign footprints to schematic parts that have none (by LCSC id, else by ref prefix + value + package + pin-count; replaced with a matching library device, project backed up first) -> sync schematic -> LCEDA auto layout (+spread) -> board size derived from component bbox + margin (min 20x15 mm, or width_mm/height_mm) -> "
                    "If any part still has no footprint, the pipeline STOPS before touching the PCB (footprint_blocked=true, error + footprint.unresolved list each ref/category/value/pins/reason) so the user can supply footprint_map. "
                    "ultra-fast autoroute -> DRC -> export Gerber/BOM/pick&place/png -> zip in runs/pcb/<name>_<ts>/. ~45-60 s. Modifies the project's schematic (footprints) and PCB; tell the user first.",
     "inputSchema": {"type": "object", "properties": {
         "project": {"type": "string", "description": ".eprj3 path, project dir, or project name under ~/Documents/LCEDA-Pro/projects"},
         "width_mm": {"type": "number", "description": "force board width (default: from layout bbox)"},
         "height_mm": {"type": "number", "description": "force board height (default: from layout bbox)"},
         "spread": {"type": "number", "default": 1.35, "description": "spread factor around centroid after auto layout"},
         "auto_footprint": {"type": "boolean", "default": True, "description": "auto-assign footprints to schematic parts that have none (default true); false = leave schematic untouched"},
         "footprint_map": {"type": "object", "additionalProperties": {"type": "string"}, "description": "manual overrides for parts that cannot be auto-matched, e.g. {\"R7\": \"C25804\"}; takes priority over auto matching"},
         "layout_rules": {"type": "boolean", "default": True, "description": "rule-based placement: decoupling caps near IC power pins, connectors at board edge (default true)"},
         "mounting_holes": {"type": "boolean", "default": True, "description": "add NPTH mounting holes (default 3.0 mm, inset 2.5 mm) at free board corners; DRC-checked with rollback"},
         "pour": {"type": "boolean", "default": True, "description": "add GND solid copper pour (bottom layer) + stitching vias after routing; DRC-checked with rollback (default true)"},
         "step": {"type": "boolean", "default": False}},
         "required": ["project"]}},
]


def _ok(obj):
    return {"content": [{"type": "text", "text": json.dumps(obj, ensure_ascii=False, default=str)}],
            "isError": False}


def _err(msg):
    return {"content": [{"type": "text", "text": str(msg)}], "isError": True}


def call_tool(name, a):
    a = a or {}
    if name == "sim_guide":
        return _ok(guide())
    if name == "list_cases":
        return _ok({"cases": list_cases()})
    if name == "case_info":
        info = case_info(str(a["case"]))
        if info is None:
            return _err(f"case not found: {a.get('case')}")
        info["flows"] = flows_for_case(str(a["case"]))
        return _ok(info)
    if name == "sim_run":
        argv = ["sim", str(a["case"]), "--json"]
        if a.get("analyses"):
            argv += ["--analyses", str(a["analyses"])]
        if a.get("timeout"):
            argv += ["--timeout", str(a["timeout"])]
        if not a.get("save"):
            argv.append("--no-save")
        data, err = run_cli(argv, timeout=float(a.get("timeout") or 180) + 60)
        return _err(err) if data is None else _ok(data)
    if name == "sim_optimize":
        argv = ["optimize", str(a["case"]), "--json"]
        if a.get("spec"):
            argv += ["--spec", str(a["spec"])]
        if a.get("max_iter"):
            argv += ["--max-iter", str(a["max_iter"])]
        if not a.get("save"):
            argv.append("--no-save")
        data, err = run_cli(argv, timeout=900)
        return _err(err) if data is None else _ok(data)
    if name == "sim_montecarlo":
        argv = ["montecarlo", str(a["case"]), "--json"]
        if a.get("spec"):
            argv += ["--spec", str(a["spec"])]
        if a.get("n"):
            argv += ["--n", str(a["n"])]
        if a.get("seed") is not None:
            argv += ["--seed", str(a["seed"])]
        if not a.get("save"):
            argv.append("--no-save")
        data, err = run_cli(argv, timeout=900)
        return _err(err) if data is None else _ok(data)
    if name == "sim_flow_list":
        data, err = run_cli(["flow", "list", "--json"], timeout=60)
        return _err(err) if data is None else _ok(data)
    if name == "sim_flow_run":
        argv = ["flow", "run", str(a["flow"]), "--json"]
        if a.get("dry_run"):
            argv.append("--dry-run")
        if a.get("auto_approve"):
            argv.append("--auto-approve")
        data, err = run_cli(argv, timeout=1200)
        return _err(err) if data is None else _ok(data)
    if name == "sim_flow_status":
        data, err = run_cli(["flow", "status", str(a["run_id"]), "--json"], timeout=60)
        return _err(err) if data is None else _ok(data)
    if name == "sim_flow_resume":
        argv = ["flow", "resume", str(a["run_id"]), "--json"]
        if a.get("auto_approve"):
            argv.append("--auto-approve")
        data, err = run_cli(argv, timeout=1200)
        return _err(err) if data is None else _ok(data)
    if name == "lceda_doctor":
        data, err = run_cli(["doctor"], timeout=90)
        return _err(err) if data is None else _ok(data)
    if name == "lceda_search":
        qs = a.get("queries") or []
        if isinstance(qs, str):
            qs = [qs]
        if not qs:
            return _err("queries must be a non-empty list")
        argv = ["search"] + [str(q) for q in qs] + ["--limit", str(a.get("limit") or 5)]
        data, err = run_cli(argv, timeout=240)
        return _err(err) if data is None else _ok(data)
    if name == "lceda_build":
        argv = ["build", str(a["case"])]
        if a.get("rebuild"):
            argv.append("--rebuild")
        data, err = run_cli(argv, timeout=420)
        return _err(err) if data is None else _ok(data)
    if name == "lceda_inspect":
        data, err = run_cli(["inspect", str(a["case"])], timeout=240)
        return _err(err) if data is None else _ok(data)
    if name == "pcb_build":
        argv = ["pcb", str(a["case"]), "--json"]
        if a.get("stages"):
            argv += ["--stages", str(a["stages"])]
        if a.get("step"):
            argv.append("--step")
        if a.get("force"):
            argv.append("--force")
        data, err = run_cli(argv, timeout=600)
        return _err(err) if data is None else _ok(data)
    if name == "pcb_project":
        argv = ["pcb-project", str(a["project"]), "--json"]
        if a.get("width_mm"):
            argv += ["--width-mm", str(a["width_mm"])]
        if a.get("height_mm"):
            argv += ["--height-mm", str(a["height_mm"])]
        if a.get("spread"):
            argv += ["--spread", str(a["spread"])]
        if a.get("auto_footprint") is False:
            argv.append("--no-auto-footprint")
        if a.get("footprint_map"):
            argv += ["--footprint-map", ",".join(f"{k}={v}" for k, v in dict(a["footprint_map"]).items())]
        if a.get("layout_rules") is False:
            argv.append("--no-layout-rules")
        if a.get("mounting_holes") is False:
            argv.append("--no-mounting-holes")
        if a.get("pour") is False:
            argv.append("--no-pour")
        if a.get("step"):
            argv.append("--step")
        data, err = run_cli(argv, timeout=900)
        return _err(err) if data is None else _ok(data)
    return _err(f"unknown tool {name}")


def handle(msg):
    method = msg.get("method")
    mid = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "lceda-sim-agent", "version": VERSION}}}
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            result = call_tool(params.get("name"), params.get("arguments"))
        except Exception as e:  # noqa: BLE001
            result = _err(f"{type(e).__name__}: {e}")
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    if method in ("resources/list", "prompts/list"):
        key = method.split("/")[0]
        return {"jsonrpc": "2.0", "id": mid, "result": {key: []}}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
