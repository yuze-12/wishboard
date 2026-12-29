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
const budget = Math.max(0, maxHoles - existingNpth.length);   // existing holes count toward max_holes
if (budget <= 0) { out.skipped.push('mounting holes already present (' + existingNpth.length + ')'); return out; }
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
const created = [];
const freeAt = (cx, cy, need) => {
  // inside board with edge clearance
  if (cx - need < minX || cx + need > maxX || cy - need < minY || cy + need > maxY) return false;
  for (const o of obstacles) {
    const dx = Math.max(Math.abs(cx - o.x) - o.hw, 0);
    const dy = Math.max(Math.abs(cy - o.y) - o.hh, 0);
    if (Math.hypot(dx, dy) < need) return false;
  }
  for (const c of created) {
    if (Math.hypot(cx - c.x, cy - c.y) < (need + c.need)) return false; // keep holes apart
  }
  return true;
};

// M4 avoidance: when a corner is occupied, shrink the inset / slide the hole along the two
// adjacent edges (up to 30% of the edge) and finally shrink the hole (3.0 -> 2.5 -> 2.2 mm).
const sizesMm = [holeMm];
for (const alt of [2.5, 2.2]) {
  if (alt < holeMm - 0.01 && alt >= 2.0) sizesMm.push(alt);
}
const doneCorners = new Set();
const failReason = {};
for (const sz of sizesMm) {
  if (created.length >= budget) break;
  const hm = sz * MIL;
  const need = hm / 2 + clearMil;
  const ins0 = Math.max(insetMil, hm / 2 + 10);
  const insets = Array.from(new Set([ins0, Math.max(need + 2, (ins0 + need) / 2), need + 2])).sort((a, b) => b - a);
  const step = Math.max(hm * 0.75, 30);
  for (const [name, sx, sy] of [['bl', 1, 1], ['br', -1, 1], ['tl', 1, -1], ['tr', -1, -1]]) {
    if (created.length >= budget) break;
    if (doneCorners.has(name)) continue;
    const bx = sx > 0 ? minX : maxX, by = sy > 0 ? minY : maxY;
    const cands = [];
    for (const ins of insets) cands.push([bx + sx * ins, by + sy * ins, 0]);
    // slide along the horizontal edge (x) then the vertical edge (y)
    const ins = insets[0];
    const maxSl = Math.floor(Math.min(0.30 * W, 0.30 * H) / step);
    for (let k = 1; k <= maxSl; k++) cands.push([bx + sx * (ins + k * step), by + sy * ins, 1]);
    for (let k = 1; k <= maxSl; k++) cands.push([bx + sx * ins, by + sy * (ins + k * step), 2]);
    let placed = null;
    for (const [x, y, slid] of cands) {
      if (freeAt(x, y, need)) { placed = { x: x, y: y, slid: slid }; break; }
    }
    if (!placed) { failReason[name] = 'occupied'; continue; }
    try {
      const outer = hm + 8;
      const p = await eda.pcb_PrimitivePad.create(12, '', placed.x, placed.y, 0, ['ELLIPSE', outer, outer], '', ['ROUND', hm], 0, 0, 0, false, 0);
      if (p) {
        created.push({ corner: name, x: placed.x, y: placed.y, hole_mm: sz, need: need,
          slid: placed.slid === 1 ? 'along-x' : (placed.slid === 2 ? 'along-y' : 'corner'),
          id: p.getState_PrimitiveId ? p.getState_PrimitiveId() : null });
        doneCorners.add(name);
      }
    } catch (e) {
      failReason[name] = String((e && e.message) || e);
    }
  }
}
for (const name of ['bl', 'br', 'tl', 'tr']) {
  if (!doneCorners.has(name)) out.skipped.push(name + ': ' + (failReason[name] || 'occupied'));
}
if (!created.length) { out.skipped.push('no free spot for mounting hole (corner/slide/shrink all failed)'); return out; }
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
for (const c of created) delete c.need;
out.created = created;
return out;
