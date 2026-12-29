// Autoroute (ultra-fast engine) + DRC.
// args: { rules?: {clearance, padClearance, edge}, skip_nets?: [], timeout_s? }
const a = __CLI__.args || {};
const rules = Object.assign({ clearance: 10, padClearance: 10, edge: 12 }, a.rules || {});
const timeoutMs = Number(a.timeout_s || 180) * 1000;
await eda.pcb_Document.save();
await eda.pcb_Document.clearRouting();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w0', 500, r));
const t0 = Date.now();
// M6: widen power rails. Detect power nets from pads and hand them to the ultra-fast engine
// as net class(es): per-net width from a.power_widths (mil, keyed by net name, from
// IPC-2221 current estimate) or the fallback a.power_width_mil (default 24 mil).
const engineConfig = { rules: rules, keepExisting: true, skipNets: a.skip_nets || [] };
const powerNets = [];
const powerPlan = {};
const widthByNet = {};
for (const [k, v] of Object.entries(a.power_widths || {})) {
  const w = Number(v || 0);
  if (w > 0) widthByNet[String(k).trim().toUpperCase()] = w;
}
const pw = Number(a.power_width_mil || 0);
if (pw > 0 || Object.keys(widthByNet).length) {
  const isPower = (n) => {
    const s = String(n || '').trim().toUpperCase();
    if (!s) return false;
    if (/GND/.test(s)) return false;
    if (/^(A|D|P)?V(CC|DD|EE|BUS|BAT|USB|SYS|REF|REG|DDIO|DDA|PP)/.test(s)) return true;
    if (/^(PWR|POWER)/.test(s)) return true;
    if (/^[+-]?\d+(V\d+)?(L)?$/.test(s) && /V/.test(s)) return true;   // 3V3 / 5V / 12V / 1V8
    if (/^[+-]?V\d+(V\d+)?$/.test(s)) return true;                      // V5 / V12 / V3V3
    return false;
  };
  try {
    const pads = await eda.pcb_PrimitivePad.getAll();
    const seen = {};
    const skip = new Set((a.skip_nets || []).map(x => String(x).toLowerCase()));
    for (const p of (pads || [])) {
      const n = p.getState_Net() || '';
      if (!n || seen[n] || skip.has(String(n).toLowerCase())) continue;
      if (isPower(n)) { seen[n] = 1; powerNets.push(n); }
    }
  } catch (e) {}
  if (powerNets.length) {
    const neckDefault = Number(a.power_neck_mil || 0) || 10;
    const groups = {};
    for (const n of powerNets) {
      const w = widthByNet[String(n).trim().toUpperCase()] || pw;
      if (!(w > 0)) continue;
      powerPlan[n] = w;
      (groups[w] = groups[w] || []).push(n);
    }
    engineConfig.classes = Object.keys(groups).map((w) => ({
      name: 'power_' + w, nets: groups[w], width: Number(w),
      neck: Math.min(neckDefault, Number(w)), priority: 3,
    }));
  }
}
const job = await eda.pcb_Document.startAutoRouting({
  optimization: 2,
  engineConfig: engineConfig
});
const jobId = job && job.jobId;
if (!jobId) throw new Error('startAutoRouting returned no jobId');
let st = null;
for (;;) {
  st = await eda.pcb_Document.getAutoJobStatus(jobId);
  if (!st || ['completed', 'failed', 'canceled'].includes(st.state)) break;
  if (Date.now() - t0 > timeoutMs) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('p' + Date.now(), 1000, r));
}
if (!st || st.state !== 'completed') {
  try { await eda.pcb_Document.cancelAutoJob(jobId); } catch (e) {}
  throw new Error('autoroute not completed: ' + (st && st.state));
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1800, r));
let log = null;
try { log = await eda.pcb_Document.getAutoJobLog(jobId); } catch (e) {}
const writeback = ((log && log.logs) || []).map(l => l.message).find(m => /已写回/.test(m)) || '';
const passed = await eda.pcb_Drc.check(true, false, false);
let detail = null;
if (!passed) {
  try { detail = await eda.pcb_Drc.checkDetailed(); } catch (e) { detail = { error: String((e && e.message) || e) }; }
}
const violations = detail && detail.violations ? detail.violations : [];
return {
  autoroute: st.state,
  power_nets: powerNets,
  power_widths_plan: powerPlan,
  power_width_mil: Object.keys(powerPlan).length ? Math.max(...Object.values(powerPlan)) : 0,
  route_ms: Date.now() - t0,
  writeback: writeback,
  drc_passed: passed,
  drc_total: detail ? (detail.totalCount || violations.length || 0) : 0,
  drc_violations: violations.slice(0, 30).map(v => ({
    rule: v.ruleName || '',
    type: (v.obj1Type || '') + ' vs ' + (v.obj2Type || ''),
    desc: (v.description || '').slice(0, 160)
  }))
};
