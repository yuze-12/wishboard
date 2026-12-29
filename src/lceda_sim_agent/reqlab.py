# -*- coding: utf-8 -*-
"""需求具体化（clarification）链条。

模糊需求 → LLM 逐项推导参数并给出默认假设/待确认问题 → 用户接受或修改
→ 产出完整 refined_requirement → 交给现有 agentflow.run_agent 设计流程。

本模块不执行 EDA/仿真；只负责会话、结构化规格和校验。
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

import requests

from . import reqspec

MAX_ROUNDS = 8

SYSTEM_PROMPT = """你是资深硬件需求分析师。任务是在电路设计开始前，把用户的模糊需求具体化为一份可执行、可仿真、可出 PCB 的电路规格。

规则：
1. 即使需求很模糊，也必须先给出一份完整、可落地的默认方案，不能只反问不设计。选简单、低成本、常用器件、容易验证的方案。
2. 下游设计流程当前重点支持模拟/混合电路（电阻、电容、电感、NE5532/TL072/OP07 运放，以及可内联 SPICE 子电路的自定义 IC）。如果需求偏数字或时序（例如交通灯、计数器、定时器），请优先给出用 555 定时器 + 基础逻辑/计数分配器件实现的最小演示版规格，明确范围、时序与假设，不要承诺 MCU 固件、无线、手机 App 等当前不包含的内容。
3. 所有缺失参数都要给出合理默认值并列入 assumptions；尽量覆盖：供电电压、信号/接口电平、关键电气或时序指标（增益/带宽/频率/占空比/周期/电流等）、输出负载、器件清单或拓扑方向、约束与验证方式、不包含内容。
   out_of_scope 只列当前平台确实不做的内容（如 MCU 固件、无线通信、手机 App、车辆检测、结构外壳，以及明确不需要的功能）；不要把“PCB 布局、自动布线、BOM、Gerber、制造包、原理图回写”列为不包含，这些是后续已有流程的交付物。
4. questions 给 1–3 个最有价值的确认问题；每题 2–4 个选项，必须同时给 default（用户不回答时采用的默认值）。若需求已经非常明确，questions 可以是 0–1 个。
5. refined_requirement 必须是一段完整、具体、可直接交给下游电路设计 Agent 的中文需求，把所有已定参数写清楚；不要出现“可能/大约/待定”等模糊词。
6. 只输出一个 JSON 对象，不要 markdown 代码块，不要解释文字。

JSON 结构：
{
  "title": "简短方案标题",
  "clarity": "vague 或 clear",
  "summary": "一句话方案摘要",
  "spec": {
    "function": "功能说明",
    "supply": "供电方案",
    "topology": "推荐拓扑与核心器件",
    "key_parameters": [
      {"name": "参数名", "value": "数值", "unit": "单位", "rationale": "为什么取这个值"}
    ],
    "interfaces": "输入/输出/连接器",
    "assumptions": ["默认假设1", "默认假设2"],
    "out_of_scope": ["本次不包含1"]
  },
  "questions": [
    {"id": "q1", "question": "问题", "options": ["选项A", "选项B"], "default": "选项A"}
  ],
  "refined_requirement": "完整、具体的一段中文电路需求"
}
"""


def _clean_str(v: Any, limit: int = 1200) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        v = "；".join(_clean_str(x, limit) for x in v if x is not None)
    if isinstance(v, dict):
        v = json.dumps(v, ensure_ascii=False, default=str)
    return str(v).strip()[:limit]


def _clean_list(v: Any, limit: int = 12, item_limit: int = 400) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x.strip() for x in re.split(r"[\n；;]+", v) if x.strip()]
    if not isinstance(v, (list, tuple)):
        v = [v]
    out: List[str] = []
    for x in v[:limit]:
        s = _clean_str(x, item_limit)
        if s:
            out.append(s)
    return out


def _normalize_questions(raw: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for q in raw[:3]:
        if isinstance(q, str):
            q = {"question": q}
        if not isinstance(q, dict):
            continue
        text = _clean_str(q.get("question") or q.get("q") or q.get("prompt"), 300)
        if not text:
            continue
        raw_opts = q.get("options") if isinstance(q.get("options"), list) else []
        opts: List[str] = []
        for o in raw_opts[:4]:
            if isinstance(o, dict):
                s = _clean_str(o.get("label") or o.get("value") or o.get("text"), 160)
            else:
                s = _clean_str(o, 160)
            if s and s not in opts:
                opts.append(s)
        default = _clean_str(q.get("default"), 160)
        if opts and default not in opts:
            default = opts[0]
        out.append({
            "id": f"q{len(out) + 1}",
            "question": text,
            "options": opts,
            "default": default,
        })
    return out


def normalize_proposal(raw: Any, requirement: str = "") -> Dict[str, Any]:
    """Validate / clean an LLM proposal into a stable schema."""
    if not isinstance(raw, dict):
        raise ValueError("需求具体化结果不是 JSON 对象")
    spec_in = raw.get("spec") if isinstance(raw.get("spec"), dict) else {}
    if not spec_in:
        # tolerate flat fields
        spec_in = {k: raw.get(k) for k in ("function", "supply", "topology", "interfaces", "assumptions", "out_of_scope") if k in raw}

    params_out: List[Dict[str, str]] = []
    params_in = spec_in.get("key_parameters")
    if isinstance(params_in, dict):
        params_in = [{"name": k, "value": v} for k, v in params_in.items()]
    if isinstance(params_in, list):
        for p in params_in[:16]:
            if isinstance(p, str):
                params_out.append({"name": p[:80], "value": "", "unit": "", "rationale": ""})
            elif isinstance(p, dict):
                name = _clean_str(p.get("name") or p.get("key") or p.get("label"), 80)
                if not name:
                    continue
                params_out.append({
                    "name": name,
                    "value": _clean_str(p.get("value") if p.get("value") is not None else p.get("target"), 120),
                    "unit": _clean_str(p.get("unit"), 24),
                    "rationale": _clean_str(p.get("rationale") or p.get("why") or p.get("note"), 240),
                })

    title = _clean_str(raw.get("title") or raw.get("name"), 80) or (requirement[:24] + "（规格草案）")
    clarity = _clean_str(raw.get("clarity"), 16).lower()
    if clarity not in ("vague", "clear"):
        clarity = "vague"
    spec = {
        "function": _clean_str(spec_in.get("function") or spec_in.get("description"), 800),
        "supply": _clean_str(spec_in.get("supply") or spec_in.get("power"), 300),
        "topology": _clean_str(spec_in.get("topology") or spec_in.get("architecture"), 600),
        "key_parameters": params_out,
        "interfaces": _clean_str(spec_in.get("interfaces") or spec_in.get("io"), 400),
        "assumptions": _clean_list(spec_in.get("assumptions"), 12, 300),
        "out_of_scope": _clean_list(spec_in.get("out_of_scope") or spec_in.get("not_included"), 8, 240),
    }
    refined = _clean_str(raw.get("refined_requirement") or raw.get("requirement"), 2000)
    if len(refined) < 8:
        bits = [requirement.strip()] if requirement.strip() else []
        for label, key in (("功能", "function"), ("供电", "supply"), ("拓扑", "topology"), ("接口", "interfaces")):
            if spec.get(key):
                bits.append(f"{label}：{spec[key]}")
        if params_out:
            bits.append("关键参数：" + "；".join(
                f"{p['name']}={p['value']}{p['unit']}" if p.get('value') else p['name'] for p in params_out))
        if spec["assumptions"]:
            bits.append("默认假设：" + "；".join(spec["assumptions"]))
        refined = "；".join(b for b in bits if b)
    return {
        "title": title,
        "clarity": clarity,
        "summary": _clean_str(raw.get("summary"), 500),
        "spec": spec,
        "questions": _normalize_questions(raw.get("questions")),
        "refined_requirement": refined,
        "_model": _clean_str(raw.get("_model"), 120),
    }


def _extract_json(text: str) -> Optional[Any]:
    if not text:
        return None
    s = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", s, re.S)
    if m:
        s = m.group(1).strip()
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        pass
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        try:
            return json.loads(s[i:j + 1])
        except Exception:  # noqa: BLE001
            return None
    return None


def _call_llm(requirement: str, feedback: str = "", previous: Optional[Dict[str, Any]] = None,
              timeout: int = 120) -> Dict[str, Any]:
    prov = reqspec.available_provider()
    if not prov:
        raise RuntimeError("未配置 LLM API key，无法进行需求具体化；请配置 config.local.json 的 llm 段或 DEEPSEEK_API_KEY")
    user_bits = [f"用户原始需求：{requirement}"]
    if previous:
        prev_brief = {k: previous.get(k) for k in ("title", "clarity", "summary", "spec", "questions", "refined_requirement")}
        user_bits.append("上一版规格 JSON：\n" + json.dumps(prev_brief, ensure_ascii=False))
    if feedback and feedback.strip():
        user_bits.append("用户反馈 / 修改要求：\n" + feedback.strip())
        user_bits.append("请吸收用户反馈，输出修订后的完整 JSON（保持同一结构）。")
    else:
        user_bits.append("请输出完整 JSON。")
    payload: Dict[str, Any] = {
        "model": prov["model"],
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "\n\n".join(user_bits)}],
        "temperature": 0.2,
        "max_tokens": 3500,
        "response_format": {"type": "json_object"},
    }
    last = ""
    for attempt in range(3):
        try:
            r = requests.post(
                prov["base_url"].rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + prov["key"], "Content-Type": "application/json"},
                json=payload, timeout=timeout,
            )
            if r.status_code == 200:
                content = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
                obj = _extract_json(content)
                if isinstance(obj, dict):
                    obj["_model"] = f"{prov['provider']}:{prov['model']}"
                    return obj
                last = f"LLM 返回非 JSON：{content[:200]!r}"
            else:
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code == 400 and "response_format" in payload:
                    payload.pop("response_format", None)
                    continue
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
        if attempt < 2:
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"需求具体化调用失败（{prov['provider']}:{prov['model']}）：{last}")


def propose_spec(requirement: str, feedback: str = "", previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    raw = _call_llm(requirement, feedback=feedback, previous=previous)
    return normalize_proposal(raw, requirement)


# ------------------------------------------------------------------ sessions
def clarify_dir(runs_dir: str) -> str:
    return os.path.join(runs_dir, "clarify")


def _session_path(clarify_id: str, runs_dir: str) -> str:
    cid = str(clarify_id or "").strip()
    if not re.fullmatch(r"clarify_[0-9_]+", cid):
        raise ValueError("invalid clarify_id")
    return os.path.join(clarify_dir(runs_dir), cid + ".json")


def load_session(clarify_id: str, runs_dir: str) -> Dict[str, Any]:
    p = _session_path(clarify_id, runs_dir)
    if not os.path.isfile(p):
        raise FileNotFoundError("clarify session not found")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save_session(sess: Dict[str, Any], runs_dir: str) -> None:
    d = clarify_dir(runs_dir)
    os.makedirs(d, exist_ok=True)
    p = _session_path(sess["clarify_id"], runs_dir)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(sess, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def start_or_revise(requirement: str = "", feedback: str = "", clarify_id: Optional[str] = None,
                    runs_dir: str = "runs") -> Dict[str, Any]:
    """Create a clarification session or revise its proposal with user feedback."""
    feedback = (feedback or "").strip()
    if clarify_id:
        sess = load_session(clarify_id, runs_dir)
        if not feedback:
            return sess
        if sess.get("round", 1) >= MAX_ROUNDS:
            raise RuntimeError(f"需求讨论已达上限 {MAX_ROUNDS} 轮，请直接确认当前规格或修改原需求重新开始")
        proposal = propose_spec(sess["original_requirement"], feedback=feedback, previous=sess.get("proposal"))
        sess["round"] = int(sess.get("round") or 1) + 1
        sess.setdefault("history", []).append({"round": sess["round"], "feedback": feedback,
                                                "proposal": proposal, "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
        sess["proposal"] = proposal
        sess["status"] = "proposed"
        sess["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _save_session(sess, runs_dir)
        return sess

    req = (requirement or "").strip()
    if not req:
        raise ValueError("requirement is empty")
    proposal = propose_spec(req)
    ts = time.strftime("%Y%m%d_%H%M%S")
    d = clarify_dir(runs_dir)
    cid = "clarify_" + ts
    n = 1
    while os.path.exists(_session_path(cid, runs_dir)):
        n += 1
        cid = "clarify_" + ts + f"_{n}"
    sess = {
        "clarify_id": cid,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "original_requirement": req,
        "round": 1,
        "status": "proposed",
        "proposal": proposal,
        "history": [{"round": 1, "feedback": "", "proposal": proposal, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}],
    }
    _save_session(sess, runs_dir)
    return sess


def mark_accepted(clarify_id: str, final_requirement: str, runs_dir: str) -> Optional[Dict[str, Any]]:
    """Record that the user accepted the clarified spec and launched design with it."""
    try:
        sess = load_session(clarify_id, runs_dir)
    except Exception:  # noqa: BLE001
        return None
    sess["status"] = "accepted"
    sess["final_requirement"] = (final_requirement or "").strip()
    sess["accepted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        _save_session(sess, runs_dir)
    except Exception:  # noqa: BLE001
        return sess
    return sess


def proposal_to_markdown(p: Dict[str, Any]) -> str:
    """Human-readable proposal text for CLI / logs."""
    spec = p.get("spec") or {}
    lines = [f"# {p.get('title', '需求规格草案')}", "", p.get("summary", ""), ""]
    for label, key in (("功能", "function"), ("供电", "supply"), ("推荐拓扑 / 核心器件", "topology"), ("接口", "interfaces")):
        if spec.get(key):
            lines.append(f"- **{label}**：{spec[key]}")
    params = spec.get("key_parameters") or []
    if params:
        lines.append("\n## 关键参数")
        for x in params:
            val = (x.get("value") or "") + ((" " + x.get("unit")) if x.get("unit") else "")
            why = f"（{x.get('rationale')}）" if x.get("rationale") else ""
            lines.append(f"- {x.get('name')}：{val}{why}")
    if spec.get("assumptions"):
        lines.append("\n## 默认假设")
        for a in spec["assumptions"]:
            lines.append(f"- {a}")
    if spec.get("out_of_scope"):
        lines.append("\n## 本次不包含")
        for a in spec["out_of_scope"]:
            lines.append(f"- {a}")
    qs = p.get("questions") or []
    if qs:
        lines.append("\n## 待确认（不回答则采用默认）")
        for q in qs:
            opts = " / ".join(q.get("options") or [])
            lines.append(f"- {q.get('question')} [{opts}] 默认：{q.get('default') or '—'}")
    lines.append("\n## 确认后的完整需求\n" + (p.get("refined_requirement") or ""))
    return "\n".join(lines)