// GND copper pour writer (M5): solid copper Fill primitive(s) + stitching via(s), DRC-checked with rollback.
// args: { net: 'GND', layer: 2, fills: [{outer: [x0,y0,'L',...,x0,y0], holes: [[...], ...]}],
//         vias: [{x, y, hole, diameter}], rollback_on_fail?: true }
// The polygon rings come from pour.py (shapely): closed 'L' paths, outer CCW, holes CW (nonzero fill).
const a = __CLI__.args || {};
const net = a.net || 'GND';
const layer = Number(a.layer || 2);
const out = { created_vias: [], created_fills: [], errors: [], drc_passed: null, drc_total: 0,
              drc_violations: [], rolled_back: false };

await eda.dmt_Project.waitForReady();
let info = null;
for (let i = 0; i < 12; i++) {
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info && info.data && info.data.some(b => b.pcb)) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
const boardInfo = ((info && info.data) || []).find(b => b.pcb);
if (!boardInfo) throw new Error('no PCB document in project');
const tabId = await eda.dmt_EditorControl.openDocument(boardInfo.pcb.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);

// remove stale pour primitives from an earlier attempt (fills with our net + stitching vias are left alone:
// this stage only ever runs once per board build)
for (const v of (a.vias || [])) {
  try {
    const via = await eda.pcb_PrimitiveVia.create(net, Number(v.x), Number(v.y), Number(v.hole), Number(v.diameter));
    if (via) out.created_vias.push(via.getState_PrimitiveId());
    else out.errors.push('via create returned undefined');
  } catch (e) { out.errors.push('via: ' + String((e && e.message) || e)); }
}
for (const f of (a.fills || [])) {
  try {
    if (!Array.isArray(f.outer) || f.outer.length < 8) { out.errors.push('fill: bad outer ring'); continue; }
    const rings = [f.outer].concat(f.holes || []);
    const cp = eda.pcb_MathPolygon.createComplexPolygon(rings);
    if (!cp) { out.errors.push('fill: createComplexPolygon returned undefined'); continue; }
    const fill = await eda.pcb_PrimitiveFill.create(layer, cp, net, 0, 10, false);
    if (fill) out.created_fills.push(fill.getState_PrimitiveId());
    else out.errors.push('fill: create returned undefined');
  } catch (e) { out.errors.push('fill: ' + String((e && e.message) || e)); }
}
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('wp', 800, r));
try {
  out.drc_passed = await eda.pcb_Drc.check(true, false, false);
  if (!out.drc_passed) {
    const d = await eda.pcb_Drc.checkDetailed();
    out.drc_total = d.totalCount || 0;
    out.drc_violations = (d.violations || []).slice(0, 30).map(v => ({
      rule: v.ruleName || '', error: v.errorType || '',
      type: (v.obj1Type || '') + ' vs ' + (v.obj2Type || '')
    }));
  }
} catch (e) {
  out.drc_passed = false;
  out.errors.push('drc: ' + String((e && e.message) || e));
}
if (out.drc_passed === false && a.rollback_on_fail !== false) {
  try {
    if (out.created_fills.length) await eda.pcb_PrimitiveFill.delete(out.created_fills);
    if (out.created_vias.length) await eda.pcb_PrimitiveVia.delete(out.created_vias);
    await eda.pcb_Document.save();
    await new Promise(r => eda.sys_Timer.setTimeoutTimer('wr', 500, r));
    try { out.drc_passed_after_rollback = await eda.pcb_Drc.check(true, false, false); } catch (e) {}
    out.rolled_back = true;
  } catch (e) { out.errors.push('rollback: ' + String((e && e.message) || e)); }
}
return out;