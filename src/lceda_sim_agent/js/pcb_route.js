// Autoroute (ultra-fast engine) + DRC.
// args: { rules?: {clearance, padClearance, edge}, skip_nets?: [], timeout_s? }
const a = __CLI__.args || {};
const rules = Object.assign({ clearance: 10, padClearance: 10, edge: 12 }, a.rules || {});
const timeoutMs = Number(a.timeout_s || 180) * 1000;
await eda.pcb_Document.save();
await eda.pcb_Document.clearRouting();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w0', 500, r));
const t0 = Date.now();
const job = await eda.pcb_Document.startAutoRouting({
  optimization: 2,
  engineConfig: { rules: rules, keepExisting: true, skipNets: a.skip_nets || [] }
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
