# -*- coding: utf-8 -*-
"""Multi-model comparison harness (M9) for the free-form circuit design step.

Runs the SAME design prompt on every configured model for a small requirement corpus and scores:
  - json_ok      : model returned parseable JSON
  - schema_ok    : passes designflow._sanitize (parts/nets/sources/measures/constraints/models)
  - sim_ok       : ngspice synthetic-netlist simulation passes all constraints (one shot, no retry)
  - seconds / usage tokens (if the provider returns usage)

This does NOT need LCEDA (no schematic build); it isolates the design-layer quality of each model,
so you can compare providers before wiring them into the full pipeline.

Config (config.models.json, gitignored; see config.models.example.json):
  {"models": [
     {"name": "deepseek-chat", "base_url": "https://api.deepseek.com", "api_key_env": "DEEPSEEK_API_KEY",
      "model": "deepseek-chat", "max_tokens": 6000},
     ...
  ]}

Usage:
  python scripts/model_compare.py --config config.models.json --dry-run
  python scripts/model_compare.py --config config.models.json
  python scripts/model_compare.py --config config.models.json --only deepseek-chat
Output: runs/model_compare/summary.{json,md}
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from lceda_sim_agent import designflow  # noqa: E402
from lceda_sim_agent.simrun import run_sim_case  # noqa: E402

OUT_DIR = os.path.join(ROOT, "runs", "model_compare")

# keep in sync with scripts/regression.py CORPUS (first 4 are enough for a quick model comparison)
CORPUS: List[Dict[str, str]] = [
    {"id": "inv_amp_5v", "tag": "单电源反相放大",
     "requirement": "用 NE5532 设计一个单电源 5V 反相放大电路，增益 -4，输入 1kHz 0.5V 峰值正弦波，输出静态工作点 2.5V，不削顶"},
    {"id": "inv_lpf_1k", "tag": "反相一阶低通",
     "requirement": "用 NE5532 设计一个反相一阶低通滤波器，通带增益 -2，截止频率 1kHz，±12V 供电"},
    {"id": "tl072_noninv", "tag": "TL072 同相放大",
     "requirement": "用 TL072 设计一个同相放大电路，增益 5，±12V 供电，输入 1kHz 0.2V 峰值正弦波，输出不削顶"},
    {"id": "sk_lpf_650", "tag": "Sallen-Key 二阶低通",
     "requirement": "用 NE5532 设计一个 Sallen-Key 二阶低通滤波器，截止频率约 650Hz，通带增益 1，±12V 供电"},
]


def _chat_once(url: str, api_key: str, payload: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _chat(base_url: str, api_key: str, model: str, messages: List[Dict[str, str]], max_tokens: int,
          timeout: int = 180, temperature: float = 0.2, extra: Dict[str, Any] | None = None) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload: Dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature,
                               "max_tokens": max_tokens, "response_format": {"type": "json_object"}}
    if extra:
        payload.update(extra)
    # 兼容性兜底：部分 OpenAI 兼容端点不支持 response_format=json_object（报 400/422）。
    # 遇到这类错误时去掉 response_format 再试一次；网络/限流错误最多重试 2 次。
    for attempt in range(5):
        try:
            return _chat_once(url, api_key, payload, timeout)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                pass
            low = body.lower()
            if e.code in (400, 404, 422) and "response_format" in payload and (
                    "response_format" in low or "json_object" in low or "json object" in low):
                payload.pop("response_format", None)
                continue
            if e.code in (400, 422) and payload.get("max_tokens", 0) > 4096 and "max_tokens" in low:
                payload["max_tokens"] = max(4096, int(payload["max_tokens"]) // 2)
                continue
            if e.code in (400, 422) and "temperature" in low and payload.get("temperature") != 1.0:
                payload["temperature"] = 1.0
                continue
            if e.code in (408, 429, 500, 502, 503, 504, 529) and attempt < 4:
                time.sleep(4 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {e.code}: {body[:400]}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(f"{type(e).__name__}: {e}") from None
    raise RuntimeError("chat: retries exhausted")


def eval_one(mcfg: Dict[str, Any], item: Dict[str, str]) -> Dict[str, Any]:
    name = mcfg.get("name") or mcfg.get("model") or "model"
    key = ""
    if mcfg.get("api_key_env"):
        key = os.environ.get(str(mcfg["api_key_env"]), "")
    if not key:
        key = str(mcfg.get("api_key") or "")
    vendor = str(mcfg.get("vendor") or name)
    rec: Dict[str, Any] = {"vendor": vendor, "model": name, "id": item["id"], "tag": item["tag"]}
    if not key:
        rec["error"] = f"missing API key (env {mcfg.get('api_key_env')})"
        return rec
    t0 = time.time()
    system = designflow.SYSTEM_PROMPT.format(example=json.dumps(designflow.EXAMPLE, ensure_ascii=False))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": "需求：" + item["requirement"]}]
    try:
        resp = _chat(str(mcfg["base_url"]), key, str(mcfg["model"]), messages,
                     int(mcfg.get("max_tokens") or 6000), int(mcfg.get("timeout") or 180),
                     float(mcfg.get("temperature", 0.2)), mcfg.get("extra") or None)
        rec["seconds_llm"] = round(time.time() - t0, 2)
        usage = resp.get("usage") or {}
        rec["prompt_tokens"] = usage.get("prompt_tokens")
        rec["completion_tokens"] = usage.get("completion_tokens")
        choice = (resp.get("choices") or [{}])[0]
        msg = (choice.get("message") or {})
        content = msg.get("content") or ""
        rec["finish_reason"] = choice.get("finish_reason")
        rec["usage"] = usage
        rec["_raw"] = {"content": content, "reasoning_content": msg.get("reasoning_content") or "",
                       "finish_reason": rec["finish_reason"], "usage": usage}
        obj = designflow._extract_json(content)
        rec["json_ok"] = isinstance(obj, dict)
        if not isinstance(obj, dict):
            rec["error"] = "non-JSON content: " + (content[:120] or str(resp)[:120])
            return rec
        try:
            obj = designflow._sanitize(obj, item["requirement"])
            rec["schema_ok"] = True
        except Exception as e:  # noqa: BLE001
            rec["schema_ok"] = False
            rec["error"] = f"schema: {e}"
            return rec
        rec["design_warnings"] = len(obj.get("design_warnings") or [])
        # one-shot simulation on the synthetic netlist (no LCEDA, no retry)
        tmp = tempfile.mkdtemp(prefix="mc_")
        cases_dir = os.path.join(tmp, "cases")
        runs_dir = os.path.join(tmp, "runs")
        case_id = f"mc_{item['id']}"
        cdir = os.path.join(cases_dir, case_id)
        os.makedirs(cdir, exist_ok=True)
        with open(os.path.join(cdir, "case.json"), "w", encoding="utf-8") as f:
            json.dump({"id": case_id, "title": obj["title"], "parts": obj["parts"], "nets": obj["nets"]}, f, ensure_ascii=False)
        spec: Dict[str, Any] = {"case": case_id, "analyses": obj["analyses"], "measures": obj["measures"],
                                "constraints": obj["constraints"], "sources": obj["sources"]}
        for k in ("ac_cmd", "tran_cmd"):
            if obj.get(k):
                spec[k] = obj[k]
        if obj.get("device_models"):
            spec["device_models"] = obj["device_models"]
        spec_path = os.path.join(cdir, "spec.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        try:
            text = designflow.synthetic_netlist(obj["parts"], obj["nets"])
            res = run_sim_case(case_id, cases_dir, runs_dir, spec_name=spec_path, netlist_text=text, tag="mc")
            cons = res.get("constraints") or []
            rec["sim_ok"] = bool(res.get("passed"))
            rec["constraints_passed"] = sum(1 for c in cons if c.get("passed"))
            rec["constraints_total"] = len(cons)
            rec["metrics"] = {k: round(v, 5) for k, v in (res.get("metrics") or {}).items()
                              if isinstance(v, (int, float))}
        except Exception as e:  # noqa: BLE001
            rec["sim_ok"] = False
            rec["error"] = f"sim: {type(e).__name__}: {e}"
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {e}"
    finally:
        rec["seconds_total"] = round(time.time() - t0, 2)
    return rec


def summarize(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    models: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        m = models.setdefault(r["model"], {"vendor": r.get("vendor") or r["model"], "model": r["model"],
                                           "n": 0, "json_ok": 0, "schema_ok": 0,
                                           "sim_ok": 0, "seconds_total": 0.0, "prompt_tokens": 0,
                                           "completion_tokens": 0, "errors": 0})
        m["n"] += 1
        m["json_ok"] += 1 if r.get("json_ok") else 0
        m["schema_ok"] += 1 if r.get("schema_ok") else 0
        m["sim_ok"] += 1 if r.get("sim_ok") else 0
        m["seconds_total"] += float(r.get("seconds_total") or 0)
        m["prompt_tokens"] += int(r.get("prompt_tokens") or 0)
        m["completion_tokens"] += int(r.get("completion_tokens") or 0)
        m["errors"] += 1 if r.get("error") else 0
    out = []
    has_time = any(float(r.get("seconds_total") or 0) > 0 for r in rows)
    for m in models.values():
        n = max(1, m["n"])
        m["json_ok_rate"] = round(m["json_ok"] / n, 3)
        m["schema_ok_rate"] = round(m["schema_ok"] / n, 3)
        m["sim_ok_rate"] = round(m["sim_ok"] / n, 3)
        m["pass"] = m["sim_ok"]
        m["avg_seconds"] = round(m["seconds_total"] / n, 1) if has_time else None
        out.append(m)
    out.sort(key=lambda x: (-x["pass"], -x["json_ok"], -x["schema_ok"], x["avg_seconds"]))
    return {"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "n_cases": len(CORPUS),
            "vendors": len(out),
            "total_pass": sum(m["pass"] for m in out),
            "models": out, "rows": rows}


def to_markdown(sm: Dict[str, Any]) -> str:
    n = sm["n_cases"]
    lines = [
        "# 多模型设计能力对比（M9）",
        "",
        f"> 生成时间：{sm['generated']} ｜ 厂商/模型 {sm.get('vendors', len(sm.get('models') or []))} 个 ｜ 需求 {n} 条 ｜ "
        f"通过总数（一次仿真通过） **{sm.get('total_pass', 0)}/{n * max(1, sm.get('vendors', 1))}**",
        "> 单轮设计（无重试）+ ngspice 合成网表验证，不含 LCEDA 建图；通过 = JSON 合法 + schema 合法 + 约束一次全过",
        "",
        "| 排名 | 厂商 | 模型 | 一次仿真通过（得分） | JSON 合法 | Schema 合法 | 平均耗时(s) | 输入 tokens | 输出 tokens |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, m in enumerate(sm.get("models") or [], 1):
        avg = "—" if m.get("avg_seconds") in (None, 0) else m["avg_seconds"]
        lines.append(f"| {i} | {m.get('vendor', '')} | `{m['model']}` | {m['sim_ok']}/{m['n']} | "
                     f"{m['json_ok']}/{m['n']} | {m['schema_ok']}/{m['n']} | {avg} | "
                     f"{m['prompt_tokens']} | {m['completion_tokens']} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="multi-model design comparison (M9)")
    ap.add_argument("--config", default=os.path.join(ROOT, "config.models.json"))
    ap.add_argument("--dry-run", action="store_true", help="list models/corpus without calling APIs")
    ap.add_argument("--only", default=None, help="comma separated model names")
    ap.add_argument("--workers", type=int, default=1, help="parallel models (default 1 = sequential)")
    args = ap.parse_args()
    if not os.path.isfile(args.config):
        print(f"config not found: {args.config}")
        print("copy config.models.example.json -> config.models.json and fill models")
        return 2
    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)
    models = cfg.get("models") or []
    if args.only:
        want = {x.strip() for x in args.only.split(",") if x.strip()}
        models = [m for m in models if (m.get("name") or m.get("model")) in want]
    if args.dry_run:
        for m in models:
            key = ""
            if m.get("api_key_env"):
                key = os.environ.get(str(m["api_key_env"]), "")
            key = key or str(m.get("api_key") or "")
            print(f"  {m.get('vendor', '-'):10s} {m.get('name') or m.get('model'):24s} "
                  f"model={m.get('model'):32s} key={'OK' if key else 'MISSING(' + str(m.get('api_key_env')) + ')'}")
        for it in CORPUS:
            print(f"  [{it['id']}] {it['requirement']}")
        return 0
    os.makedirs(OUT_DIR, exist_ok=True)
    raw_dir = os.path.join(OUT_DIR, "raw")

    def run_model(mcfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        name = str(mcfg.get("name") or mcfg.get("model") or "model")
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
        rows_m: List[Dict[str, Any]] = []
        for it in CORPUS:
            print(f"[{name}] {it['id']} ...", flush=True)
            rec = eval_one(mcfg, it)
            raw = rec.pop("_raw", None)
            if raw is not None:
                d = os.path.join(raw_dir, safe)
                os.makedirs(d, exist_ok=True)
                raw["content"] = raw.get("content") or ""
                with open(os.path.join(d, f"{it['id']}.json"), "w", encoding="utf-8") as f:
                    json.dump(raw, f, ensure_ascii=False, indent=2)
                rec["raw_path"] = os.path.join("raw", safe, f"{it['id']}.json")
            print(f"    json={rec.get('json_ok')} schema={rec.get('schema_ok')} sim={rec.get('sim_ok')} "
                  f"{rec.get('seconds_total')}s {rec.get('error') or ''}", flush=True)
            rows_m.append(rec)
        return rows_m

    rows: List[Dict[str, Any]] = []
    if args.workers and args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for part in ex.map(run_model, models):
                rows.extend(part)
    else:
        for mcfg in models:
            rows.extend(run_model(mcfg))
    sm = summarize(rows)
    with open(os.path.join(OUT_DIR, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(sm, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT_DIR, "summary.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(to_markdown(sm))
    print(f"summary -> {os.path.join(OUT_DIR, 'summary.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
