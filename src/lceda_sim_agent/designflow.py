# -*- coding: utf-8 -*-
"""Free-form AI circuit design stage for lceda-sim-agent.

requirement text -> LLM proposes a complete design (parts + nets + sources + measures + constraints)
-> resolve LCSC parts -> fast ngspice check on a synthetic Protel netlist -> on failure feed metrics /
errors back to the LLM -> revise -> repeat -> once constraints pass: build the real LCEDA project
(place LCSC parts + wire nets + NC + ERC + export netlist/BOM) and re-verify on the exported netlist.

The result is a normal case directory `cases/auto_<slug>/` (case.json / spec.json / netlist.net /
bom.csv / project/) that the existing agent pipeline (sim_base -> report -> approval -> verify -> pcb)
can consume unchanged.

Public API:
  design_case(requirement, cases_dir, runs_dir, run_dir=None, use_llm=True, max_iter=4, log=print)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from . import apply as ap
from . import reqspec
from .lceda import Lceda
from .netlist import parse_value
from .simrun import run_sim_case
from .util import dump_json

# 已知可仿真器件（值/MPN -> LCSC、仿真模型 MPN、封装）——其余器件走搜索 + 内联子电路模型
KNOWN_OPAMPS = {
    "NE5532": {"lcsc": "C7426", "mpn": "NE5532", "footprint": "SOIC-8", "kind": "opamp_dual"},
    "TL072": {"lcsc": "C529228", "mpn": "TL072", "footprint": "SOP-8", "kind": "opamp_dual"},
    "OP07": {"lcsc": "C4368533", "mpn": "OP07CCSA", "footprint": "SOIC-8", "kind": "opamp_single"},
}

EXAMPLE = {
    "name": "inv_lpf_1k",
    "title": "NE5532 反相一阶有源低通（增益 2，fc 1kHz）",
    "description": "NE5532 单位 A 构成反相一阶低通：R1=10k 输入，RF=20k 与 CF=7.96nF 并联反馈，通带增益 -RF/R1=-2（幅度 2），fc=1/(2π·RF·CF)=1kHz；单位 B 不用。",
    "requirements": {"gain": "2 @100Hz", "fc": "1kHz", "supply": "+/-12V", "offset": "<50mV"},
    "cautions": ["去耦电容靠近 U1 电源脚", "输入幅度 0.5V 峰值时输出约 0.7V 峰值，不削顶"],
    "parts": [
        {"ref": "U1", "kind": "opamp_dual", "value": "NE5532"},
        {"ref": "R1", "kind": "R", "value": "10k", "package": "0603"},
        {"ref": "RF", "kind": "R", "value": "20k", "package": "0603"},
        {"ref": "CF", "kind": "C", "value": "7.96nF", "package": "0603"},
        {"ref": "RL", "kind": "R", "value": "10k", "package": "0603"},
    ],
    "nets": {
        "U1": {"1": "OUT", "2": "INN", "3": "GND", "8": "VCC", "4": "VEE"},
        "R1": {"1": "IN", "2": "INN"},
        "RF": {"1": "INN", "2": "OUT"},
        "CF": {"1": "INN", "2": "OUT"},
        "RL": {"1": "OUT", "2": "GND"},
    },
    "sources": [
        {"ref": "VCC", "pos": "VCC", "neg": "0", "spec": "DC 12"},
        {"ref": "VEE", "pos": "VEE", "neg": "0", "spec": "DC -12"},
        {"ref": "VIN", "pos": "IN", "neg": "0", "spec": "DC 0 AC 1 SIN(0 0.5 1k)"},
    ],
    "analyses": ["ac", "tran"],
    "measures": {
        "gain_100": {"analysis": "ac", "vector": "OUT", "fn": "gain_at", "freq": 100},
        "gain_1k": {"analysis": "ac", "vector": "OUT", "fn": "gain_at", "freq": 1000},
        "fc_3db": {"analysis": "ac", "vector": "OUT", "fn": "fc_3db", "band": [10, 1e6]},
        "vout_pp": {"analysis": "tran", "vector": "OUT", "fn": "pp", "window": [0.001, 0.003]},
        "vout_mean": {"analysis": "tran", "vector": "OUT", "fn": "mean", "window": [0.001, 0.003]},
        "vout_max": {"analysis": "tran", "vector": "OUT", "fn": "max", "window": [0.001, 0.003]},
        "vout_min": {"analysis": "tran", "vector": "OUT", "fn": "min", "window": [0.001, 0.003]},
        "clip": {"analysis": "tran", "vector": "OUT", "fn": "clip_frac", "level": 10.5, "window": [0.001, 0.003]},
    },
    "constraints": ["gain_100 >= 1.9 and gain_100 <= 2.1", "fc_3db >= 900 and fc_3db <= 1100",
                    "vout_pp >= 1.3 and vout_pp <= 1.6", "abs(vout_mean) <= 0.05", "clip <= 0.0"],
}

SYSTEM_PROMPT = """你是资深模拟电路设计工程师，要把用户的自然语言需求变成一份可直接仿真、建图、出 PCB 的电路设计。
只输出一个 JSON 对象（不要 markdown 代码块、不要解释文字），结构：
{{name, title, description, requirements, cautions, parts, nets, sources, analyses, measures, constraints, models?}}

一、parts（器件清单）
- 每个器件：{{"ref","kind","value","package"?,"lcsc"?,"search"?,"model"?,"rating"?}}
- 降额与成本：电容请带 "rating"（耐压，如 "25V"），接电源轨的电容耐压至少取供电电压的 2 倍（如 ±12V → ≥25V，5V → ≥16V）；
  电阻功率按封装降额 50% 使用（0603≈0.1W、0805≈0.125W、1206≈0.25W；可用 "rating":"0.25W" 覆盖），
  接电源轨的电阻/分压/限流电阻先按 V²/R 估最坏功耗，超过封装额定一半就换更大封装或加大阻值；
  电阻/电容优先用 0603/0805 常用封装并尽量复用同一料号；控制器件总数与总面积（能合并就合并，避免无谓堆料）；
  用户给出成本/预算上限时，按常用基础库料号（0603 阻容 ~0.01-0.02 元、运放 ~0.5-0.8 元）控制 BOM 成本（系统会按立创实时单价 1-999 片档核算器件成本）。
- 已验证可直接仿真的器件（推荐）：
  * kind "R"/"C"/"L"：value 用 10k / 4.7k / 100nF / 10nF / 10uH 等（不带 Ω/F/H 后缀也可），package 默认 "0603"；
    值尽量取 E24/E96 标准值（立创库能搜到）；理论算出 7.96nF 这类非标值时，改用 8.2nF 或用两个标准值并联/串联，不要直接写非标值；
    封装优先 "0603" / "0805"（常用基础库、好贴片、成本低），除非用户明确要求小型化，不要用 0402/0201；
    阻容感尽量复用同一料号（减少 BOM 行数、降低贴片换料成本）；
  * kind "opamp_dual"：value "NE5532" 或 "TL072"（双运放，引脚：1=OUTA 2=INA- 3=INA+ 4=V- 5=INB+ 6=INB- 7=OUTB 8=V+）；不用的单元不要连引脚（会自动 NC）；
  * kind "opamp_single"：value "OP07"（单运放，引脚：2=IN- 3=IN+ 4=V- 6=OUT 7=V+）。
- 其它任意器件（NE555、比较器、三极管、MOS、专用 IC 等）：kind 写 "custom"，value 写型号，search 写立创搜索词（如 "NE555 DIP-8" 或 "1N4148 SOD-123"），
  并在顶层 models 里给出 SPICE 子电路：{{"U2": {{"model": "NE555", "pins": ["1","2","3","4","5","6","7","8"], "text": ".subckt NE555 1 2 3 4 5 6 7 8\\n...\\n.ends"}}}}
  要求：pins 按子电路端口顺序列出器件引脚号；text 里 .subckt 的端口顺序与 pins 一致；器件必须是立创库真实存在的料号（search 能搜到），
  search 写清型号+封装（如 "NE555 DIP-8"、"1N4148 SOD-123"），不要给不存在的 lcsc 编号（给了也会被校验并回退搜索）；
  没有可靠模型时优先用上面的运放/阻容感实现同等功能。器件总数尽量精简（成本/面积意识），够用即可。

二、nets（连接表）：{{"REF": {{"引脚号": "网络名"}}}}，引脚号是字符串；每个器件的每个已用引脚都要列出。
  供电网络名用大写 VCC / VEE / GND / VOUT 等，信号网络用大写字母数字；GND 表示地（仿真里映射到 0）。

三、sources（仿真电源/激励，仅用于仿真，不占 PCB 器件）：
  [{{"ref":"VCC","pos":"VCC","neg":"0","spec":"DC 12"}}, {{"ref":"VEE","pos":"VEE","neg":"0","spec":"DC -12"}},
   {{"ref":"VIN","pos":"IN","neg":"0","spec":"DC 0 AC 1 SIN(0 0.5 1k)"}}]
  - AC 幅值必须为 1（这样 AC 指标直接等于增益）；瞬态输入幅度在 SIN(0 VIN FREQ) 里设，VIN 取期望输出峰峰值的一半；
  - 单电源设计就用一个 VCC 源 + 偏置网络（如 VCC/2 分压）；注意直流工作点：输入信号源 DC 为 0，
    反相/同相输入一般要经隔直电容耦合到偏置点，反馈网络接输出到反相端，否则输入直流 0 会通过电阻把输出拉到饱和；
    仿真后务必检查 vout_mean 是否等于期望静态工作点。
  - 多级放大 / 同相放大：每一级运放都必须有完整的负反馈网络（OUT→Rf→INN，INN→Rg→GND 或隔直），
    增益 = 1 + Rf/Rg（同相）或 -Rf/Rg（反相）；双电源时同相端经电阻接 GND 即可，反相端不能悬空；
    级间必须连接：后级同相输入端要接到前级输出（如第一级 OUT=MID → 第二级 INP=MID），每级输入不能只接一个到地的偏置电阻；
    不要用正反馈或开环接法，否则输出会饱和在电源轨（vout_pp≈0、gain≈0）或恒为 0。

四、analyses / measures / constraints
- analyses: ["ac","tran"]（可只用一个）。
- measures: 指标名 → {{"analysis","vector","fn",...参数}}；vector 写节点名（如 "OUT"，会自动加 v()）。
  可用 fn：AC: gain_at{{freq}}(线性幅度), db_at{{freq}}, phase_at{{freq}}, peak_gain/peak_db/peak_freq/fc_3db/bw3db{{band:[lo,hi]}}, value_at{{freq}}；
  注意：gain_at / peak_gain 返回的是**线性幅度（恒为正）**，反相放大 -10 倍时 gain_1k ≈ +10；约束应写 abs(gain_1k - 10) < 0.5（不要写 gain_1k < -9 或 abs(gain_1k + 10)），反相可用 phase_at 接近 ±180° 单独约束（可选）。
  TRAN: value_at{{t}}, mean, rms, pp, amplitude, min, max, clip_frac{{level}}, 可选 window:[t0,t1]（默认最后 20%）。
  clip_frac 的 level 取输出轨限（±12V 运放取 10.5，单电源 5V 运放取 3.5）。
  注意：TRAN 的 window 必须覆盖整数个信号周期（1kHz → window 取 [0.001,0.003] 等 1ms 的整数倍），否则 mean/rms 会混入半周期残余造成假失调。
- constraints: Python 风格布尔表达式数组（可用 abs()/min()/max()），必须覆盖用户需求里所有可量化指标（增益/带宽/截止频率/Q/输出幅度/失调/不削顶/占空比等）。
- 可选的 ac_cmd / tran_cmd：如 "ac dec 200 10 1Meg"、"tran 1u 3m"（默认 ac dec 100 10 10Meg、tran 1u 3m）。
- 不要为了过关放宽约束；约束必须来自用户需求。

五、迭代
若用户消息给出上一轮的仿真指标 / 未通过约束 / 错误（含建图失败、搜索不到料号等），请针对性修改（值、参数、拓扑、模型、分析或约束写法），输出完整的新 JSON。

示例（仅示意结构，内容按用户需求重新设计）：
{example}
"""


# --------------------------------------------------------------------------- LLM
def _extract_json(text: str) -> Optional[Any]:
    if not text:
        return None
    s = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", s, re.S)
    if m:
        s = m.group(1).strip()
    try:
        return json.loads(s)
    except Exception:
        pass
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(s[i:j + 1])
        except Exception:
            return None
    return None


def _chat_json(messages: List[Dict[str, str]], timeout: int = 150) -> Dict[str, Any]:
    prov = reqspec.available_provider()
    if not prov:
        raise RuntimeError("no LLM API key in environment (set DEEPSEEK_API_KEY etc.)")
    payload: Dict[str, Any] = {
        "model": prov["model"], "messages": messages, "temperature": 0.2,
        "max_tokens": 6000, "response_format": {"type": "json_object"},
    }
    last = None
    for attempt in range(3):
        try:
            r = requests.post(prov["base_url"].rstrip("/") + "/chat/completions",
                              headers={"Authorization": "Bearer " + prov["key"], "Content-Type": "application/json"},
                              json=payload, timeout=timeout)
            if r.status_code == 200:
                content = r.json()["choices"][0]["message"]["content"]
                obj = _extract_json(content)
                if isinstance(obj, dict):
                    obj["_model"] = f"{prov['provider']}:{prov['model']}"
                    return obj
                last = f"LLM returned non-JSON: {content[:200]!r}"
            else:
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code == 400 and "response_format" in payload:
                    payload.pop("response_format", None)
                    continue
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"LLM call failed ({prov['provider']}:{prov['model']}): {last}")


# --------------------------------------------------------------------------- schema
def _slug(text: str) -> str:
    s = re.sub(r"[^0-9A-Za-z_]+", "_", text or "").strip("_").lower()
    return s[:32] or "circuit"


def _kind_of(part: Dict[str, Any]) -> str:
    k = str(part.get("kind") or "").strip()
    if k in ("R", "C", "L", "opamp_dual", "opamp_single", "custom"):
        return k
    ref = str(part.get("ref") or "").upper()
    val = str(part.get("value") or "").upper()
    if ref.startswith("R"):
        return "R"
    if ref.startswith("C"):
        return "C"
    if ref.startswith("L"):
        return "L"
    if any(val.startswith(x) for x in ("NE5532", "TL072", "TL082", "LM358", "LM2904")):
        return "opamp_dual"
    if val.startswith("OP07"):
        return "opamp_single"
    return "custom"


def _sanitize(obj: Dict[str, Any], requirement: str, price_map: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    obj = dict(obj or {})
    name = _slug(obj.get("name") or "circuit")
    if name.startswith("auto_"):
        name = name[5:]
    obj["name"] = name
    obj["title"] = str(obj.get("title") or name)
    obj["description"] = str(obj.get("description") or "")
    obj["requirements"] = obj.get("requirements") if isinstance(obj.get("requirements"), dict) else {}
    obj["cautions"] = [str(x) for x in (obj.get("cautions") or []) if str(x).strip()]
    parts = obj.get("parts")
    if not isinstance(parts, list) or not parts:
        raise ValueError("parts is empty")
    out_parts: List[Dict[str, Any]] = []
    warns: List[str] = []
    seen = set()
    for i, p in enumerate(parts):
        if not isinstance(p, dict):
            raise ValueError(f"parts[{i}] is not an object")
        ref = str(p.get("ref") or "").strip().upper()
        if not ref:
            raise ValueError(f"parts[{i}] has no ref")
        if ref in seen:
            raise ValueError(f"duplicate ref {ref}")
        seen.add(ref)
        kind = _kind_of(p)
        q = dict(p)
        q["ref"] = ref
        q["kind"] = kind
        q["value"] = str(q.get("value") or "").strip()
        if kind in ("R", "C", "L"):
            q["package"] = str(q.get("package") or "0603").strip()
            if not q["value"]:
                raise ValueError(f"{ref}: value is required")
            pkg_norm = q["package"].upper().replace(" ", "")
            if pkg_norm not in ("0603", "0805", "1206"):
                warns.append(f"{ref}: 使用非常用封装 {q['package']}（建议 0603/0805/1206，贴片与成本更友好）")
        elif kind in ("opamp_dual", "opamp_single"):
            if not q["value"]:
                raise ValueError(f"{ref}: opamp value is required")
        elif kind == "custom":
            if not q["value"]:
                raise ValueError(f"{ref}: custom part needs a value/part number")
            if not q.get("search") and not q.get("lcsc"):
                warns.append(f"{ref}: custom 器件未给 search 搜索词，可能无法匹配立创料号")
        out_parts.append(q)
    if len(out_parts) > 25:
        warns.append(f"器件总数 {len(out_parts)} 个偏多（成本/面积/焊接复杂度），建议精简")
    obj["parts"] = out_parts
    obj["design_warnings"] = warns
    refs = {p["ref"] for p in out_parts}

    nets = obj.get("nets")
    if not isinstance(nets, dict) or not nets:
        raise ValueError("nets is empty")
    out_nets: Dict[str, Dict[str, str]] = {}
    for ref, pins in nets.items():
        ref = str(ref).strip().upper()
        if ref not in refs:
            raise ValueError(f"nets refers to unknown part {ref}")
        if not isinstance(pins, dict):
            raise ValueError(f"nets[{ref}] must be an object pin->net")
        m: Dict[str, str] = {}
        for pin, net in pins.items():
            net = str(net or "").strip()
            if net:
                m[str(pin).strip()] = net
        if m:
            out_nets[ref] = m
    missing = refs - set(out_nets)
    if missing:
        raise ValueError("parts without any net: " + ", ".join(sorted(missing)))
    obj["nets"] = out_nets

    sources = obj.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources is missing (need simulation supplies/input, e.g. VCC/VEE/VIN)")
    out_src = []
    for s in sources:
        if not isinstance(s, dict) or not s.get("ref") or not s.get("pos") or not s.get("spec"):
            raise ValueError("each source needs ref/pos/neg/spec")
        out_src.append({"ref": str(s["ref"]), "pos": str(s["pos"]), "neg": str(s.get("neg") or "0"),
                        "spec": str(s["spec"])})
    obj["sources"] = out_src

    analyses = obj.get("analyses") or ["ac", "tran"]
    analyses = [a for a in analyses if a in ("ac", "tran")]
    if not analyses:
        raise ValueError("analyses must include ac and/or tran")
    obj["analyses"] = analyses
    measures = obj.get("measures")
    if not isinstance(measures, dict) or not measures:
        raise ValueError("measures is missing")
    for mname, m in measures.items():
        if not isinstance(m, dict) or m.get("analysis") not in analyses or not m.get("fn"):
            raise ValueError(f"measure {mname} needs analysis ({analyses}) and fn")
    obj["measures"] = measures
    cons = obj.get("constraints")
    if not isinstance(cons, list) or not cons:
        raise ValueError("constraints must be a non-empty list")
    obj["constraints"] = [str(x) for x in cons]

    # inline SPICE models for custom parts
    models_in = obj.get("models") if isinstance(obj.get("models"), dict) else {}
    dm: Dict[str, Any] = {}
    for p in out_parts:
        if p["kind"] != "custom":
            continue
        m = p.get("model") or models_in.get(p["ref"]) or models_in.get(p["value"])
        if not isinstance(m, dict) or not m.get("model") or not m.get("pins") or not m.get("text"):
            raise ValueError(f"{p['ref']}: custom part needs model {{name, pins, text}} (SPICE .subckt) in models")
        dm[p["ref"]] = {"model": str(m["model"]), "pins": [str(x) for x in m["pins"]], "text": str(m["text"])}
    obj["device_models"] = dm
    obj["_requirement"] = requirement

    # ---- budget & derating estimates (M7) ----
    pkg_area = {"0201": 0.6, "0402": 1.0, "0603": 1.6, "0805": 2.5, "1206": 4.0, "1210": 6.0,
                "SOT-23": 6.0, "SOD-123": 3.0, "SOIC-8": 25.0, "SOP-8": 25.0, "DIP-8": 50.0,
                "SOIC-14": 40.0, "SOIC-16": 45.0}
    area = 0.0
    for p in out_parts:
        if p["kind"] in ("R", "C", "L"):
            area += pkg_area.get(str(p.get("package") or "0603").upper().replace(" ", ""), 2.0)
        elif p["kind"] in ("opamp_dual", "opamp_single"):
            area += 25.0
        else:
            area += 20.0
    budget = 300.0
    m = re.search(r"(?:面积|板面积|尺寸)[^0-9]{0,8}(\d+(?:\.\d+)?)\s*(?:mm2|mm²|平方毫米)", requirement or "", re.I)
    if m:
        try:
            budget = float(m.group(1))
        except Exception:  # noqa: BLE001
            pass
    if area > budget:
        warns.append(f"预估器件总面积约 {area:.0f} mm²，超过预算 {budget:g} mm²（建议精简器件或改用更小封装）")
    # supply rails from DC sources
    rails: Dict[str, float] = {}
    for s in out_src:
        mm = re.search(r"\bDC\s*(-?\d+(?:\.\d+)?)", s.get("spec") or "", re.I)
        if mm:
            v = abs(float(mm.group(1)))
            if v >= 1.5:
                rails[s["pos"]] = max(rails.get(s["pos"], 0.0), v)
                if s.get("neg") and s["neg"] != "0":
                    rails[s["neg"]] = max(rails.get(s["neg"], 0.0), v)
    vmax = max(rails.values()) if rails else 0.0
    if vmax > 0:
        for p in out_parts:
            if p["kind"] != "C":
                continue
            nets = set((out_nets.get(p["ref"]) or {}).values())
            on_rail = any(n in rails for n in nets)
            if not on_rail:
                continue
            rating = str(p.get("rating") or "").strip()
            rm = re.search(r"(\d+(?:\.\d+)?)\s*V", rating, re.I)
            if rm:
                rv = float(rm.group(1))
                if rv < 2.0 * vmax - 1e-6:
                    warns.append(f"{p['ref']}（{p['value']}）耐压 {rv:g}V 不足：电源轨 {vmax:g}V 建议 ≥ {2 * vmax:g}V")
            else:
                warns.append(f"{p['ref']}（{p['value']}）接电源轨但未标注耐压 rating（建议 ≥ {2 * vmax:g}V）")

    # ---- M7: resistor power derating (worst-case V^2/R vs 50% of package rating) ----
    r_power = {"0201": 0.05, "0402": 0.0625, "0603": 0.1, "0805": 0.125, "1206": 0.25,
               "1210": 0.33, "2010": 0.75, "2512": 1.0}
    signed: Dict[str, float] = {}
    for s in out_src:
        mm = re.search(r"\bDC\s*(-?\d+(?:\.\d+)?)", s.get("spec") or "", re.I)
        if mm:
            v = float(mm.group(1))
            if abs(v) >= 1.5:
                signed[s["pos"]] = v
    max_r_p, max_r_ref = 0.0, ""
    for p in out_parts:
        if p["kind"] != "R":
            continue
        pkg = str(p.get("package") or "0603").upper().replace(" ", "")
        prated = r_power.get(pkg, 0.1)
        rr = re.search(r"(\d+(?:\.\d+)?)\s*W", str(p.get("rating") or ""), re.I)
        if rr:
            try:
                prated = float(rr.group(1))
            except Exception:  # noqa: BLE001
                pass
        rv = parse_value(p.get("value") or "")
        if not rv or rv <= 0:
            continue
        v_nets = [signed[n] for n in (out_nets.get(p["ref"]) or {}).values() if n in signed]
        if not v_nets:
            continue
        vdrop = abs(v_nets[0] - v_nets[1]) if len(v_nets) >= 2 else abs(v_nets[0])
        if vdrop <= 0:
            continue
        pwr = vdrop * vdrop / rv
        if pwr > max_r_p:
            max_r_p, max_r_ref = pwr, p["ref"]
        if pwr > 0.5 * prated + 1e-12:
            warns.append(f"{p['ref']}（{p['value']}，{pkg or '0603'} 额定 {prated:g}W）最坏功耗约 {pwr * 1000:.0f}mW，"
                         f"超过 50% 降额限值 {prated * 500:.0f}mW（建议加大阻值或换 0805/1206）")

    # ---- M7: BOM cost estimate (live LCSC price when price_map has the code, else table) ----
    r_cost = {"0201": 0.004, "0402": 0.006, "0603": 0.01, "0805": 0.015, "1206": 0.03, "1210": 0.05, "2512": 0.12}
    c_cost = {"0201": 0.01, "0402": 0.012, "0603": 0.02, "0805": 0.03, "1206": 0.08, "1210": 0.12}
    l_cost = {"0201": 0.15, "0402": 0.2, "0603": 0.3, "0805": 0.35, "1206": 0.6}
    cost = 0.0
    live_priced = 0
    for p in out_parts:
        k = p["kind"]
        pkg = str(p.get("package") or "0603").upper().replace(" ", "")
        pm_ent = (price_map or {}).get(str(p.get("lcsc") or "").strip().upper())
        if pm_ent and pm_ent.get("rmb") is not None:
            try:
                cost += float(pm_ent["rmb"])
                live_priced += 1
                continue
            except Exception:  # noqa: BLE001
                pass
        if k == "R":
            unit = r_cost.get(pkg, 0.01)
        elif k == "C":
            unit = c_cost.get(pkg, 0.02)
            cr = re.search(r"(\d+(?:\.\d+)?)\s*V", str(p.get("rating") or ""), re.I)
            if cr and float(cr.group(1)) >= 25:
                unit *= 1.4   # 25V+ 0603 (X7R) is a bit pricier
        elif k == "L":
            unit = l_cost.get(pkg, 0.3)
        elif k == "opamp_dual":
            unit = 0.5 if str(p.get("value")).upper().startswith("TL") else 0.8
        elif k == "opamp_single":
            unit = 0.8
        else:
            unit = 0.8
        cost += unit
    bom_cost = round(cost, 2)
    all_live = live_priced > 0 and live_priced == len(out_parts)
    if live_priced:
        cost_note = (f"立创实时单价 1-999 档（USD×7.2 折算，{live_priced}/{len(out_parts)} 个料号命中"
                     + ("，非实时报价" if not all_live else "，仅含器件不含贴片/运费") + "）")
    else:
        cost_note = "估算（1-10 片散买量级经验单价，非实时报价）"
    cb = re.search(r"(?:成本|预算|价格|bom)\D{0,6}?(?:≤|<=|小于|低于|不超过|控制在|预算为?|为)?\s*(\d+(?:\.\d+)?)\s*(?:元|块|rmb)", requirement or "", re.I)
    if cb:
        try:
            cbudget = float(cb.group(1))
            if bom_cost > cbudget:
                warns.append(f"预估 BOM 成本约 {bom_cost:.2f} 元，超过预算 {cbudget:g} 元（建议精简器件/换基础库常用料号）")
        except Exception:  # noqa: BLE001
            pass

    # ---- power rail current estimate (feeds PCB power-net width via IPC-2221) ----
    # Deterministic upper bound from the design itself: op-amp quiescent current per amplifier
    # (datasheet-class mA values) + resistors that touch a rail (|V|/R to ground, or |V1-V2|/R
    # between rails; a resistor to a signal/bias node is counted conservatively as V/R), then
    # x1.5 headroom for load / dynamic current.
    _iq_ma = (("NE5532", 10.0), ("TL072", 2.5), ("OP07", 1.5))
    _gnd_names = ("0", "GND", "AGND", "DGND", "VSS")
    signed_rails: Dict[str, float] = {}
    for s in out_src:
        mm = re.search(r"\bDC\s*(-?\d+(?:\.\d+)?)", s.get("spec") or "", re.I)
        if mm:
            sv = float(mm.group(1))
            if abs(sv) >= 1.5:
                signed_rails[s["pos"]] = sv
                if s.get("neg") and s["neg"] != "0":
                    signed_rails[s["neg"]] = sv
    rail_cur: Dict[str, float] = {}
    if rails:
        for net, v in rails.items():
            if str(net).strip().upper() in _gnd_names:
                continue
            ia = 0.0
            for p in out_parts:
                pins = out_nets.get(p["ref"]) or {}
                pn = [str(x) for x in pins.values()]
                k = p["kind"]
                if k in ("opamp_dual", "opamp_single"):
                    if net in pn:
                        val = str(p.get("value") or "").upper()
                        iq = next((q for kk, q in _iq_ma if val.startswith(kk)), 3.0)
                        ia += (2 if k == "opamp_dual" else 1) * iq / 1000.0
                elif k == "R" and net in pn and len(pn) >= 2:
                    rv = parse_value(p.get("value") or "")
                    if not rv or rv <= 0:
                        continue
                    other = [x for x in pn if x != net]
                    is_gnd = all(str(x).strip().upper() in _gnd_names for x in other)
                    if is_gnd:
                        ia += v / rv
                    elif len(other) == 1 and other[0] in rails:
                        ia += abs(signed_rails.get(net, v)
                                  - signed_rails.get(other[0], rails[other[0]])) / rv
                    else:
                        ia += v / rv
            rail_cur[net] = round(ia * 1.5, 3)

    obj["estimate"] = {"parts": len(out_parts), "area_mm2": round(area, 1), "area_budget_mm2": budget,
                       "supply_v": vmax, "max_resistor_power_w": round(max_r_p, 4),
                       "max_resistor_power_ref": max_r_ref, "bom_cost_rmb": bom_cost,
                       "bom_cost_note": cost_note,
                       "bom_cost_source": "live" if live_priced else "table",
                       "bom_cost_live_parts": live_priced,
                       "rail_currents_a": {k: v for k, v in rail_cur.items() if v > 0}}
    return obj


# --------------------------------------------------------------------------- LCSC resolve
def _candidate_score(c: Dict[str, Any], query: str = "", package: str = "") -> float:
    """Rank LCSC candidates: package match > basic/preferred library > common size > keyword overlap."""
    score = 0.0
    fp = str(c.get("footprint") or "").upper()
    pk = (package or "").upper().replace(" ", "")
    if pk and pk in fp:
        score += 30.0
    if any(x in fp for x in ("0603", "0805", "1206")):
        score += 6.0
    if "0402" in fp or "0201" in fp:
        score -= 4.0
    cls = str(c.get("cls") or "").lower()
    if any(h in cls for h in ("basic", "preferred", "基础", "常用")):
        score += 10.0
    text = (str(c.get("name") or "") + " " + str(c.get("description") or "")).upper()
    for tok in re.findall(r"[A-Z0-9]+", (query or "").upper()):
        if len(tok) >= 2 and tok in text:
            score += 2.0
    return score


def _pick_candidate(query: str, cands: List[Dict[str, Any]], package: str = "") -> Optional[Dict[str, Any]]:
    good = [c for c in (cands or []) if c.get("lcsc") and c.get("footprint")]
    if not good:
        return None
    good.sort(key=lambda c: _candidate_score(c, query, package), reverse=True)
    return good[0]


def resolve_parts(parts: List[Dict[str, Any]], log=print) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Fill lcsc/footprint/mpn/description for every part; returns (parts, unresolved messages).

    LLM-supplied LCSC ids are validated against the LCEDA device library (existence + footprint);
    invalid ones are dropped and fall back to library search.  Every part records lcsc_source
    ("llm" / "builtin" / "search").
    """
    unresolved: List[str] = []
    queries: List[str] = []

    # 1) validate LCSC ids already given by the LLM
    given: Dict[str, List[Dict[str, Any]]] = {}
    for p in parts:
        if p.get("lcsc"):
            lid = str(p["lcsc"]).strip().upper()
            p["lcsc"] = lid
            p.setdefault("lcsc_source", "llm")
            given.setdefault(lid, []).append(p)
    if given:
        res: Any = {}
        lc = None
        sid = None
        try:
            lc = Lceda()
            sid = lc.open(None, headless=True)
            res = lc.invoke_file(sid, "probe_lcsc.js", {"ids": list(given.keys())}, timeout_ms=240000)
        except Exception as e:  # noqa: BLE001
            log(f"[design] LCSC validation skipped: {e}")
        finally:
            if sid and lc:
                lc.close(sid, destroy=True)
        if isinstance(res, dict):
            for lid, plist in given.items():
                info = res.get(lid) or {}
                if info.get("ok"):
                    for p in plist:
                        p["footprint"] = p.get("footprint") or info.get("footprint") or ""
                        p["mpn"] = p.get("mpn") or info.get("name") or p["value"]
                        p["description"] = p.get("description") or info.get("description") or ""
                        p["lcsc_cls"] = info.get("cls") or p.get("lcsc_cls") or ""
                else:
                    for p in plist:
                        log(f"[design] LCSC {lid} for {p['ref']} invalid ({info.get('error')}); falling back to search")
                        p["lcsc_invalid"] = lid
                        for k in ("lcsc", "footprint", "mpn", "description", "lcsc_source", "lcsc_cls"):
                            p.pop(k, None)

    # 2) builtin opamps / collect search queries
    for p in parts:
        if p.get("lcsc"):
            p.setdefault("footprint", p.get("footprint") or "")
            p.setdefault("mpn", p.get("mpn") or p["value"])
            continue
        val = p["value"].upper()
        if p["kind"] in ("opamp_dual", "opamp_single"):
            for k, info in KNOWN_OPAMPS.items():
                if val.startswith(k):
                    p.update({"lcsc": info["lcsc"], "mpn": info["mpn"], "footprint": info["footprint"],
                              "lcsc_source": "builtin"})
                    break
            if p.get("lcsc"):
                continue
        if p["kind"] in ("R", "C", "L"):
            q = f"{p['value']} {p.get('package') or '0603'}"
        elif p.get("search"):
            q = str(p["search"])
        else:
            q = p["value"]
        p["_query"] = q
        if q not in queries:
            queries.append(q)
    if queries:
        lc = Lceda()
        sid = None
        try:
            sid = lc.open(None, headless=True)
            res = lc.invoke_file(sid, "probe_search.js", {"queries": queries, "limit": 8}, timeout_ms=240000)
        finally:
            if sid:
                lc.close(sid, destroy=True)
    else:
        res = {}
    for p in parts:
        if p.get("lcsc"):
            continue
        q = p.pop("_query", "")
        cands = res.get(q) if isinstance(res, dict) else None
        if not isinstance(cands, list):
            unresolved.append(f"{p['ref']}（{p['value']}）：立创库搜索失败或未初始化（{cands}）")
            continue
        c = _pick_candidate(q, cands, p.get("package") or "")
        if not c:
            unresolved.append(f"{p['ref']}（{p['value']}，搜索词 {q!r}）：立创库没有搜到带封装的器件")
            continue
        p["lcsc"] = c["lcsc"]
        p["footprint"] = c.get("footprint") or ""
        p["mpn"] = c.get("name") or p["value"]
        p["description"] = c.get("description") or ""
        p["lcsc_source"] = "search"
        p["lcsc_cls"] = c.get("cls") or ""
    return parts, unresolved


# --------------------------------------------------------------------------- netlist / case
def synthetic_netlist(parts: List[Dict[str, Any]], nets: Dict[str, Dict[str, str]]) -> str:
    """Protel2-style netlist from design parts+nets (fast path before the real LCEDA build)."""
    lines: List[str] = []
    for p in parts:
        lines += ["[", "DESIGNATOR", p["ref"],
                  "Manufacturer Part", str(p.get("mpn") or p.get("value") or ""),
                  "Supplier Part", str(p.get("lcsc") or ""),
                  "Footprint", str(p.get("footprint") or ""),
                  "Value", str(p.get("value") or ""),
                  "Description", str(p.get("description") or ""), "]"]
    netmap: Dict[str, List[str]] = {}
    for ref, pins in nets.items():
        for pin, net in pins.items():
            netmap.setdefault(str(net), []).append(f"{ref}-{pin} {ref}{pin} Passive")
    for net, members in netmap.items():
        lines += ["(", net] + members + [")"]
    return "\n".join(lines) + "\n"


def _expand_placements(parts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """parts -> LCEDA placement entries (dual opamps get unit 1 + unit 2 at separate grid slots)."""
    slots: List[Tuple[str, str, int]] = []
    for p in parts:
        if p["kind"] == "opamp_dual":
            slots.append((p["ref"], p["lcsc"], 1))
            slots.append((p["ref"], p["lcsc"], 2))
        else:
            slots.append((p["ref"], p["lcsc"], 1))
    out = []
    for i, (ref, lcsc, unit) in enumerate(slots):
        col, row = i % 4, i // 4
        e: Dict[str, Any] = {"ref": ref, "lcsc": lcsc, "x": 400 + col * 220, "y": 180 + row * 170, "unit": unit}
        out.append(e)
    return out


def build_case_project(case: Dict[str, Any], cases_dir: str, log=print) -> Dict[str, Any]:
    """Create/rebuild the LCEDA project for a designed case and export netlist.net + bom.csv."""
    case_id = case["id"]
    case_dir = os.path.join(cases_dir, case_id)
    os.makedirs(case_dir, exist_ok=True)
    eprj = ap.eprj_path(case)
    existing = os.path.exists(eprj)
    lc = Lceda()
    sid = None
    try:
        sid = lc.open(eprj if existing else None, headless=True)
        if existing:
            lc.activate(sid, timeout_ms=120000)
            clear = lc.invoke_file(sid, "clear_schematic.js")
        else:
            clear = {"create": lc.invoke_file(sid, "create_project.js", {
                "friendly": case["friendly"], "name": case["name"],
                "description": case.get("description", ""),
            }, timeout_ms=180000)}
        placed = lc.invoke_file(sid, "place_components.js", {"parts": case["parts"]}, timeout_ms=240000)
        wired = lc.invoke_file(sid, "wire_nets.js", {"nets": case["nets"], "len": 30}, timeout_ms=180000)
        wired_pins = {ref: [str(p) for p in pins.keys()] for ref, pins in case["nets"].items()}
        nc = lc.invoke_file(sid, "nc_pins.js", {"wired": wired_pins}, timeout_ms=120000)
        lc.save(sid)
        erc = lc.invoke_file(sid, "check_erc.js", timeout_ms=120000)
        nl = lc.invoke_file(sid, "export_netlist.js", {"name": case_id}, timeout_ms=120000)
        bom = lc.invoke_file(sid, "export_bom.js", {"name": "BOM"}, timeout_ms=120000)
    finally:
        if sid:
            lc.close(sid, destroy=True)
    with open(os.path.join(case_dir, "netlist.net"), "w", encoding="utf-8", newline="\n") as f:
        f.write(nl.get("text") or "")
    with open(os.path.join(case_dir, "bom.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write(bom.get("text") or "")
    bom_text = bom.get("text") or ""
    bom_lines = [ln for ln in bom_text.strip().splitlines() if ln.strip()]
    bom_check: Dict[str, Any] = {"rows": max(0, len(bom_lines) - 1), "missing_supplier": []}
    if bom_lines:
        header = [h.strip() for h in bom_lines[0].split("\t")]
        try:
            i_des = header.index("Designator")
            i_sup = header.index("Supplier Part")
            for ln in bom_lines[1:]:
                cells = ln.split("\t")
                des = cells[i_des].strip() if i_des < len(cells) else ""
                sup = cells[i_sup].strip() if i_sup < len(cells) else ""
                if not sup:
                    bom_check["missing_supplier"].append(des or "?")
        except ValueError:
            bom_check["error"] = "BOM 表头缺少 Designator / Supplier Part 列"
    if bom_check["missing_supplier"]:
        log("[design] BOM warning: missing LCSC supplier part for " + ", ".join(bom_check["missing_supplier"][:10]))
    summary = {"case": case_id, "steps": {"clear": clear, "place": {"count": placed.get("count")},
                                           "wire": wired, "nc": nc, "erc": erc},
               "netlist_chars": len(nl.get("text") or ""),
               "bom_rows": bom_check["rows"], "bom_check": bom_check}
    dump_json(os.path.join(case_dir, "build.json"), summary)
    try:
        src = ap.project_dir(case)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(case_dir, "project"), dirs_exist_ok=True)
    except Exception as e:  # noqa: BLE001
        log(f"[design] project mirror skipped: {e}")
    return summary


# --------------------------------------------------------------------------- feedback
def _diagnose_hints(metrics: Dict[str, Any], constraints: List[Dict[str, Any]]) -> List[str]:
    """Heuristic hints for common design mistakes, derived from the failed constraints + metrics."""
    hints: List[str] = []
    failed = [str(c.get("expr") or "") for c in (constraints or []) if not c.get("passed")]
    if not failed:
        return hints
    vm = metrics.get("vout_mean")
    g1 = metrics.get("gain_1k")
    if any(("vout_mean" in e or "mean" in e or "offset" in e) for e in failed):
        hints.append("直流工作点不对：单电源电路要用分压给同相端提供 VCC/2 偏置（并加旁路电容）；反相放大时输入信号"
                     "必须先串联隔直电容再接输入电阻（IN → C → R1 → INN），不要把电容并联在电阻两端"
                     "（并联不能隔直，输入源 DC=0 会把输出拉到饱和）。")
    if any("gain" in e for e in failed) and isinstance(g1, (int, float)) and abs(g1) < 0.1:
        hints.append("增益接近 0 通常是输出已饱和或输入被直流通路拉死：检查隔直电容是否串联在信号路径、"
                     "反馈电阻是否接在 INN→OUT、同相端偏置是否正确。")
    vpp = metrics.get("vout_pp")
    if isinstance(vm, (int, float)) and isinstance(vpp, (int, float)) and abs(vm) > 1.0 and abs(vpp) < 1e-3:
        hints.append(f"输出恒定在 {vm:.2f} V（交流幅度≈0），运放已直流饱和：逐级检查负反馈网络——每级都必须是 OUT→Rf→INN、"
                     "INN→Rg→GND（或隔直）构成负反馈，增益=1+Rf/Rg（同相）或 -Rf/Rg（反相）；"
                     "双电源时同相端经电阻接 GND 即可，反相端不要悬空；确认反馈电阻确实接到输出端而不是接到电源/地。")
    if isinstance(vm, (int, float)) and isinstance(vpp, (int, float)) and abs(vm) <= 1.0 and abs(vpp) < 1e-3:
        hints.append("输出恒为 0（无交流信号）：信号链断开——多级电路的后级同相输入端必须接到前级输出（如 MID→INP2），"
                     "不能只接一个到地的偏置电阻；确认输入源 IN 经电阻/隔直接到第一级输入，反馈分压接地端正确。")
    if any(("mean" in e or "offset" in e) for e in failed) and isinstance(vpp, (int, float)) and vpp > 0.01:
        hints.append("vout_mean 超限但输出有交流信号：多半是 TRAN 平均窗口未覆盖整数个信号周期，或隔直电容 RC 时间常数太大导致瞬态未稳定。"
                     "窗口长度取 k/f_signal（如 1kHz 取 [0.001,0.003]，650Hz 取 2 个周期 [0.001,0.004077]）；"
                     "隔直电容取小一些（如 100nF×10k=1ms），必要时用 tran_cmd 延长仿真（如 'tran 1u 50m'）并把窗口移到后段。")
    if any(("fc" in e or "3db" in e or "cutoff" in e or "bw" in e or "band" in e) for e in failed):
        hints.append("截止频率/带宽不达标：一阶 RC 截止频率 f_c = 1/(2πRC)；Sallen-Key 二阶 f_c = 1/(2π√(R1·R2·C1·C2))（C1 为反馈电容 N1→OUT，C2 为对地电容 INP→GND），"
                     "且 Q = √(R1R2C1C2)/(C2(R1+R2))；增益 1、等值 R 时要平坦（Butterworth）应取 C1≈2·C2（Q≈0.707），若 C1≈C2 则 Q≈0.5 会过阻尼使 -3dB 频率偏低。"
                     "调整方法：按 目标fc/当前fc 的比例同时缩放 C1、C2（当前 fc 偏高就增大电容，偏低就减小电容），并保持 C1≈2·C2。"
                     "例：目标 650Hz、R=10k、C1≈2C2 → C2≈17nF、C1≈34nF（可取 C1=33n、C2=18n 或 C1=22n、C2=10n 得 fc≈665Hz）。")
    # sign / magnitude sanity for gain constraints
    if any("gain" in e for e in failed) and isinstance(g1, (int, float)) and g1 > 0.1:
        hints.append("增益约束检查：gain_at 返回正幅度（反相放大 -10 倍实测也是 +10），请确认约束写的是 abs(gain_1k - 目标绝对值)，"
                     "不要写成 gain_1k < 0 或 abs(gain_1k + 10)。")
    if any(("vout_pp" in e or "pp" in e) for e in failed) and isinstance(vpp, (int, float)):
        hints.append("vout_pp 不达标：先确认约束是否把截止频率处（-3dB，增益≈0.707）的输出当成通带幅度了——"
                     "如输入 0.5V 峰值、fc=650Hz 时输出峰峰值约 0.5×0.707×2≈0.707V，vout_pp 约束应写 0.6–0.8 而不是 0.9–1.1；"
                     "通带增益 1 应约束低频 gain_100≈1；或者把 TRAN 输入测试频率放到通带内（如 100Hz）再约束 vout_pp≈2×输入峰值。")
    return hints


def _netlist_hints(obj: Dict[str, Any]) -> List[str]:
    """Structural hints from the design's own nets (e.g. a multi-stage op-amp whose 2nd input is not driven)."""
    hints: List[str] = []
    nets = obj.get("nets") or {}
    parts = {p["ref"]: p for p in (obj.get("parts") or []) if isinstance(p, dict) and p.get("ref")}
    # net -> list of (ref, pin)
    conns: Dict[str, List[Tuple[str, str]]] = {}
    for ref, pins in nets.items():
        if not isinstance(pins, dict):
            continue
        for pin, net in pins.items():
            if net:
                conns.setdefault(str(net), []).append((str(ref), str(pin)))
    # shorted / half-connected two-pin parts
    for ref, p in parts.items():
        if p.get("kind") not in ("R", "C", "L"):
            continue
        pins = nets.get(ref) or {}
        a, b = pins.get("1"), pins.get("2")
        if a and b and a == b:
            hints.append(f"结构检查：{ref}（{p.get('value')}）两端都接在同一个网络 {a}，相当于被短路。"
                         "请把它接到两个不同网络（如输入电阻一端接输入或隔直后节点、另一端接 INN；反馈电阻一端接 INN、一端接 OUT）。")
        elif not (a and b):
            hints.append(f"结构检查：{ref}（{p.get('value')}）只连接了一个引脚（{a or b or '无'}），另一个引脚悬空，请补齐两个引脚的 nets。")
    # op-amp negative feedback missing: output and inverting input have no component path between them
    edges: set = set()
    for ref, p in parts.items():
        if p.get("kind") in ("R", "C", "L"):
            pins = nets.get(ref) or {}
            a, b = pins.get("1"), pins.get("2")
            if a and b and a != b:
                edges.add(tuple(sorted((str(a), str(b)))))
    for ref, p in parts.items():
        pins = nets.get(ref) or {}
        units = []
        if p.get("kind") == "opamp_dual":
            units = [("A", "1", "2", "3"), ("B", "7", "6", "5")]
        elif p.get("kind") == "opamp_single":
            units = [("", "6", "2", "3")]
        for uname, po, pi, pp in units:
            if not any(k in pins for k in (po, pi, pp)):
                continue
            out_n, inn_n = pins.get(po), pins.get(pi)
            if not out_n or not inn_n:
                hints.append(f"结构检查：{ref}{uname} 的输出/反相输入端没有接入网络（OUT={out_n or '未连'}，IN-={inn_n or '未连'}），"
                             "请补齐：OUT 接输出节点，IN- 接反馈网络（增益 1 跟随器时 IN- 直接与 OUT 同网络）。")
                continue
            if out_n == inn_n:
                continue
            if tuple(sorted((str(out_n), str(inn_n)))) in edges:
                continue
            hints.append(f"结构检查：{ref}{uname} 的输出（{out_n}）与反相输入端 IN-（{inn_n}）之间没有负反馈通路。"
                         f"增益 1 的跟随器/Sallen-Key 应把 IN- 直接接到 OUT（同一网络 {out_n}）；"
                         f"增益>1 时应在 OUT→IN- 之间接反馈电阻 Rf，并在 IN-→GND 接 Rg。")

    # two-stage dual op-amp: unit B input not driven by unit A output
    for ref, p in parts.items():
        if p.get("kind") != "opamp_dual":
            continue
        pins = nets.get(ref) or {}
        out_a, inp_b, inn_b, out_b = pins.get("1"), pins.get("5"), pins.get("6"), pins.get("7")
        if not (out_a and inp_b and inn_b and out_b):
            continue
        if inp_b == out_a:
            continue
        # is inp_b driven by anything other than a single resistor to GND?
        others = [(r, pn) for (r, pn) in conns.get(inp_b, []) if r != ref]
        driven = False
        for r, pn in others:
            rp = nets.get(r) or {}
            other_nets = [str(v) for k, v in rp.items() if k != pn]
            if any(v and v.upper() not in ("GND", "0") for v in other_nets):
                driven = True
        if not driven:
            hints.append(f"结构检查：{ref} 第二级的同相输入端（5 脚，当前网络 {inp_b}）只接了到地的偏置电阻，没有信号输入。"
                         f"请把 {ref} 的 5 脚接到第一级输出网络 {out_a}；6 脚（IN-）经 Rg 接地、7 脚（OUT）经 Rf 回到 6 脚（增益=1+Rf/Rg）。")
    return hints


def _feedback(it: int, metrics: Dict[str, Any], constraints: List[Dict[str, Any]], error: Optional[str],
              extra_hints: Optional[List[str]] = None) -> str:
    lines = [f"第 {it} 轮验证未通过。"]
    if error:
        lines.append("错误：" + error)
    if constraints:
        lines.append("约束检查：")
        for c in constraints:
            ok = "PASS" if c.get("passed") else "FAIL"
            lines.append(f"- {c.get('expr')} -> {ok}")
    if metrics:
        slim = {k: (round(v, 6) if isinstance(v, (int, float)) else v) for k, v in metrics.items()}
        lines.append("实测指标：" + json.dumps(slim, ensure_ascii=False))
    for h in _diagnose_hints(metrics, constraints):
        lines.append("排查提示：" + h)
    for h in (extra_hints or []):
        lines.append("排查提示：" + h)
    lines.append("请分析原因并修正设计（可改元件值/拓扑/模型/分析设置），使全部约束通过；只输出完整的新 JSON，不要解释。")
    return "\n".join(lines)


# --------------------------------------------------------------------------- main
def design_case(requirement: str, cases_dir: str, runs_dir: str, run_dir: Optional[str] = None,
                use_llm: bool = True, max_iter: int = 5, log=print,
                seed: Optional[Dict[str, Any]] = None, seed_id: Optional[str] = None) -> Dict[str, Any]:
    """Free-form design loop -> creates cases/auto_<slug>/ ready for the existing agent pipeline.

    seed: optional cached design (from template_cache.seed_design) used as a starting point; the
    LLM may keep its topology and change values, or redesign freely when the new requirement differs.
    """
    t0 = time.time()
    cases_dir = os.path.abspath(cases_dir)
    runs_dir = os.path.abspath(runs_dir)
    req = (requirement or "").strip()
    if not req:
        raise ValueError("requirement is empty")
    if not use_llm:
        raise RuntimeError("free-form design needs an LLM (use_llm=True)")
    system = SYSTEM_PROMPT.format(example=json.dumps(EXAMPLE, ensure_ascii=False))
    messages: List[Dict[str, str]] = [
        {"role": "system", "content": system},
        {"role": "user", "content": "需求：" + req},
    ]
    if seed:
        messages.append({"role": "user", "content": (
            "已有一个此前用户确认过的同类电路设计（模板 " + str(seed_id or "") + "），可作为起点："
            "优先沿用其拓扑与思路，按新需求修改元件值/参数/指标约束；若新需求与它差异较大，也可重新设计。"
            "已有设计 JSON：\n" + json.dumps(seed, ensure_ascii=False))})
    history: List[Dict[str, Any]] = []
    final_obj: Optional[Dict[str, Any]] = None
    passed = False
    last_error: Optional[str] = None
    self_cases: set = set()
    created_dirs: List[str] = []
    last_case_id: Optional[str] = None

    for it in range(1, max_iter + 1):
        log(f"[design] iteration {it}/{max_iter}: asking LLM for a circuit design ...")
        try:
            obj = _chat_json(messages)
        except Exception as e:  # noqa: BLE001
            last_error = f"LLM error: {e}"
            history.append({"i": it, "error": last_error})
            break
        model = obj.pop("_model", None)
        try:
            obj = _sanitize(obj, req)
        except Exception as e:  # noqa: BLE001
            last_error = f"design schema error: {e}"
            history.append({"i": it, "error": last_error})
            log("[design] " + last_error)
            messages.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
            messages.append({"role": "user", "content": f"上一轮输出不合法：{e}。请修正后输出完整的新 JSON。"})
            continue
        # resolve LCSC ids
        try:
            parts, unresolved = resolve_parts(obj["parts"], log=lambda *a, **k: None)
        except Exception as e:  # noqa: BLE001
            last_error = f"part lookup error: {e}"
            history.append({"i": it, "error": last_error})
            log("[design] " + last_error)
            messages.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
            messages.append({"role": "user", "content": f"立创料号解析失败：{e}。请检查器件值/搜索词后输出完整的新 JSON。"})
            continue
        if unresolved:
            last_error = "无法解析器件料号：" + "；".join(unresolved)
            history.append({"i": it, "error": last_error})
            log("[design] " + last_error)
            messages.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
            messages.append({"role": "user", "content": _feedback(it, {}, [], last_error, _netlist_hints(obj))})
            continue
        obj["parts"] = parts

        base_id = f"auto_{obj['name']}"
        case_id = base_id
        k = 2
        while case_id not in self_cases and os.path.exists(os.path.join(cases_dir, case_id, "case.json")):
            case_id = f"{base_id}_{k}"
            k += 1
        if case_id not in self_cases and not os.path.exists(os.path.join(cases_dir, case_id)):
            created_dirs.append(case_id)
        self_cases.add(case_id)
        last_case_id = case_id
        case: Dict[str, Any] = {
            "id": case_id, "title": obj["title"], "friendly": f"Auto {case_id}", "name": obj["name"],
            "description": obj["description"], "auto_designed": True,
            "parts": _expand_placements(parts), "nets": obj["nets"],
            "targets": obj["requirements"], "cautions": obj["cautions"],
            "notes": "AI free-form design (lceda-sim-agent designflow)",
        }
        case_dir = os.path.join(cases_dir, case_id)
        os.makedirs(case_dir, exist_ok=True)
        dump_json(os.path.join(case_dir, "case.json"), case)
        spec: Dict[str, Any] = {
            "case": case_id, "analyses": obj["analyses"], "measures": obj["measures"],
            "constraints": obj["constraints"], "sources": obj["sources"],
        }
        if obj.get("ac_cmd"):
            spec["ac_cmd"] = obj["ac_cmd"]
        if obj.get("tran_cmd"):
            spec["tran_cmd"] = obj["tran_cmd"]
        if obj.get("device_models"):
            spec["device_models"] = obj["device_models"]
        spec_path = os.path.abspath(os.path.join(case_dir, "spec.json"))
        dump_json(spec_path, spec)

        # fast simulation on the synthetic netlist
        metrics: Dict[str, Any] = {}
        cons: List[Dict[str, Any]] = []
        error: Optional[str] = None
        try:
            text = synthetic_netlist(parts, obj["nets"])
            res = run_sim_case(case_id, cases_dir, runs_dir, spec_name=spec_path, netlist_text=text,
                               tag=f"design{it}")
            metrics, cons = res["metrics"], res["constraints"]
            passed = bool(res["passed"])
        except Exception as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"
        npass = sum(1 for c in cons if c.get("passed"))
        log(f"[design] iteration {it}: " + (f"constraints {npass}/{len(cons)} passed" if cons else f"error: {error}"))
        for c in cons:
            if not c.get("passed"):
                log(f"[design]   FAIL {c.get('expr')}")

        if passed:
            # build the real LCEDA schematic and re-verify on the exported netlist
            log("[design] constraints passed; building LCEDA schematic ...")
            try:
                build = build_case_project(case, cases_dir, log=log)
                log(f"[design] placed={build['steps']['place']['count']} stubs={build['steps']['wire'].get('stubs')} "
                    f"erc={build['steps']['erc'].get('violations')} netlist={build['netlist_chars']} chars")
                real = run_sim_case(case_id, cases_dir, runs_dir, spec_name=spec_path, tag=f"design_real{it}")
                metrics, cons = real["metrics"], real["constraints"]
                passed = bool(real["passed"])
                error = None if passed else "LCEDA 导出的真实网表仿真未全部通过"
                rec = {"i": it, "passed": sum(1 for c in cons if c.get("passed")), "total": len(cons),
                       "all_ok": passed, "metrics": metrics, "constraints": cons, "built": True,
                       "build": {"placed": build["steps"]["place"]["count"], "erc": build["steps"]["erc"],
                                 "netlist_chars": build["netlist_chars"]}}
            except Exception as e:  # noqa: BLE001
                error = f"LCEDA build failed: {type(e).__name__}: {e}"
                passed = False
                rec = {"i": it, "error": error, "metrics": metrics, "constraints": cons}
            history.append(rec)
            if passed:
                final_obj = obj
                final_obj["_model"] = model
                break
            log(f"[design] real-netlist check failed: {error}")
            messages.append({"role": "assistant", "content": json.dumps({k: v for k, v in obj.items() if not k.startswith("_")}, ensure_ascii=False)})
            messages.append({"role": "user", "content": _feedback(it, metrics, cons, error, _netlist_hints(obj))})
            continue

        history.append({"i": it, "passed": npass, "total": len(cons), "all_ok": False,
                        "metrics": metrics, "constraints": cons, "error": error})
        last_error = error or "constraints not met"
        messages.append({"role": "assistant", "content": json.dumps(obj, ensure_ascii=False)})
        messages.append({"role": "user", "content": _feedback(it, metrics, cons, error, _netlist_hints(obj))})

    if not passed or final_obj is None:
        for cid in created_dirs:
            try:
                shutil.rmtree(os.path.join(cases_dir, cid), ignore_errors=True)
            except Exception:  # noqa: BLE001
                pass
        raise RuntimeError("free-form design failed within max_iter: " + (last_error or "constraints not met")
                           + " | last metrics: " + json.dumps(history[-1].get("metrics") or history[-1], ensure_ascii=False)[:400])

    # live LCSC unit prices for the BOM cost estimate (best effort, disk-cached, offline-safe;
    # falls back to the experience price table inside _sanitize when nothing is returned)
    try:
        from . import pricing as _pricing
        _pm = _pricing.lookup_lcsc_prices([p.get("lcsc") for p in (final_obj.get("parts") or [])],
                                          log=lambda *a, **k: None)
        if _pm:
            final_obj = _sanitize(final_obj, req, price_map=_pm)
            log(f"[design] live LCSC prices: {len(_pm)} codes -> bom_cost_rmb="
                f"{final_obj['estimate'].get('bom_cost_rmb')} ({final_obj['estimate'].get('bom_cost_note')})")
    except Exception as _e:  # noqa: BLE001
        log(f"[design] price lookup skipped: {_e}")

    case_id = last_case_id or f"auto_{final_obj['name']}"
    case_dir = os.path.join(cases_dir, case_id)
    result = {
        "case": case_id, "title": final_obj["title"], "description": final_obj["description"],
        "cautions": final_obj["cautions"], "requirements": final_obj["requirements"],
        "spec_path": os.path.abspath(os.path.join(case_dir, "spec.json")), "model": final_obj.get("_model"),
        "based_on": seed_id if seed else None,
        "iterations": history, "parts": [{k: p.get(k) for k in ("ref", "kind", "value", "lcsc", "lcsc_source", "mpn", "footprint")} for p in final_obj["parts"]],
        "nets": final_obj["nets"], "sources": final_obj["sources"], "measures": final_obj["measures"],
        "constraints": final_obj["constraints"], "seconds": round(time.time() - t0, 1),
        "design_warnings": final_obj.get("design_warnings") or [],
        "estimate": final_obj.get("estimate") or {},
    }
    if run_dir:
        dump_json(os.path.join(run_dir, "design.json"), result)
    log(f"[design] done: case={case_id} iterations={len(history)} seconds={result['seconds']}")
    return result
