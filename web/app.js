/* lceda-sim-agent web UI (no framework, no external CDN) */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const S = { runId: null, timer: null, boot: null, lastReportHtml: "", busy: false, liveRunId: null };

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

  /* ------------------------------------------------------------------ steps */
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

  function renderSteps(st) {
    const box = $("steps");
    if (!st) {
      box.innerHTML = STEPS.map((s) => `<div class="step pending"><span class="dot"></span><span class="label">${esc(s.label)}</span><span class="meta">待开始</span></div>`).join("");
      return;
    }
    box.innerHTML = STEPS.map((s) => {
      let status = stepStatus(st, s.id);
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

  /* ------------------------------------------------------------------ metrics */
  function renderMetrics(info, st) {
    const card = $("metricsCard");
    const base0 = (info && info.base_metrics) || {};
    const items0 = (info && info.items) || [];
    if (!items0.length && !Object.keys(base0).length) { card.style.display = "none"; return; }
    card.style.display = "";
    if (!items0.length) {
      const cons = (info && (info.constraints || info.base_constraints)) || [];
      const npass = cons.filter((c) => c.passed).length;
      const head = `<div class="metric"><div class="m-label">约束门禁</div><div class="m-val">${npass}/${cons.length}</div><div class="m-target">${npass === cons.length && cons.length ? "全部通过" : "有未通过项"}</div><span class="badge ${npass === cons.length && cons.length ? "ok" : "bad"}">${npass === cons.length && cons.length ? "通过" : "未过"}</span></div>`;
      $("metrics").innerHTML = head + Object.keys(base0).map((k) =>
        `<div class="metric"><div class="m-label">${esc(k)}</div><div class="m-val">${esc(fmtMetric(k, base0[k]))}</div><div class="m-target">实测</div></div>`).join("");
      return;
    }
    const base = base0, after = info.after_metrics || {};
    const optimized = !!info.optimized;
    $("metrics").innerHTML = info.items.map((it) => {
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

  /* ------------------------------------------------------------------ approval */
  function renderApproval(st, info) {
    const box = $("approval");
    if (st.status !== "waiting_approval") { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    const lines = [];
    lines.push("方案：" + (st.title || st.case));
    const bCons = (st.base && st.base.constraints) || [];
    const bPass = bCons.filter((c) => c.passed).length;
    if (st.optimized && st.opt) {
      const aCons = (st.after && st.after.constraints) || [];
      const aPass = aCons.filter((c) => c.passed).length;
      lines.push(`指标：基线 ${bPass}/${bCons.length} → 优化后 ${aPass}/${aCons.length}（全部通过）`);
      const bp = st.opt.best_params || {}, basep = st.opt.base_params || {};
      const parts = Object.keys(bp).map((k) => `${k} ${fmtOhm(basep[k])} → ${fmtOhm(bp[k])}`);
      lines.push("将回写：" + parts.join("；"));
    } else {
      lines.push(`指标：基线 ${bPass}/${bCons.length} 全部通过，无需优化回写`);
    }
    lines.push("确认后将：回写原理图 → 重导网表复验 → PCB 布局/自动布线/DRC → Gerber/BOM/坐标（约 45 秒）");
    $("approvalSummary").textContent = lines.join("\n");
  }

  function renderDownloads(list) {
    const box = $("downloads");
    box.innerHTML = (list || []).map((d) => `<a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.label)}</a>`).join("");
  }

  function renderRecent(runs) {
    const box = $("recent");
    box.innerHTML = (runs || []).slice(0, 6).map((r) =>
      `<span class="chip" data-run="${esc(r.run_id)}" title="${esc(r.requirement || "")}">${esc(r.run_id.replace(/^agent_/, ""))} · ${esc(r.status)}</span>`
    ).join("");
    box.querySelectorAll(".chip").forEach((el) => el.addEventListener("click", () => loadRun(el.dataset.run)));
  }

  /* ------------------------------------------------------------------ render */
  function render(data) {
    const st = data.state;
    renderSteps(st);
    renderMetrics(data.report_info, st);
    renderApproval(st, data.report_info);
    renderDownloads(data.downloads);
    if (data.report_html && data.report_html !== S.lastReportHtml) {
      $("report").innerHTML = data.report_html;
      S.lastReportHtml = data.report_html;
    }
    const isLive = !!(S.liveRunId && st.run_id === S.liveRunId);
    const tag = isLive ? "本次运行" : "历史记录（上次运行）";
    ["stepsSrc", "metricsSrc", "reportSrc"].forEach((id) => {
      const el = $(id);
      if (el) { el.textContent = tag; el.className = "src-tag" + (isLive ? " live" : ""); }
    });
    const meta = [];
    if (st.run_id) meta.push(st.run_id);
    if (st.status) meta.push("状态：" + st.status);
    if (st.model) meta.push("模型：" + st.model);
    if (st.source) meta.push("解析：" + (st.source === "llm" ? "LLM" : "规则"));
    if (st.error) meta.push("错误：" + st.error);
    $("runMeta").textContent = meta.join(" ｜ ");
    $("btnRun").disabled = st.status === "running" && S.busy;
  }

  /* ------------------------------------------------------------------ actions */
  async function poll() {
    if (!S.runId) return;
    clearTimeout(S.timer);
    try {
      const data = await api("/api/run/" + encodeURIComponent(S.runId));
      if (data.error) {
        $("runMeta").textContent = "错误：" + data.error;
        return;
      }
      render(data);
      const st = data.state.status;
      if (st === "running") {
        S.timer = setTimeout(poll, 900);
      } else {
        S.busy = false;
        $("btnRun").disabled = false;
        refreshRecent();
      }
    } catch (e) {
      S.timer = setTimeout(poll, 1500);
    }
  }

  async function refreshRecent() {
    try {
      const b = await api("/api/bootstrap");
      renderRecent(b.runs);
    } catch (e) { /* ignore */ }
  }

  async function startRun() {
    const text = $("req").value.trim();
    if (!text) { $("req").focus(); return; }
    S.busy = true;
    $("btnRun").disabled = true;
    $("approval").classList.add("hidden");
    S.lastReportHtml = "";
    $("report").innerHTML = '<div class="empty">AI 正在自由设计电路、建图并运行仿真迭代…</div>';
    renderSteps(null);
    $("metricsCard").style.display = "none";
    $("downloads").innerHTML = "";
    $("runMeta").textContent = "提交中…";
    ["stepsSrc", "metricsSrc", "reportSrc"].forEach((id) => {
      const el = $(id);
      if (el) { el.textContent = "本次运行（进行中）"; el.className = "src-tag live"; }
    });
    try {
      const forceDesign = $("forceDesign") ? $("forceDesign").checked : false;
      const r = await api("/api/run", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ requirement: text, force_design: forceDesign })
      });
      if (r.error) { $("runMeta").textContent = "错误：" + r.error; S.busy = false; $("btnRun").disabled = false; return; }
      S.runId = r.run_id;
      S.liveRunId = r.run_id;
      poll();
    } catch (e) {
      $("runMeta").textContent = "请求失败：" + e;
      S.busy = false; $("btnRun").disabled = false;
    }
  }

  async function approve(flag) {
    if (!S.runId) return;
    $("approval").classList.add("hidden");
    $("btnApprove").disabled = true;
    $("btnReject").disabled = true;
    try {
      await api("/api/approve", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run_id: S.runId, approve: flag })
      });
      S.busy = flag;
      S.timer = setTimeout(poll, 700);
    } finally {
      $("btnApprove").disabled = false;
      $("btnReject").disabled = false;
    }
  }

  function loadRun(runId) {
    S.runId = runId;
    S.lastReportHtml = "";
    S.busy = false;
    $("btnRun").disabled = false;
    $("approval").classList.add("hidden");
    poll();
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
    $("btnRun").addEventListener("click", startRun);
    $("btnApprove").addEventListener("click", () => approve(true));
    $("btnReject").addEventListener("click", () => approve(false));
    $("btnPcb").addEventListener("click", startPcb);
    $("req").addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") startRun(); });
    try {
      const b = await api("/api/bootstrap");
      S.boot = b;
      const pill = $("llmPill");
      if (b.llm && b.llm.available) {
        pill.textContent = "LLM · " + b.llm.provider + " / " + b.llm.model;
        pill.classList.add("ok");
        $("footModel").textContent = "指标提炼模型：" + b.llm.model + "（OpenAI 兼容接口）";
      } else {
        pill.textContent = "规则解析模式（未检测到 API key）";
        pill.classList.add("warn");
        $("footModel").textContent = "未设置 LLM API key：使用规则解析";
      }
      $("examples").innerHTML = (b.examples || []).map((t, i) =>
        `<span class="chip" data-i="${i}">${esc(t.length > 26 ? t.slice(0, 26) + "…" : t)}</span>`).join("");
      $("examples").querySelectorAll(".chip").forEach((el) => {
        el.addEventListener("click", () => { $("req").value = b.examples[Number(el.dataset.i)]; $("req").focus(); });
      });
      const sel = $("caseSel");
      if (sel) {
        (b.templates || []).forEach((t) => {
          const o = document.createElement("option");
          o.value = t.case || t.id;
          o.textContent = t.title || t.id;
          sel.appendChild(o);
        });
      }
      renderRecent(b.runs);
      renderSteps(null);
      if (b.runs && b.runs.length) {
        loadRun(b.runs[0].run_id);
      }
    } catch (e) {
      $("llmPill").textContent = "后端未连接";
      $("llmPill").classList.add("warn");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
