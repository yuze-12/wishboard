// Add NPTH mounting holes at free board corners (after routing, with DRC rollback).
// args: { hole_mm?: 3.0, inset_mm?: 2.5, clearance_mm?: 0.3, max_holes?: 4, min_board_mm?: [15,15] }
// Returns { created: [{x,y,id}], skipped: [...], drc_after: bool|null, board: {...} }
const a = __CLI__.args || {};
const holeMm = Number(a.hole_mm || 3.0);
const insetMm = Number(a.inset_mm || 2.5);
const clearMm = Number(a.clearance_mm || 0.3);
const maxHoles = Number(a.max_holes || 4);
const minB = a.min_board_mm || [15, 15];
const MIL = 1 / 0.0254;           // mm -> mil
const MM = 0.0254;                // mil -> mm
const holeMil = holeMm * MIL;
const insetMil = insetMm * MIL;
const clearMil = clearMm * MIL;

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

// board outline bbox
let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
const polys = await eda.pcb_PrimitivePolyline.getAll();
for (const pl of (polys || [])) {
  if (pl.getState_Layer() !== 11) continue;
  const pts = (pl.getState_Polygon() || {}).polygon || [];
  let k = 0;
  while (k < pts.length) {
    if (typeof pts[k] === 'number' && typeof pts[k + 1] === 'number') {
      const x = Number(pts[k]), y = Number(pts[k + 1]);
      if (isFinite(x) && isFinite(y)) {
        minX = Math.min(minX, x); maxX = Math.max(maxX, x);
        minY = Math.min(minY, y); maxY = Math.max(maxY, y);
      }
      k += 2;
    } else k += 1;
  }
}
const out = { board: null, created: [], skipped: [], drc_after: null };
if (!isFinite(minX)) { out.skipped.push('no board outline'); return out; }
const W = maxX - minX, H = maxY - minY;
out.board = { width_mm: W * MM, height_mm: H * MM };
if (W * MM < minB[0] || H * MM < minB[1]) {
  out.skipped.push('board ' + (W * MM).toFixed(1) + 'x' + (H * MM).toFixed(1) + ' mm too small for mounting holes');
  return out;
}

// existing pads / vias / tracks
const pads = await eda.pcb_PrimitivePad.getAll();
const existingNpth = (pads || []).filter(p => {
  const h = p.getState_Hole ? p.getState_Hole() : null;
  return h && !(p.getState_Net && p.getState_Net());
});
if (existingNpth.length >= 2) { out.skipped.push('mounting holes already present (' + existingNpth.length + ')'); return out; }
const vias = await eda.pcb_PrimitiveVia.getAll();
const lines = await eda.pcb_PrimitiveLine.getAll();
const obstacles = [];
for (const p of (pads || [])) {
  const shape = p.getState_Pad() || [];
  const w = Number(shape[1] || 0), h = Number(shape[2] || 0);
  obstacles.push({ kind: 'pad', x: Number(p.getState_X()), y: Number(p.getState_Y()), hw: w / 2, hh: h / 2 });
}
for (const v of (vias || [])) {
  const r = Number(v.getState_Diameter() || 0) / 2;
  obstacles.push({ kind: 'via', x: Number(v.getState_X()), y: Number(v.getState_Y()), hw: r, hh: r });
}
for (const l of (lines || [])) {
  const layer = l.getState_Layer();
  if (layer !== 1 && layer !== 2 && !(layer >= 15 && layer <= 30)) continue;
  const w = Number(l.getState_LineWidth() || 0) / 2;
  const x1 = Number(l.getState_StartX()), y1 = Number(l.getState_StartY());
  const x2 = Number(l.getState_EndX()), y2 = Number(l.getState_EndY());
  obstacles.push({ kind: 'line', x: (x1 + x2) / 2, y: (y1 + y2) / 2, hw: Math.abs(x2 - x1) / 2 + w, hh: Math.abs(y2 - y1) / 2 + w });
}
const radius = holeMil / 2;
const need = radius + clearMil;
const free = (cx, cy) => {
  // inside board with edge clearance
  if (cx - need < minX || cx + need > maxX || cy - need < minY || cy + need > maxY) return false;
  for (const o of obstacles) {
    const dx = Math.max(Math.abs(cx - o.x) - o.hw, 0);
    const dy = Math.max(Math.abs(cy - o.y) - o.hh, 0);
    if (Math.hypot(dx, dy) < need) return false;
  }
  return true;
};

const inset = Math.max(insetMil, radius + 10);
const corners = [
  ['bl', minX + inset, minY + inset], ['br', maxX - inset, minY + inset],
  ['tl', minX + inset, maxY - inset], ['tr', maxX - inset, maxY - inset],
];
const outer = holeMil + 8;
const created = [];
for (const [name, x, y] of corners) {
  if (created.length >= maxHoles) break;
  if (!free(x, y)) { out.skipped.push(name + ': occupied'); continue; }
  try {
    const p = await eda.pcb_PrimitivePad.create(12, '', x, y, 0, ['ELLIPSE', outer, outer], '', ['ROUND', holeMil], 0, 0, 0, false, 0);
    if (p) created.push({ corner: name, x: x, y: y, id: p.getState_PrimitiveId ? p.getState_PrimitiveId() : null });
  } catch (e) {
    out.skipped.push(name + ': ' + String((e && e.message) || e));
  }
}
if (!created.length) { out.skipped.push('no free corner for mounting hole'); return out; }
await eda.pcb_Document.save();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('wmh', 600, r));
let drcOk = null;
try { drcOk = await eda.pcb_Drc.check(true, false, false); } catch (e) { drcOk = null; }
out.drc_after = drcOk;
if (drcOk === false) {
  // rollback: remove the holes we just added so the board stays DRC-clean
  try {
    const ids = created.map(c => c.id).filter(Boolean);
    if (ids.length) await eda.pcb_PrimitivePad.delete(ids);
    await eda.pcb_Document.save();
  } catch (e) { out.skipped.push('rollback failed: ' + String((e && e.message) || e)); }
  out.skipped.push('DRC failed after adding holes; rolled back');
  out.created = [];
  return out;
}
out.created = created;
return out;
