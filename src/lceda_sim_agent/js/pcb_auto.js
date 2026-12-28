// Generic PCB prep for ANY project: sync schematic -> auto layout -> auto board outline.
// args: { width_mil?, height_mil?, margin_mil?, min_w_mil?, min_h_mil?, layout? (false=skip), replace_outline? (default true) }
const a = __CLI__.args || {};
await eda.dmt_Project.waitForReady();
let info = null;
for (let i = 0; i < 12; i++) {
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info && info.data && info.data.some(b => b.pcb)) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
const boardInfo = ((info && info.data) || []).find(b => b.pcb);
if (!boardInfo) throw new Error('no PCB document in project');
const pcbUuid = boardInfo.pcb.uuid;
const tabId = await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);

// Always sync schematic -> PCB (a rebuilt / re-designed schematic must not leave stale PCB parts behind)
let comps = await eda.pcb_PrimitiveComponent.getAll();
let imported = false;
try {
  imported = await eda.pcb_Document.importChanges(undefined, true);
} catch (e) {
  imported = false;
}
if (imported) {
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1500, r));
}
comps = await eda.pcb_PrimitiveComponent.getAll();
if (!comps || comps.length === 0) {
  throw new Error('no components on PCB after importChanges: check that every schematic part has a footprint');
}

// ---- auto layout (job model, LCEDA >= 4.1.79) ----
let layoutState = 'skipped';
let layoutMs = 0;
if (a.layout !== false) {
  const t0 = Date.now();
  const job = await eda.pcb_Document.startAutoLayout({});
  const jobId = job && job.jobId;
  if (!jobId) throw new Error('startAutoLayout returned no jobId');
  let st = null;
  for (;;) {
    st = await eda.pcb_Document.getAutoJobStatus(jobId);
    if (!st || ['completed', 'failed', 'canceled'].includes(st.state)) break;
    if (Date.now() - t0 > 120000) {
      try { await eda.pcb_Document.cancelAutoJob(jobId); } catch (e) {}
      break;
    }
    await new Promise(r => eda.sys_Timer.setTimeoutTimer('p' + Date.now(), 800, r));
  }
  layoutState = (st && st.state) || 'unknown';
  layoutMs = Date.now() - t0;
  if (layoutState !== 'completed') throw new Error('auto layout not completed: ' + layoutState);
  await eda.pcb_Document.save();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w2', 800, r));
  comps = await eda.pcb_PrimitiveComponent.getAll();
}

// ---- spread components around their centroid to add breathing room ----
const spread = Number(a.spread || 1.35);
let spreadApplied = 1;
if (a.layout !== false && spread > 1 && comps.length > 1) {
  let sx = 0, sy = 0;
  for (const c of comps) { sx += c.getState_X(); sy += c.getState_Y(); }
  const gx = sx / comps.length, gy = sy / comps.length;
  for (const c of comps) {
    const nx = gx + (c.getState_X() - gx) * spread;
    const ny = gy + (c.getState_Y() - gy) * spread;
    await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), {
      x: nx, y: ny, rotation: c.getState_Rotation(), layer: c.getState_Layer()
    });
  }
  await eda.pcb_Document.save();
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('ws', 500, r));
  comps = await eda.pcb_PrimitiveComponent.getAll();
  spreadApplied = spread;
}

// ---- component bounding box ----
const ids = comps.map(c => c.getState_PrimitiveId());
const bb = await eda.pcb_Primitive.getPrimitivesBBox(ids);
const margin = Number(a.margin_mil || 60);   // 1.5 mm
const minW = Number(a.min_w_mil || 787);     // 20 mm
const minH = Number(a.min_h_mil || 590);     // 15 mm
const bboxW = bb.maxX - bb.minX;
const bboxH = bb.maxY - bb.minY;
const snap = 3.937;  // 0.1 mm in mil
let W = a.width_mil ? Number(a.width_mil) : Math.max(minW, bboxW + 2 * margin);
let H = a.height_mil ? Number(a.height_mil) : Math.max(minH, bboxH + 2 * margin);
W = Math.ceil(W / snap) * snap;
H = Math.ceil(H / snap) * snap;
let cx = (bb.minX + bb.maxX) / 2;
let cy = (bb.minY + bb.maxY) / 2;

// ---- board outline (replace existing outline primitives unless replace_outline=false) ----
let removed = 0;
let keptOutline = false;
try {
  const old = await eda.pcb_PrimitivePolyline.getAll();
  if (old && old.length) {
    if (a.replace_outline === false) {
      const ob = await eda.pcb_Primitive.getPrimitivesBBox(old.map(o => o.getState_PrimitiveId()));
      W = ob.maxX - ob.minX;
      H = ob.maxY - ob.minY;
      cx = (ob.minX + ob.maxX) / 2;
      cy = (ob.minY + ob.maxY) / 2;
      keptOutline = true;
    } else {
      for (const o of old) {
        try { await eda.pcb_PrimitivePolyline.delete(o.getState_PrimitiveId()); removed++; } catch (e) {}
      }
    }
  }
} catch (e) {}
if (!keptOutline) {
  const bx0 = cx - W / 2;
  const by0 = cy - H / 2;
  const poly = eda.pcb_MathPolygon.createPolygon([bx0, by0, 'L', bx0 + W, by0, bx0 + W, by0 + H, bx0, by0 + H, bx0, by0]);
  const outline = await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false);
  if (!outline) throw new Error('board outline failed');
}
await eda.pcb_Document.save();
const placed = comps.map(c => ({ref: c.getState_Designator(), x: c.getState_X(), y: c.getState_Y()}));
return {
  imported: imported,
  count: comps.length,
  layout: layoutState,
  layout_ms: layoutMs,
  spread: spreadApplied,
  bbox: {minX: bb.minX, minY: bb.minY, maxX: bb.maxX, maxY: bb.maxY, width_mil: bboxW, height_mil: bboxH},
  board: {x0: cx - W / 2, y0: cy - H / 2, width_mil: W, height_mil: H, width_mm: W * 25.4 / 1000, height_mm: H * 25.4 / 1000},
  removed_outlines: removed,
  components: placed
};
