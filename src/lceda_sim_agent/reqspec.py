# -*- coding: utf-8 -*-
"""Requirement -> technical spec (AI 提炼技术指标).

The user writes a requirement in natural language.  We map it to one of the circuit
templates (c1 amplifier / c2 band-pass / c3 low-pass) and extract target numbers.
An OpenAI-compatible LLM (DeepSeek / Qwen / GLM / Kimi / OpenAI, key from env) does the
extraction; a deterministic keyword/number parser is used as fallback (and in tests).
The resulting spec.json / opt_spec.json are rendered from the template so the numbers
always reference real measured metrics.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

import requests

PROVIDERS = {
    "deepseek": {"base_url": "https://api.deepseek.com", "api_key_env": "DEEPSEEK_API_KEY", "default_model": "deepseek-chat"},
    "dashscope": {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "api_key_env": "DASHSCOPE_API_KEY", "default_model": "qwen-plus"},
    "zhipu": {"base_url": "https://open.bigmodel.cn/api/paas/v4", "api_key_env": "ZHIPUAI_API_KEY", "default_model": "glm-4-flash"},
    "moonshot": {"base_url": "https://api.moonshot.cn/v1", "api_key_env": "MOONSHOT_API_KEY", "default_model": "moonshot-v1-8k"},
    "openai": {"base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY", "default_model": "gpt-4o-mini"},
}


def _local_config() -> Dict[str, Any]:
    """config.local.json (gitignored) may hold {"llm": {"provider", "api_key", "model"}}."""
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     "config.local.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f) or {}
    except Exception:  # noqa: BLE001
        return {}


def available_provider() -> Optional[Dict[str, str]]:
    """Provider: config.local.json llm.api_key first, else the first env key (DEEPSEEK_API_KEY ...)."""
    llm = _local_config().get("llm") or {}
    want = os.environ.get("AGENT_PROVIDER") or llm.get("provider")
    if llm.get("api_key") and (not want or want in PROVIDERS):
        name = want or "deepseek"
        p = PROVIDERS.get(name) or PROVIDERS["deepseek"]
        model = os.environ.get("AGENT_MODEL") or llm.get("model") or p["default_model"]
        return {"provider": name, "base_url": p["base_url"], "key": str(llm["api_key"]), "model": model}
    for name, p in PROVIDERS.items():
        if want and want != name:
            continue
        key = os.environ.get(p["api_key_env"])
        if key:
            model = os.environ.get("AGENT_MODEL") or p["default_model"]
            return {"provider": name, "base_url": p["base_url"], "key": key, "model": model}
    return None


# --------------------------------------------------------------------------- templates
TEMPLATES: Dict[str, Dict[str, Any]] = {
    "c1_ne5532_amp": {
        "case": "c1_ne5532_amp",
        "title": "NE5532 两级同相放大与输出链路",
        "keywords": ["放大", "同相", "增益", "输出链路", "ne5532", "运放", "amplifier", "gain"],
        "summary": "两级 NE5532 同相放大（每级 2 倍、总 4 倍），±12 V 供电，R5 47 Ω 输出隔离 + R6 10 kΩ 负载，C1/C2 100 nF 去耦。",
        "topology": "U1A 同相 2×（Rf1=Rg1=10 kΩ）→ U1B 同相 2×（Rf2=Rg2=10 kΩ）→ R5 47 Ω → R6 10 kΩ 负载；C1/C2 100 nF 分别对 VCC/VEE 去耦",
        "params": {"gain": 4.0, "bw_min": 200000.0, "vout_pp": 8.0, "offset_max": 0.05},
        "param_labels": {"gain": "总增益 (V/V)", "bw_min": "−3 dB 带宽下限 (Hz)",
                         "vout_pp": "输出峰峰值 (V)", "offset_max": "输出直流失调上限 (V)"},
        "kind": "amp",
        "cautions": [
            "去耦电容 C1/C2 必须靠近 U1 的 VCC（pin 8）/VEE（pin 4）放置，走线短而粗，否则高频增益会掉。",
            "输入信号幅度不要超过 ±1 V 峰值，否则输出在 ±12 V 轨附近削顶（仿真已按 1 V 峰值验证）。",
            "仿真使用行为级 NE5532 模型（GBW 10 MHz、SR 9 V/µs、Vos 0.5 mV、Rin 30 kΩ、Rout 30 Ω），不是 TI 官方 SPICE 模型；对失调/失真敏感时请用厂商模型复核。",
            "原理图尚未加输入/输出/电源连接器（J1/J2/J3），打板前需补上或改用焊盘/端子。",
            "电阻建议 0603 1% 薄膜，电容 100 nF 用 X7R；下单前核对封装、丝印与板厚（1.6 mm FR-4、1 oz 铜）。",
        ],
    },
    "c2_bpf_20k": {
        "case": "c2_bpf_20k",
        "title": "NE5532 MFB 二阶带通（20 kHz）",
        "keywords": ["带通", "带通滤波", "选频", "中心频率", "bandpass", "band-pass", "bpf", "q值"],
        "summary": "NE5532 多路反馈（MFB）二阶带通滤波器，中心频率 20 kHz、Q≈10、中心增益 1.0。",
        "topology": "MFB 二阶带通：IN → R5 → 节点 A；A → R7 → 虚地；A → C1 → 输出；输出 → C2 → 反相端；同相端接地；U1 另一单元未用（NC）",
        "params": {"f0": 20000.0, "q": 10.0, "gain": 1.0},
        "param_labels": {"f0": "中心频率 f0 (Hz)", "q": "品质因数 Q", "gain": "中心增益 (V/V)"},
        "kind": "bpf",
        "opt": {
            "params": {
                "R5": {"init": 80000, "min": 50000, "max": 120000, "step": 2000, "min_step": 25, "e96": True},
                "R7": {"init": 390, "min": 300, "max": 500, "step": 4, "min_step": 0.1, "e96": True},
                "R6": {"init": 160000, "min": 120000, "max": 220000, "step": 2000, "min_step": 25, "e96": True},
            },
            "max_iter": 150,
        },
        "cautions": [
            "带通中心频率对 R5/R7/R6 比值和 C1/C2 容差敏感：建议 C1/C2 用 1% C0G/NP0，电阻用 1%。",
            "C2（10 nF）容差是最敏感项（蒙特卡洛：±5% 时良率仅 ~87%）；换 ±2% C0G 后良率 100%。",
            "MFB 带通的虚地节点（U1 反相端）走线要短，避免寄生电容把 Q 拉低。",
            "仿真使用行为级 NE5532 模型（GBW 10 MHz、SR 9 V/µs），不是 TI 官方 SPICE 模型。",
            "原理图尚未加输入/输出/电源连接器，打板前需补上；下单前核对封装、丝印与板厚。",
        ],
    },
    "c3_sk_lpf_1k": {
        "case": "c3_sk_lpf_1k",
        "title": "NE5532 Sallen-Key 二阶低通（1 kHz）",
        "keywords": ["低通", "低通滤波", "滤波", "lowpass", "low-pass", "lpf", "抗混叠"],
        "summary": "NE5532 单位增益 Sallen-Key 二阶低通滤波器，−3 dB 截止频率约 648 Hz（自然频率 1.007 kHz，Q=0.5）。",
        "topology": "Sallen-Key 单位增益低通：IN → R1 → N1 → R2 → N2；N1 → C1 → OUT；N2 → C2 → GND；U1 同相端 = N2，反相端 = OUT（跟随器）；另一单元未用（NC）",
        "params": {"fc": 648.4, "gain": 1.0},
        "param_labels": {"fc": "−3 dB 截止频率 (Hz)", "gain": "通带增益 (V/V)"},
        "kind": "lpf",
        "cautions": [
            "单位增益 Sallen-Key 的 Q 固定为 0.5，−3 dB 点在 0.6436·f0；若需要更陡的过渡带需改拓扑或加级。",
            "截止频率最敏感器件是 C2（±5% 时容差良率约 87%）；对一致性有要求时换 ±2% C0G。",
            "R1/R2 建议 1% 金属膜，C1/C2 用 C0G/NP0；走线远离输入源。",
            "仿真使用行为级 NE5532 模型（GBW 10 MHz、SR 9 V/µs），不是 TI 官方 SPICE 模型。",
            "原理图尚未加输入/输出/电源连接器，打板前需补上；下单前核对封装、丝印与板厚。",
        ],
    },
}

MEASURE_ORDER = {
    "c1_ne5532_amp": ["gain_1k", "gain_db_1k", "bw3db", "vout_pp", "vout_offset", "vout_clip"],
    "c2_bpf_20k": ["f0", "q", "gain_20k", "peak_gain", "bw3db", "gain_2k", "gain_200k"],
    "c3_sk_lpf_1k": ["fc_3db", "gain_100", "gain_1k", "gain_10k"],
}


def template_list() -> List[Dict[str, Any]]:
    out = []
    for tid, t in TEMPLATES.items():
        out.append({"case": tid, "title": t["title"], "summary": t["summary"],
                    "params": t["params"], "param_labels": t["param_labels"],
                    "has_opt": bool(t.get("opt")), "keywords": t["keywords"]})
    return out


def _measures(case_id: str, cases_dir: str) -> Dict[str, Any]:
    p = os.path.join(cases_dir, case_id, "spec.json")
    spec = json.load(open(p, encoding="utf-8"))
    return spec["measures"]


def build_spec(template_id: str, params: Dict[str, float], cases_dir: str) -> Dict[str, Any]:
    """Render spec.json + opt_spec.json for the chosen template and target params."""
    t = TEMPLATES[template_id]
    p = dict(t["params"])
    for k, v in (params or {}).items():
        if k in p and isinstance(v, (int, float)):
            p[k] = float(v)
    measures = _measures(template_id, cases_dir)
    spec: Dict[str, Any] = {"case": template_id, "analyses": ["ac"], "measures": measures, "constraints": []}
    opt: Optional[Dict[str, Any]] = None
    kind = t["kind"]
    if kind == "amp":
        g = p["gain"]
        spec["analyses"] = ["ac", "tran"]
        spec["constraints"] = [
            f"gain_1k >= {g * 0.95:.6g} and gain_1k <= {g * 1.05:.6g}",
            f"bw3db >= {p['bw_min']:.6g}",
            f"vout_pp >= {p['vout_pp'] * 0.95:.6g} and vout_pp <= {p['vout_pp'] * 1.05:.6g}",
            f"abs(vout_offset) <= {p['offset_max']:.6g}",
            "vout_clip <= 0.001",
        ]
    elif kind == "bpf":
        f0, q, g = p["f0"], p["q"], p["gain"]
        spec["ac_cmd"] = "ac dec 2000 1000 200000"
        spec["constraints"] = [
            f"f0 >= {f0 * 0.99:.6g} and f0 <= {f0 * 1.01:.6g}",
            f"q >= {q * 0.95:.6g} and q <= {q * 1.05:.6g}",
            f"gain_20k >= {g * 0.98:.6g} and gain_20k <= {g * 1.02:.6g}",
        ]
        o = t["opt"]
        opt = {
            "case": template_id, "analyses": ["ac"],
            "params": o["params"],
            "objective": f"abs(f0 - {f0:.6g})/{f0:.6g} + abs(q - {q:.6g})/{q:.6g} + abs(gain_20k - {g:.6g})/{g:.6g}",
            "constraints": [], "max_iter": o.get("max_iter", 150),
        }
    elif kind == "lpf":
        fc, g = p["fc"], p["gain"]
        spec["constraints"] = [
            f"fc_3db >= {fc * 0.95:.6g} and fc_3db <= {fc * 1.05:.6g}",
            f"gain_100 >= {0.95 * g:.6g} and gain_100 <= {1.05 * g:.6g}",
        ]
    return {"spec": spec, "opt_spec": opt, "params": p}


# --------------------------------------------------------------------------- parsing
def _extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    i = text.find("{")
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[i:])
        return obj
    except Exception:
        return None


SYSTEM_PROMPT = """你是模拟电路设计助手。根据用户的中文需求，从下面的模板库中选择最匹配的一个电路模板，
并提炼/归一化技术指标（只允许修改模板给出的参数键，数值必须来自用户需求或保持默认）。
模板库：
{templates}

输出严格 JSON（不要 markdown 代码块）：
{{
  "template": "模板 case id",
  "title": "简洁中文标题",
  "summary": "一句话方案概述",
  "params": {{ "参数键": 数值, ... }},
  "description": "2-4 句电路方案说明：拓扑、工作原理、关键器件作用",
  "cautions": ["实物阶段注意事项 3-6 条，结合用户指标与本电路特点"]
}}
规则：
- params 只能包含所选模板的键；未提及的指标保持默认值；数值用基本单位（Hz、V、V/V）。
- 不要编造模板以外的拓扑；若需求与模板库明显不匹配（不是放大 / 带通 / 低通滤波这类电路），不要硬套模板，直接输出 {{"template": "none", "reason": "一句话说明为什么不匹配、需要什么电路"}}。
- cautions 要具体（去耦、容差、连接器、模型局限、下单核对等）。"""


def _llm_parse(text: str, prov: Dict[str, str]) -> Optional[Dict[str, Any]]:
    tdesc = "\n".join(
        f"- {tid}（{t['title']}）：{t['summary']}；参数键与默认值 {json.dumps(t['params'], ensure_ascii=False)}"
        for tid, t in TEMPLATES.items())
    payload = {
        "model": prov["model"], "temperature": 0, "max_tokens": 1000,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT.format(templates=tdesc)},
            {"role": "user", "content": text},
        ],
    }
    for attempt in range(2):
        try:
            r = requests.post(prov["base_url"].rstrip("/") + "/chat/completions",
                              headers={"Authorization": "Bearer " + prov["key"], "Content-Type": "application/json"},
                              json=payload, timeout=60)
            if r.status_code == 200:
                data = r.json()
                content = data["choices"][0]["message"]["content"]
                obj = _extract_json(content)
                if isinstance(obj, dict):
                    return obj
        except Exception:
            pass
        if attempt == 0:
            time.sleep(1.0)
    return None


NO_TEMPLATE_MSG = (
    "没有匹配到电路模板：Web 自动闭环目前只支持 3 个预置模板"
    "（NE5532 两级同相放大 / MFB 二阶带通 / Sallen-Key 二阶低通）。"
    "你的需求不属于这三类电路，不能自动仿真/优化/出报告；"
    "请改用「任意工程出 PCB」卡片给已有 .eprj3 原理图出板，或先在左侧下拉框手动选一个模板。"
)


class NoTemplateError(ValueError):
    """The requirement does not fit any circuit template in the library."""


def _rule_parse(text: str, force_tid: Optional[str] = None) -> Dict[str, Any]:
    low = text.lower()
    scores = {}
    for tid, t in TEMPLATES.items():
        s = 0
        for kw in t["keywords"]:
            if kw.lower() in low:
                s += 1
        scores[tid] = s
    if force_tid in TEMPLATES:
        tid = force_tid
    elif max(scores.values()) > 0:
        tid = max(scores, key=lambda k: scores[k])
    else:
        raise NoTemplateError(NO_TEMPLATE_MSG)
    t = TEMPLATES[tid]
    p = dict(t["params"])
    nums = [float(x) for x in re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)", text)]
    # gain like "4 倍" / "2x" / "增益 4"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:倍|x|X)", text) or re.search(r"增益\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)", text)
    if m and t["kind"] == "amp":
        p["gain"] = float(m.group(1))
    # frequency values: kHz / MHz / Hz
    def freqs() -> List[float]:
        out = []
        for val, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(k|K|M|m)?\s*Hz", text):
            v = float(val)
            if unit in ("k", "K"):
                v *= 1e3
            elif unit in ("M", "m"):
                v *= 1e6
            out.append(v)
        return out
    fs = freqs()
    if t["kind"] == "amp":
        if fs:
            p["bw_min"] = max(fs)
        # output peak-to-peak: "8V" / "±4V" / "输出 4V 峰值"
        mv = re.search(r"(?:输出|峰峰|pp|Vpp)[^\d]{0,6}(\d+(?:\.\d+)?)\s*V", text, re.I)
        if mv:
            p["vout_pp"] = float(mv.group(1))
    elif t["kind"] == "bpf":
        if fs:
            p["f0"] = fs[0]
        mq = re.search(r"[Qq]\s*(?:=|＝|为)?\s*(\d+(?:\.\d+)?)", text)
        if mq:
            p["q"] = float(mq.group(1))
        mg = re.search(r"增益\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)", text)
        if mg:
            p["gain"] = float(mg.group(1))
    elif t["kind"] == "lpf":
        if fs:
            p["fc"] = fs[0]
    return {"template": tid, "title": t["title"], "summary": t["summary"], "params": p,
            "description": t["topology"] + "。" + t["summary"], "cautions": list(t["cautions"])}


def parse_requirement(text: str, use_llm: bool = True, template: Optional[str] = None) -> Dict[str, Any]:
    """Natural language requirement -> {template, title, summary, params, description, cautions, source, model}.

    template: force one of TEMPLATES (UI dropdown); numbers in the text are still extracted for that template.
    Raises NoTemplateError when no template matches and none is forced (no silent fallback).
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("requirement text is empty")
    if template is not None and template not in TEMPLATES:
        template = None
    prov = available_provider() if use_llm else None
    obj = _llm_parse(text, prov) if prov else None
    if obj and obj.get("template") == "none" and not template:
        raise NoTemplateError("没有匹配到电路模板：" + str(obj.get("reason") or NO_TEMPLATE_MSG))
    if obj and obj.get("template") in TEMPLATES and (not template or obj.get("template") == template):
        tid = obj["template"]
        t = TEMPLATES[tid]
        params = dict(t["params"])
        for k, v in (obj.get("params") or {}).items():
            if k in params and isinstance(v, (int, float)) and v > 0:
                params[k] = float(v)
        cautions = [str(x) for x in (obj.get("cautions") or []) if str(x).strip()] or list(t["cautions"])
        return {"template": tid, "case": tid,
                "title": str(obj.get("title") or t["title"]),
                "summary": str(obj.get("summary") or t["summary"]),
                "params": params,
                "description": str(obj.get("description") or (t["topology"] + "。" + t["summary"])),
                "cautions": cautions, "source": "llm", "model": f"{prov['provider']}:{prov['model']}"}
    res = _rule_parse(text, force_tid=template)
    res.update({"case": res["template"], "source": "rules", "model": None})
    return res
