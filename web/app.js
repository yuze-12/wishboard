/* lceda-sim-agent web UI (no framework, no external CDN) */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const S = {
    runs: [], detail: {}, rendered: {}, active: null, busy: false, liveId: null,
    pollTimer: null, boot: null, olderOpen: false, clarify: null, clarifyBusy: false
  };

  const STEPS = [
    { id: "design", label: "AI 自由设计（任意电路：建图 + 仿真迭代）" },
    { id: "spec", label: "需求解析 / 技术指标提炼" },
    { id: "sim_base", label: "基线仿真与约束门禁" },
    { id: "optimize", label: "优化迭代（E96 标准值）" },
    { id: "sim_opt", label: "优化后仿真验证" },
    { id: "report", label: "技术报告（图表 / 原理图 / BOM）" },
    { id: "apply", label: "回写原理图" },
    { id: "verify", label: "重导网表复验" },
    { id: "pcb", label: "PCB 布局 / 自动布线 / DRC / Gerber" },
    { id: "final_report", label: "终版报告与制造包" }
  ];

  async function api(path, opts) {
    const r = await fetch(path, opts);
    return r.json();
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  function nowStamp() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
  }

  function fmtTime(s) {
    const m = String(s || "").match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})$/);
    return m ? `${m[2]}-${m[3]} ${m[4]}:${m[5]}` : (s || "");
  }

  function fmtMetric(key, v) {
    if (v === null || v === undefined || typeof v !== "number") return "—";
    const k = String(key).toLowerCase();
    if (/(f0|fc_3db|bw3db|freq)/.test(k)) {
      if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(3).replace(/\.?0+$/, "") + " MHz";
      if (Math.abs(v) >= 1e3) return (v / 1e3).toFixed(3).replace(/\.?0+$/, "") + " kHz";
      return v.toFixed(1) + " Hz";
    }
    if (k === "q") return v.toFixed(3);
    if (k === "vout_clip") return v.toFixed(4);
    if (Math.abs(v) >= 1000) return v.toFixed(0);
    return v.toFixed(4);
  }

  function fmtOhm(v) {
    v = Number(v);
    if (v >= 1e6) return (v / 1e6).toFixed(4).replace(/\.?0+$/, "") + " MΩ";
    if (v >= 1e3) return (v / 1e3).toFixed(4).replace(/\.?0+$/, "") + " kΩ";
    return v + " Ω";
  }

  function rowPassed(it, v) {
    if (v === null || v === undefined || typeof v !== "number") return null;
    const tv = it.target_val;
    const mode = it.mode;
    if (mode === "min") return v >= tv;
    if (mode === "max") return v <= tv;
    if (mode === "absmax") return Math.abs(v) <= tv;
    const tol = it.tol == null ? 0.05 : it.tol;
    return Math.abs(v - tv) <= Math.abs(tv) * tol + 1e-15;
  }

  /* ------------------------------------------------------------------ steps / metrics / approval (string builders) */
  function stepStatus(st, id) {
    const rec = (st.steps || {})[id];
    if (rec && rec.status) {
      if (id === "pcb" && rec.status === "ok" && st.pcb && st.pcb.skipped) return "skipped";
      return rec.status;
    }
    if (id === "design") {
      if (st.steps && (st.steps.spec || st.steps.sim_base || st.steps.report)) return "skipped";
      return "pending";
    }
    if (id === "optimize" || id === "sim_opt") {
      if (st.steps && st.steps.sim_base && st.optimized === false) return "skipped";
      if (st.optimized === true) return "pending";
      if (st.steps && st.steps.sim_base) return st.optimized === false ? "skipped" : "pending";
      return "pending";
    }
    if (id === "pcb" && st.pcb && st.pcb.skipped) return "skipped";
    if (st.status === "waiting_approval" && ["apply", "verify", "pcb", "final_report"].includes(id)) return "waiting";
    return "pending";
  }

  function stepsHTML(st) {
    if (!st) {
      return STEPS.map((s) => `<div class="step pending"><span class="dot"></span><span class="label">${esc(s.label)}</span><span class="meta">待开始</span></div>`).join("");
    }
    return STEPS.map((s) => {
      const status = stepStatus(st, s.id);
      let meta = "";
      const rec = (st.steps || {})[s.id];
      if (status === "ok") {
        meta = rec && rec.seconds ? rec.seconds + " s" : "完成";
        if (s.id === "optimize" && st.opt && st.opt.best_params) {
          meta = Object.keys(st.opt.best_params).map((k) => k + "=" + fmtOhm(st.opt.best_params[k])).join(" ");
        }
        if (s.id === "pcb" && st.pcb && !st.pcb.skipped) {
          meta = st.pcb.drc_passed ? "DRC 通过" : "DRC 未通过";
        }
        if (s.id === "design" && st.template_used) {
          meta = "复用模板（" + (st.design_cache_score != null ? Math.round(st.design_cache_score * 100) + "%" : "缓存") + "）";
        }
      } else if (status === "running") {
        meta = "运行中…";
      } else if (status === "failed") {
        meta = "失败";
      } else if (status === "skipped") {
        meta = s.id === "pcb" ? "未定义板框" : "无需优化";
      } else if (status === "waiting") {
        meta = "等待确认";
      } else {
        meta = "待执行";
      }
      return `<div class="step ${status}" title="${esc(rec && rec.error ? rec.error : "")}">
        <span class="dot"></span><span class="label">${esc(s.label)}</span><span class="meta">${esc(meta)}</span></div>`;
    }).join("");
  }

  function metricsHTML(info) {
    const base0 = (info && info.base_metrics) || {};
    const items0 = (info && info.items) || [];
    if (!items0.length && !Object.keys(base0).length) return "";
    if (!items0.length) {
      const cons = (info && (info.constraints || info.base_constraints)) || [];
      const npass = cons.filter((c) => c.passed).length;
      const okAll = npass === cons.length && cons.length > 0;
      const head = `<div class="metric"><div class="m-label">约束门禁</div><div class="m-val">${npass}/${cons.length}</div><div class="m-target">${okAll ? "全部通过" : "有未通过项"}</div><span class="badge ${okAll ? "ok" : "bad"}">${okAll ? "通过" : "未过"}</span></div>`;
      return head + Object.keys(base0).map((k) =>
        `<div class="metric"><div class="m-label">${esc(k)}</div><div class="m-val">${esc(fmtMetric(k, base0[k]))}</div><div class="m-target">实测</div></div>`).join("");
    }
    const base = base0, after = (info && info.after_metrics) || {};
    const optimized = !!(info && info.optimized);
    return items0.map((it) => {
      const b = base[it.key];
      const a = after[it.key];
      const ok = rowPassed(it, optimized ? a : b);
      const valHtml = optimized && a !== undefined && Math.abs((a || 0) - (b || 0)) > 1e-9
        ? `<span class="old">${esc(fmtMetric(it.key, b))}</span><span class="arrow">→</span>${esc(fmtMetric(it.key, a))}`
        : esc(fmtMetric(it.key, optimized ? a : b));
      const badge = ok === null ? "" : `<span class="badge ${ok ? "ok" : "bad"}">${ok ? "通过" : "未过"}</span>`;
      return `<div class="metric">
        <div class="m-label">${esc(it.label)}</div>
        <div class="m-val">${valHtml}</div>
        <div class="m-target">目标 ${esc(it.target)}</div>${badge}</div>`;
    }).join("");
  }

  function approvalHTML(st, runId) {
    if (st.status !== "waiting_approval") return "";
    const lines = [];
    lines.push("方案：" + (st.title || st.case));
    const bCons = (st.base && st.base.constraints) || [];
    const bPass = bCons.filter((c) => c.passed).length;
    if (st.optimized && st.opt) {
      const aCons = (st.after && st.after.constraints) || [];
      const aPass = aCons.filter((c) => c.passed).length;
      lines.push(`指标：基线 ${bPass}/${bCons.length} → 优化后 ${aPass}/${aCons.length}（全部通过）`);
      const bp = st.opt.best_params || {}, basep = st.opt.base_params || {};
      lines.push("将回写：" + Object.keys(bp).map((k) => `${k} ${fmtOhm(basep[k])} → ${fmtOhm(bp[k])}`).join("；"));
    } else {
      lines.push(`指标：基线 ${bPass}/${bCons.length} 全部通过，无需优化回写`);
    }
    lines.push("确认后将：回写原理图 → 重导网表复验 → PCB 布局/自动布线/DRC → 制造包（Gerber/BOM/贴片坐标/网表/原理图/报告，约 45 秒）");
    return `<div class="approval">
      <div class="approval-head"><span class="dot"></span> 这次设计效果如何？可用就确认（会自动存为模板）</div>
      <div class="approval-summary">${esc(lines.join("\n"))}</div>
      <div class="row">
        <button class="btn primary" data-act="approve" data-run="${esc(runId)}">可用：存为模板并画 PCB</button>
        <button class="btn ghost" data-act="reject" data-run="${esc(runId)}">不太行：不保存</button>
      </div>
      <div class="hint" style="margin-top:6px">确认后本次设计会自动提炼成模板存入缓存，下次同类需求可直接复用；想大改就改上面的需求再点「开始分析」（或勾选「忽略模板缓存」）。</div>
    </div>`;
  }

  function dfmHTML(dfm) {
    if (!dfm || !dfm.checks) return "";
    const s = dfm.summary || {};
    const cls = s.fail ? "bad" : (s.warn ? "warn" : "ok");
    const txt = `通过 ${s.pass || 0} · 提醒 ${s.warn || 0} · 阻断 ${s.fail || 0}`;
    const ico = { pass: "✓", warn: "!", fail: "✕", info: "i" };
    const rows = dfm.checks.map((c) => `<div class="dfm-item ${esc(c.status)}">
        <span class="dfm-dot">${ico[c.status] || "·"}</span>
        <span class="dfm-cat">${esc(c.category || "")}</span>
        <span class="dfm-label">${esc(c.label || "")}</span>
        <span class="dfm-detail">${esc(c.detail || "")}</span>
      </div>`).join("");
    return `<div class="sub-card dfm-card">
      <div class="sub-head"><div class="sub-title"><span class="idx">03b</span> 下单前自检（DFM）</div>
        <span class="dfm-sum ${cls}">${esc(txt)}</span></div>
      <div class="dfm-list">${rows}</div>
      <div class="dfm-note">规则：${esc((dfm.rules && dfm.rules.process) || "")} · 明细见制造包 <code>fab/dfm_report.md</code></div>
    </div>`;
  }

  function downloadsHTML(list) {
    return (list || []).map((d) => `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.label)}</a>`).join("");
  }

  /* ------------------------------------------------------------------ history records */
  function versionOf(idx) { return "v" + (S.runs.length - idx); }

  function headerHTML(r, idx) {
    const rid = r.run_id;
    const isLatest = idx === 0;
    const stt = String(r.status || "");
    const cls = stt === "done" ? "ok" : /(running|waiting_approval)/.test(stt) ? "warn" : /(failed|rejected)/.test(stt) ? "bad" : "";
    const d = S.detail[rid];
    let extra = "";
    if (d && d.state) {
      const st = d.state;
      if (st.template_saved) extra = " · 模板 " + st.template_saved;
      else if (st.template_used) extra = " · 复用模板";
    }
    const open = rid === S.active;
    return `<span class="hist-ver">${versionOf(idx)}${isLatest ? " · 最新" : ""}</span>
      <span class="pill ${cls}">${esc(stt)}</span>
      <span class="hist-title">${esc(r.title || (stt === "running" ? "生成中…" : "（未命名）"))}</span>
      <span class="hist-meta">${esc(String(rid).replace(/^agent_/, ""))} · ${esc(fmtTime(r.started))}${esc(extra)}</span>
      <span class="hist-req" title="${esc(r.requirement || "")}">${esc((r.requirement || "").slice(0, 80))}</span>
      <span class="chev">${open ? "▾" : "▸"}</span>`;
  }

  function updateHeader(runId) {
    const idx = S.runs.findIndex((r) => r.run_id === runId);
    const el = document.querySelector(`.hist-rec[data-run="${runId}"]`);
    if (idx < 0 || !el) return;
    const head = el.querySelector(".hist-head");
    if (head) head.innerHTML = headerHTML(S.runs[idx], idx);
    el.classList.toggle("open", runId === S.active);
  }

  function renderNav() {
    const idx = S.runs.findIndex((r) => r.run_id === S.active);
    const n = S.runs.length;
    if (!n) { $("verPos").textContent = "—"; $("verNewer").disabled = true; $("verOlder").disabled = true; return; }
    if (idx < 0) {
      $("verPos").textContent = `已折叠 · 共 ${n} 版`;
      $("verNewer").disabled = false;
      $("verOlder").disabled = false;
      return;
    }
    $("verPos").textContent = `第 ${n - idx} / ${n} 版`;
    $("verNewer").disabled = idx <= 0;
    $("verOlder").disabled = idx >= n - 1;
  }

  function recordHTML(r, idx) {
    return `<article class="hist-rec ${r.run_id === S.active ? "open" : ""}" data-run="${esc(r.run_id)}">
        <div class="hist-head" data-run="${esc(r.run_id)}" role="button" tabindex="0">${headerHTML(r, idx)}</div>
        <div class="hist-body" id="body-${esc(r.run_id)}"></div>
      </article>`;
  }

  function renderHistory() {
    const box = $("history");
    if (!S.runs.length) {
      box.innerHTML = '<div class="empty">暂无生成记录：输入需求并点击「开始分析」。</div>';
      renderNav();
      return;
    }
    const latest = S.runs[0];
    const older = S.runs.slice(1);
    if (S.active && S.runs.findIndex((r) => r.run_id === S.active) > 0) S.olderOpen = true;
    let html = `<div class="hist-latest" id="latestSlot">${recordHTML(latest, 0)}</div>`;
    if (older.length) {
      html += `<div class="hist-older ${S.olderOpen ? "open" : ""}" id="olderGroup">
        <div class="older-head" id="olderToggle" role="button" tabindex="0" title="展开/折叠旧版本列表">
          <span class="chev" id="olderChev">${S.olderOpen ? "▾" : "▸"}</span>
          <span class="hist-ver">历史版本</span>
          <span class="older-count">共 ${older.length} 版 · 点击展开查看标题，再点标题查看内容</span>
          <span class="older-hint">${S.olderOpen ? "点击折叠" : "默认收起"}</span>
        </div>
        <div class="hist-older-list">${older.map((r, i) => recordHTML(r, i + 1)).join("")}</div>
      </div>`;
    }
    box.innerHTML = html;
    renderNav();
    const a = S.active;
    if (a && S.detail[a]) renderBody(a);
    else if (a) {
      const b = $("body-" + a);
      if (b) b.innerHTML = '<div class="empty">加载中…</div>';
      pollRun(a);
    }
  }

  function setOlderOpen(flag) {
    S.olderOpen = !!flag;
    const g = $("olderGroup");
    if (g) g.classList.toggle("open", S.olderOpen);
    const ch = $("olderChev");
    if (ch) ch.textContent = S.olderOpen ? "▾" : "▸";
    const hint = g ? g.querySelector(".older-hint") : null;
    if (hint) hint.textContent = S.olderOpen ? "点击折叠" : "默认收起";
  }

  function renderBody(runId) {
    const d = S.detail[runId];
    const el = $("body-" + runId);
    if (!el || !d) return;
    const st = d.state || {};
    const info = d.report_info || {};
    const live = !!(S.liveId && st.run_id === S.liveId);
    const bits = [];
    if (st.model) bits.push("模型 " + st.model);
    if (st.source === "template_cache") bits.push("复用模板" + (st.design_cache_score ? "（相似度 " + Math.round(st.design_cache_score * 100) + "%）" : ""));
    else if (st.source === "design") bits.push("AI 自由设计");
    if (st.template_saved) bits.push("模板已存 " + st.template_saved);
    if (st.error) bits.push("错误：" + st.error);
    const met = metricsHTML(info);
    const appr = approvalHTML(st, runId);
    const html = `<div class="hist-cols">
      <div class="hist-left">
        <div class="sub-card">
          <div class="sub-title"><span class="idx">02</span> 执行流程 ${live ? '<span class="src-tag live">本次运行</span>' : '<span class="src-tag">历史记录</span>'}</div>
          <div class="steps">${stepsHTML(st)}</div>
          ${appr}
          <div class="run-meta">${esc(bits.join(" ｜ "))}</div>
        </div>
        ${met ? `<div class="sub-card"><div class="sub-title"><span class="idx">03</span> 关键指标</div><div class="metrics">${met}</div></div>` : ""}
        ${dfmHTML(st.dfm)}
      </div>
      <div class="hist-right">
        <div class="sub-card report-card">
          <div class="sub-head"><div class="sub-title"><span class="idx">04</span> 技术报告</div><div class="downloads">${downloadsHTML(d.downloads)}</div></div>
          <div class="report-body">${d.report_html || `<div class="empty">${st.status === "running" ? "运行中，报告生成后会显示在这里…" : "该次运行没有生成报告。"}</div>`}</div>
        </div>
      </div>
    </div>`;
    if (S.rendered[runId] === html) return;
    S.rendered[runId] = html;
    el.innerHTML = html;
  }

  function updateRunMeta(runId, st) {
    const r = S.runs.find((x) => x.run_id === runId);
    if (!r) return;
    if (st.status) r.status = st.status;
    if (st.title) r.title = st.title;
    if (st.case) r.case = st.case;
    if (st.requirement) r.requirement = st.requirement;
  }

  async function pollRun(runId) {
    clearTimeout(S.pollTimer);
    try {
      const d = await api("/api/run/" + encodeURIComponent(runId));
      if (d && d.error) {
        if (runId === S.active) { const b = $("body-" + runId); if (b) b.innerHTML = `<div class="empty">加载失败：${esc(d.error)}</div>`; }
        return;
      }
      if (!d || !d.state) return;
      S.detail[runId] = d;
      updateRunMeta(runId, d.state);
      if (runId === S.active) renderBody(runId);
      updateHeader(runId);
      const st = d.state.status;
      if (st === "running") {
        S.pollTimer = setTimeout(() => pollRun(runId), 900);
        return;
      }
      if (runId === S.liveId) {
        S.busy = false;
        $("btnRun").disabled = false;
        refreshRuns();
      }
    } catch (e) {
      S.pollTimer = setTimeout(() => pollRun(runId), 1500);
    }
  }

  function selectRun(runId, opts) {
    opts = opts || {};
    if (!S.runs.some((r) => r.run_id === runId)) return;
    clearTimeout(S.pollTimer);
    S.active = runId;
    const idx = S.runs.findIndex((r) => r.run_id === runId);
    if (idx > 0 && !S.olderOpen) setOlderOpen(true);
    document.querySelectorAll(".hist-rec").forEach((el) => el.classList.toggle("open", el.dataset.run === runId));
    S.runs.forEach((r) => updateHeader(r.run_id));
    renderNav();
    const d = S.detail[runId];
    if (d) renderBody(runId);
    else {
      const b = $("body-" + runId);
      if (b) b.innerHTML = '<div class="empty">加载中…</div>';
    }
    if (opts.scroll !== false) {
      const el = document.querySelector(`.hist-rec[data-run="${runId}"]`);
      if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    pollRun(runId);
  }

  function toggleRun(runId) {
    if (S.active === runId) {
      clearTimeout(S.pollTimer);
      S.active = null;
      document.querySelectorAll(".hist-rec").forEach((el) => el.classList.remove("open"));
      S.runs.forEach((r) => updateHeader(r.run_id));
      renderNav();
      return;
    }
    selectRun(runId);
  }

  function stepVersion(delta) {
    if (!S.runs.length) return;
    const cur = S.runs.findIndex((r) => r.run_id === S.active);
    if (cur < 0) { selectRun(S.runs[0].run_id); return; }   // collapsed -> expand the latest first
    const nxt = cur + delta;
    if (nxt < 0 || nxt >= S.runs.length) return;
    selectRun(S.runs[nxt].run_id);
  }

  async function refreshRuns() {
    try {
      const b = await api("/api/bootstrap");
      S.boot = b;
      const serverRuns = (b.runs || []).slice();
      const ids = new Set(serverRuns.map((r) => r.run_id));
      const newest = serverRuns.length ? serverRuns[0].run_id : "";
      const merged = serverRuns.slice();
      S.runs.forEach((r) => {
        if (ids.has(r.run_id)) return;
        if (!merged.length || r.run_id > newest) merged.unshift(r); else merged.push(r);
      });
      merged.sort((a, b) => (a.run_id < b.run_id ? 1 : a.run_id > b.run_id ? -1 : 0));
      S.runs = merged;
      const domIds = Array.from(document.querySelectorAll(".hist-rec")).map((el) => el.dataset.run);
      const same = domIds.length === S.runs.length && domIds.every((x, i) => x === S.runs[i].run_id);
      if (!same) renderHistory();
      else {
        S.runs.forEach((r) => updateHeader(r.run_id));
        if (S.active && S.runs.findIndex((r) => r.run_id === S.active) > 0 && !S.olderOpen) setOlderOpen(true);
        renderNav();
      }
    } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------------ clarification chain */
  function clarityLabel(c) {
    return { vague: "较模糊 · 已给出默认方案", medium: "部分明确", clear: "较明确" }[c] || "默认方案待确认";
  }

  function clarifyHTML(s) {
    const p = s.proposal || {};
    const sp = p.spec || {};
    const kps = sp.key_parameters || [];
    const assumptions = sp.assumptions || [];
    const oos = sp.out_of_scope || [];
    const questions = p.questions || [];
    const kpRows = kps.map((k) => `<tr>
        <td>${esc(k.name)}</td>
        <td class="kp-val">${esc(k.value)}${esc(k.unit ? " " + k.unit : "")}</td>
        <td class="kp-why">${esc(k.rationale || "")}</td>
      </tr>`).join("");
    const qHTML = questions.length ? `<div class="clarify-sec">
        <div class="clarify-sec-title">需要你确认的问题（可选，直接点选项或写进修改意见）</div>
        <div class="q-list">${questions.map((q) => `<div class="q-item">
            <div class="q-text">${esc(q.question)}${q.default ? `<span class="q-default">默认：${esc(q.default)}</span>` : ""}</div>
            <div class="q-opts">${(q.options || []).map((o) => `<button type="button" class="q-opt" data-q="${esc(q.question)}" data-opt="${esc(o)}">${esc(o)}</button>`).join("")}</div>
          </div>`).join("")}</div>
      </div>` : "";
    return `<div class="clarify-head">
        <div class="clarify-title">${esc(p.title || "需求细化方案")} <span class="clarify-round">第 ${s.round || 1} 轮</span></div>
        <div class="clarify-summary">${esc(p.summary || "")} <span class="src-tag">${esc(clarityLabel(p.clarity))}</span></div>
      </div>
      <div class="spec-grid">
        <div class="spec-item"><div class="spec-label">功能</div><div class="spec-val">${esc(sp.function || "—")}</div></div>
        <div class="spec-item"><div class="spec-label">供电</div><div class="spec-val">${esc(sp.supply || "—")}</div></div>
        <div class="spec-item"><div class="spec-label">拓扑 / 实现</div><div class="spec-val">${esc(sp.topology || "—")}</div></div>
        <div class="spec-item"><div class="spec-label">接口</div><div class="spec-val">${esc(sp.interfaces || "—")}</div></div>
      </div>
      ${kpRows ? `<div class="clarify-sec">
        <div class="clarify-sec-title">关键参数</div>
        <table class="kp-table"><thead><tr><th>参数</th><th>取值</th><th>依据 / 说明</th></tr></thead><tbody>${kpRows}</tbody></table>
      </div>` : ""}
      <div class="clarify-cols">
        ${assumptions.length ? `<div class="clarify-sec"><div class="clarify-sec-title">默认假设（不反对即按此设计）</div><ul class="clarify-list">${assumptions.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${oos.length ? `<div class="clarify-sec"><div class="clarify-sec-title">本次不包含 / 超出范围</div><ul class="clarify-list muted">${oos.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      </div>
      ${qHTML}
      <div class="clarify-sec">
        <div class="clarify-sec-title">确认后的完整设计需求（可直接改，改完会交给后续设计流程）</div>
        <textarea id="clarifyText" class="clarify-input" rows="4">${esc(s.proposal.refined_requirement || "")}</textarea>
      </div>
      <div class="clarify-sec">
        <div class="clarify-sec-title">不满意？写下修改意见让它重新整理</div>
        <textarea id="clarifyFeedback" class="clarify-input" rows="2" placeholder="例如：要双方向红绿灯；红灯 30 秒、绿灯 25 秒、黄灯 5 秒；供电改成 5V USB……"></textarea>
      </div>
      <div id="clarifyErr" class="clarify-err" hidden></div>
      <div class="clarify-actions">
        <button id="btnAcceptClarify" class="btn primary">规格可以，开始设计 <span class="arrow">→</span></button>
        <button id="btnReviseClarify" class="btn ghost">按我的修改重新整理</button>
        <button id="btnCancelClarify" class="btn ghost">取消</button>
        <span class="hint">确认后进入：AI 自由设计 → 建图仿真 → 技术报告 → 你确认 → PCB 与制造包</span>
      </div>`;
  }

  function clarifyError(msg) {
    const el = $("clarifyErr");
    if (!el) return;
    if (!msg) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false;
    el.textContent = msg;
  }

  function renderClarify(opts) {
    opts = opts || {};
    const card = $("clarifyCard");
    if (!card) return;
    card.hidden = false;
    const st = $("clarifyStatus");
    if (st) {
      st.textContent = S.clarifyBusy ? "整理中…" : (S.clarify && S.clarify.status === "accepted" ? "已确认" : "待确认");
      st.className = "pill" + (S.clarifyBusy ? " warn" : (S.clarify && S.clarify.status === "accepted" ? " ok" : ""));
    }
    $("clarifyBody").innerHTML = clarifyHTML(S.clarify || {});
    clarifyError("");
    if (opts.scroll !== false && card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function setClarifyLoading(text) {
    const card = $("clarifyCard");
    if (!card) return;
    card.hidden = false;
    const st = $("clarifyStatus");
    if (st) { st.textContent = "整理中…"; st.className = "pill warn"; }
    $("clarifyBody").innerHTML = `<div class="clarify-loading"><span class="spinner"></span>${esc(text)}</div>`;
    if (card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function startClarify() {
    const text = $("req").value.trim();
    if (!text) { $("req").focus(); return; }
    if (S.clarifyBusy || S.busy) return;
    S.clarifyBusy = true;
    $("btnRun").disabled = true;
    setClarifyLoading("AI 正在分析需求并整理具体规格（功能 / 参数 / 默认假设 / 待确认问题）…");
    try {
      const r = await api("/api/clarify", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ requirement: text })
      });
      S.clarifyBusy = false;
      $("btnRun").disabled = false;
      if (r.error) {
        $("clarifyBody").innerHTML = `<div class="clarify-err">需求细化失败：${esc(r.error)}</div><div class="clarify-actions"><button id="btnCancelClarify" class="btn ghost">关闭</button></div>`;
        if ($("clarifyStatus")) { $("clarifyStatus").textContent = "失败"; $("clarifyStatus").className = "pill warn"; }
        return;
      }
      S.clarify = r;
      renderClarify();
    } catch (e) {
      S.clarifyBusy = false;
      $("btnRun").disabled = false;
      $("clarifyBody").innerHTML = `<div class="clarify-err">请求失败：${esc(e)}</div><div class="clarify-actions"><button id="btnCancelClarify" class="btn ghost">关闭</button></div>`;
    }
  }

  async function reviseClarify() {
    if (!S.clarify || S.clarifyBusy || S.busy) return;
    const fbEl = $("clarifyFeedback");
    const fb = fbEl ? fbEl.value.trim() : "";
    if (!fb) { clarifyError("请先在「修改意见」里写下想改什么（例如：红灯 30 秒、绿灯 25 秒）。"); if (fbEl) fbEl.focus(); return; }
    S.clarifyBusy = true;
    const old = S.clarify;
    renderClarify({ scroll: false });
    const card = $("clarifyCard");
    if (card && card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
    $("clarifyBody").innerHTML = `<div class="clarify-loading"><span class="spinner"></span>AI 正在按你的意见重新整理规格（第 ${(old.round || 1) + 1} 轮）…</div>`;
    try {
      const r = await api("/api/clarify", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clarify_id: old.clarify_id, feedback: fb })
      });
      S.clarifyBusy = false;
      if (r.error) {
        S.clarify = old;
        renderClarify({ scroll: false });
        const kept = $("clarifyFeedback"); if (kept) kept.value = fb;
        clarifyError("重新整理失败：" + r.error);
        return;
      }
      S.clarify = r;
      renderClarify({ scroll: false });
    } catch (e) {
      S.clarifyBusy = false;
      S.clarify = old;
      renderClarify({ scroll: false });
      const kept = $("clarifyFeedback"); if (kept) kept.value = fb;
      clarifyError("请求失败：" + e);
    }
  }

  function acceptClarify() {
    if (!S.clarify || S.clarifyBusy || S.busy) return;
    const el = $("clarifyText");
    const text = el ? el.value.trim() : "";
    if (!text) { clarifyError("确认用的设计需求不能为空。"); if (el) el.focus(); return; }
    startRun(text, S.clarify.clarify_id);
  }

  function closeClarify() {
    if (S.clarifyBusy || S.busy) return;
    S.clarify = null;
    const card = $("clarifyCard");
    if (card) card.hidden = true;
  }

  /* ------------------------------------------------------------------ actions */
  async function startRun(textOverride, clarifyId) {
    const text = textOverride != null ? String(textOverride).trim() : $("req").value.trim();
    if (!text) { $("req").focus(); return; }
    S.busy = true;
    $("btnRun").disabled = true;
    try {
      const forceDesign = $("forceDesign") ? $("forceDesign").checked : false;
      const payload = { requirement: text, force_design: forceDesign };
      if (clarifyId) payload.clarify_id = clarifyId;
      const r = await api("/api/run", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (r.error) {
        S.busy = false;
        $("btnRun").disabled = false;
        if (clarifyId) clarifyError("提交设计失败：" + r.error);
        return;
      }
      if (clarifyId) {
        S.clarify = null;
        const c = $("clarifyCard");
        if (c) c.hidden = true;
        $("req").value = text;
      }
      const runId = r.run_id;
      S.liveId = runId;
      delete S.detail[runId];
      delete S.rendered[runId];
      S.runs.unshift({ run_id: runId, status: "running", title: "生成中…", requirement: text, case: null, started: nowStamp() });
      S.active = runId;
      S.olderOpen = false;
      renderHistory();
      const el = document.querySelector(`.hist-rec[data-run="${runId}"]`);
      if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "start" });
      pollRun(runId);
    } catch (e) {
      S.busy = false;
      $("btnRun").disabled = false;
    }
  }

  async function approve(runId, flag) {
    if (!runId) return;
    try {
      await api("/api/approve", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: runId, approve: flag })
      });
      S.busy = flag;
      pollRun(runId);
    } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------------ generic pcb */
  async function startPcb() {
    const p = $("projPath").value.trim();
    if (!p) { $("projPath").focus(); return; }
    $("btnPcb").disabled = true;
    const autoFp = $("autoFp") ? $("autoFp").checked : true;
    const fpMap = $("fpMap") ? $("fpMap").value.trim() : "";
    $("pcbOut").innerHTML = '<div class="pcb-line">已提交：' + (autoFp ? "自动配封装 → " : "") + '同步原理图 → 自动布局 → 定板框 → 布线 → DRC → Gerber（约 45 秒）…</div>';
    try {
      const r = await api("/api/pcb", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ project: p, auto_footprint: autoFp, footprint_map: fpMap })
      });
      if (r.error) {
        $("pcbOut").innerHTML = '<div class="pcb-line">错误：' + esc(r.error) + "</div>";
        $("btnPcb").disabled = false;
        return;
      }
      pollPcb(r.job_id);
    } catch (e) {
      $("pcbOut").innerHTML = '<div class="pcb-line">请求失败：' + esc(e) + "</div>";
      $("btnPcb").disabled = false;
    }
  }

  async function pollPcb(jid) {
    try {
      const d = await api("/api/pcb/" + encodeURIComponent(jid));
      if (d.status === "running") { setTimeout(() => pollPcb(jid), 1500); return; }
      const b = d.board || {};
      const lines = [];
      lines.push("工程：" + esc(d.title || d.name || ""));
      const fp = d.footprint || {};
      if (fp.error) {
        lines.push("自动配封装：跳过（" + esc(fp.error) + "）");
      } else if ((fp.assigned || []).length || (fp.unresolved || []).length || (fp.failed || []).length) {
        const asg = (fp.assigned || []).map((x) => {
          const t = x.target || {};
          return esc(x.ref) + "→" + esc(t.fp || "") + " / " + esc(t.lcsc || "");
        });
        let t = "自动配封装：已配 " + (fp.assigned || []).length + " 个";
        if (asg.length) t += "（" + asg.join("，") + "）";
        t += " ｜ 已有封装 " + (fp.kept || 0) + " 个";
        if ((fp.unresolved || []).length) t += " ｜ 未匹配 " + fp.unresolved.length + " 个：" +
          fp.unresolved.map((x) => esc(x.ref)).join("，");
        if ((fp.failed || []).length) t += " ｜ 失败 " + fp.failed.length + " 个：" +
          fp.failed.map((x) => esc(x.ref)).join("，");
        lines.push(t);
        for (const x of (fp.unresolved || [])) {
          const why = (x.reason || "") + (x.suggest ? "；" + x.suggest : "");
          lines.push("　· " + esc(x.ref) + "（" + esc(x.category || "未知类别") + "，值=" + esc(x.value || "空") +
            "，引脚=" + esc((x.pins || []).join("/") || "?") + "）：" + esc(why));
        }
        for (const x of (fp.failed || [])) lines.push("　· " + esc(x.ref) + "：" + esc(x.error || "失败"));
      }
      if (d.footprint_blocked) {
        lines.push("已停止出板（未改动 PCB）：请补值/封装或在上方「手动指定料号」填 位号=立创编号 后重试。");
      }
      if (d.status === "done") {
        lines.push("板框：" + Number(b.width_mm || 0).toFixed(1) + " × " + Number(b.height_mm || 0).toFixed(1) +
          " mm ｜ 器件 " + d.components + " 个 ｜ 自动布局 " + d.layout_ms + " ms ｜ 布线 " + d.route_ms + " ms");
        lines.push("布线：" + esc(d.writeback || ""));
        lines.push("DRC：" + (d.drc_passed ? "通过（0 违规）" : "未通过（违规 " + d.drc_total + "）"));
      } else {
        lines.push("状态：" + d.status + (d.error ? " ｜ " + esc(d.error) : ""));
      }
      let html = lines.map((t) => '<div class="pcb-line">' + t + "</div>").join("");
      if (d.png_url) html += '<img src="' + d.png_url + "?t=" + Date.now() + '" alt="pcb">';
      if (d.zip_url) html += '<div style="margin-top:6px"><a href="' + d.zip_url + '" target="_blank">下载制造包 zip</a></div>';
      $("pcbOut").innerHTML = html;
      $("btnPcb").disabled = false;
    } catch (e) {
      setTimeout(() => pollPcb(jid), 2000);
    }
  }

  /* ------------------------------------------------------------------ init */
  async function init() {
    $("btnRun").addEventListener("click", startClarify);
    $("btnPcb").addEventListener("click", startPcb);
    $("req").addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") startClarify(); });
    $("clarifyBody").addEventListener("click", (e) => {
      if (e.target.closest && e.target.closest("#btnAcceptClarify")) { acceptClarify(); return; }
      if (e.target.closest && e.target.closest("#btnReviseClarify")) { reviseClarify(); return; }
      if (e.target.closest && e.target.closest("#btnCancelClarify")) { closeClarify(); return; }
      const opt = e.target.closest && e.target.closest(".q-opt");
      if (opt) {
        const fb = $("clarifyFeedback");
        if (!fb) return;
        const line = `- ${opt.dataset.q}：${opt.dataset.opt}`;
        const lines = fb.value.split("\n").filter((x) => x.trim());
        if (!lines.includes(line)) lines.push(line);
        fb.value = lines.join("\n");
        clarifyError("");
        fb.focus();
      }
    });
    $("verNewer").addEventListener("click", () => stepVersion(-1));
    $("verOlder").addEventListener("click", () => stepVersion(1));
    $("history").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-act]");
      if (btn) { e.stopPropagation(); approve(btn.dataset.run, btn.dataset.act === "approve"); return; }
      const tog = e.target.closest(".older-head");
      if (tog) { setOlderOpen(!S.olderOpen); return; }
      const head = e.target.closest(".hist-head");
      if (head) toggleRun(head.dataset.run);
    });
    $("history").addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const tog = e.target.closest && e.target.closest(".older-head");
      if (tog) { e.preventDefault(); setOlderOpen(!S.olderOpen); return; }
      const head = e.target.closest && e.target.closest(".hist-head");
      if (head) { e.preventDefault(); toggleRun(head.dataset.run); }
    });
    try {
      const b = await api("/api/bootstrap");
      S.boot = b;
      const pill = $("llmPill");
      if (b.llm && b.llm.available) {
        pill.textContent = "LLM · " + b.llm.provider + " / " + b.llm.model;
        pill.classList.add("ok");
        $("footModel").textContent = "设计/指标模型：" + b.llm.model + "（OpenAI 兼容接口）";
      } else {
        pill.textContent = "未检测到 API key";
        pill.classList.add("warn");
        $("footModel").textContent = "未设置 LLM API key";
      }
      $("examples").innerHTML = (b.examples || []).map((t, i) =>
        `<span class="chip" data-i="${i}">${esc(t.length > 26 ? t.slice(0, 26) + "…" : t)}</span>`).join("");
      $("examples").querySelectorAll(".chip").forEach((el) => {
        el.addEventListener("click", () => { $("req").value = b.examples[Number(el.dataset.i)]; $("req").focus(); });
      });
      S.runs = (b.runs || []).slice();
      S.active = S.runs.length ? S.runs[0].run_id : null;
      renderHistory();
    } catch (e) {
      $("llmPill").textContent = "后端未连接";
      $("llmPill").classList.add("warn");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
