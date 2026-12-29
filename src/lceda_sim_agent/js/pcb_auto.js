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

// ---- locked positions (reuse a previously validated layout, e.g. template cache)
const locked = (a.locked && typeof a.locked === 'object') ? a.locked : {};
const lockedRefs = new Set(Object.keys(locked));
if (lockedRefs.size) {
  const compsLock = await eda.pcb_PrimitiveComponent.getAll();
  let nLocked = 0;
  for (const c of compsLock) {
    const ref = c.getState_Designator() || '';
    const lp = locked[ref];
    if (!lp || typeof lp.x !== 'number' || typeof lp.y !== 'number') continue;
    await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), {
      x: lp.x, y: lp.y,
      rotation: (typeof lp.rotation === 'number' ? lp.rotation : c.getState_Rotation()),
      layer: (lp.layer || c.getState_Layer()),
    });
    nLocked++;
  }
  if (nLocked) {
    await eda.pcb_Document.save();
    await new Promise(r => eda.sys_Timer.setTimeoutTimer('wl', 500, r));
    comps = await eda.pcb_PrimitiveComponent.getAll();
  }
}

// ---- rule-based placement refinement: decoupling / bypass caps near their IC power pin ----
let layoutRules = { enabled: false, moved: [], moved_connectors: [], locked: Array.from(lockedRefs), skipped: [] };
if (a.layout !== false && a.layout_rules !== false) {
  try {
    const compsNow = await eda.pcb_PrimitiveComponent.getAll();
    const padsNow = await eda.pcb_PrimitivePad.getAll();
    // map pad -> component by primitiveId prefix
    const compList = compsNow.map(c => ({
      c: c, ref: c.getState_Designator() || '', id: c.getState_PrimitiveId() || '',
      x: Number(c.getState_X()), y: Number(c.getState_Y()),
      rot: Number(c.getState_Rotation()) || 0, layer: c.getState_Layer(), pads: [],
    })).sort((p, q) => q.id.length - p.id.length);
    for (const p of (padsNow || [])) {
      const pid = p.getState_PrimitiveId() || '';
      const owner = compList.find(o => o.id && pid.indexOf(o.id) === 0);
      if (!owner) continue;
      owner.pads.push({ net: p.getState_Net() || '', x: Number(p.getState_X()), y: Number(p.getState_Y()),
                        w: Number((p.getState_Pad() || [])[1] || 0), h: Number((p.getState_Pad() || [])[2] || 0),
                        num: p.getState_PadNumber() || '' });
    }
    const bboxOf = (o) => {
      if (!o.pads.length) return { x0: o.x, y0: o.y, x1: o.x, y1: o.y };
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const p of o.pads) {
        const w = Math.max(p.w, p.h) / 2 + 12;
        x0 = Math.min(x0, p.x - w); x1 = Math.max(x1, p.x + w);
        y0 = Math.min(y0, p.y - w); y1 = Math.max(y1, p.y + w);
      }
      return { x0, y0, x1, y1 };
    };
    const boxes = new Map(compList.map(o => [o.ref, bboxOf(o)]));
    const overlaps = (ref, bx, pad) => {
      for (const o of compList) {
        if (o.ref === ref) continue;
        const b = boxes.get(o.ref);
        if (bx.x0 < b.x1 + pad && bx.x1 > b.x0 - pad && bx.y0 < b.y1 + pad && bx.y1 > b.y0 - pad) return true;
      }
      return false;
    };
    const isGnd = (n) => /^(GND|AGND|DGND|VSS)$/i.test(n || '');
    const isConnector = (ref) => /^(J|CN|CON|XP|HDR|XJ)\d*/i.test(ref) || /^P\d+$/i.test(ref);
    const ics = compList.filter(o => /^U/i.test(o.ref));
    const caps = compList.filter(o => /^C/i.test(o.ref) && o.pads.length === 2);
    const moved = [];
    for (const cap of caps) {
      if (lockedRefs.has(cap.ref)) continue;
      const gndPad = cap.pads.find(p => isGnd(p.net));
      const sigPad = cap.pads.find(p => !isGnd(p.net));
      if (!gndPad || !sigPad) continue;
      // find an IC with a pad on the cap's non-GND net
      let targetIc = null, targetPad = null;
      for (const ic of ics) {
        const tp = ic.pads.find(p => p.net === sigPad.net && p.net);
        if (tp) { targetIc = ic; targetPad = tp; break; }
      }
      if (!targetIc) continue;
      // direction: from IC center toward the power pad (outward), fallback +x
      let dx = targetPad.x - targetIc.x, dy = targetPad.y - targetIc.y;
      const len = Math.hypot(dx, dy) || 1;
      dx /= len; dy /= len;
      if (len < 1) { dx = 1; dy = 0; }
      // distance from IC center to the IC bbox exit along (dx,dy)
      const ib = boxes.get(targetIc.ref) || { x0: targetIc.x - 50, y0: targetIc.y - 50, x1: targetIc.x + 50, y1: targetIc.y + 50 };
      const ibPad = 15; // extra safety margin around the IC body
      const exitT = (dirX, dirY) => {
        const tx = dirX > 1e-6 ? (ib.x1 + ibPad - targetIc.x) / dirX : (dirX < -1e-6 ? (ib.x0 - ibPad - targetIc.x) / dirX : Infinity);
        const ty = dirY > 1e-6 ? (ib.y1 + ibPad - targetIc.y) / dirY : (dirY < -1e-6 ? (ib.y0 - ibPad - targetIc.y) / dirY : Infinity);
        const t = Math.min(tx, ty);
        return (isFinite(t) && t > 0) ? t : 0;
      };
      const capHalf = Math.max(sigPad.w, sigPad.h, 30) / 2 + 15;
      const gap = 45; // mil clearance between cap bbox and IC bbox
      const dirs = [[dx, dy], [-dy, dx], [dy, -dx], [-dx, -dy], [1, 0], [-1, 0], [0, 1], [0, -1]];
      let placed = null;
      for (const [ux, uy] of dirs) {
        const t = exitT(ux, uy) + gap + capHalf;
        const nx = targetIc.x + ux * t, ny = targetIc.y + uy * t;
        const bx = { x0: nx - capHalf, y0: ny - capHalf, x1: nx + capHalf, y1: ny + capHalf };
        if (!overlaps(cap.ref, bx, 22)) { placed = { x: nx, y: ny }; break; }
      }
      if (!placed) { layoutRules.skipped.push(cap.ref + ': no free slot near ' + targetIc.ref); continue; }
      await eda.pcb_PrimitiveComponent.modify(cap.c.getState_PrimitiveId(), {
        x: placed.x, y: placed.y, rotation: cap.rot, layer: cap.layer,
      });
      const oldBox = boxes.get(cap.ref);
      boxes.set(cap.ref, { x0: placed.x - capHalf, y0: placed.y - capHalf, x1: placed.x + capHalf, y1: placed.y + capHalf });
      moved.push({ ref: cap.ref, near: targetIc.ref, net: sigPad.net, from: [Math.round(cap.x), Math.round(cap.y)], to: [Math.round(placed.x), Math.round(placed.y)], old_box: oldBox });
    }
    // ---- connectors to the board edge (edge-facing placement + rotation: pin row parallel to the edge) ----
    const movedConnectors = [];
    const conns = compList.filter(o => isConnector(o.ref) && !lockedRefs.has(o.ref));
    const normRot = (a) => ((Math.round(Number(a) || 0) % 360) + 360) % 360;
    if (conns.length) {
      let bx0 = Infinity, by0 = Infinity, bx1 = -Infinity, by1 = -Infinity;
      for (const o of compList) {
        const b = boxes.get(o.ref);
        bx0 = Math.min(bx0, b.x0); by0 = Math.min(by0, b.y0);
        bx1 = Math.max(bx1, b.x1); by1 = Math.max(by1, b.y1);
      }
      for (const conn of conns) {
        const b = boxes.get(conn.ref);
        const bw0 = b.x1 - b.x0, bh0 = b.y1 - b.y0;
        const cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
        // pad-row axis in world coords: 'x' (row horizontal) or 'y' (row vertical)
        let axis = null;
        if (conn.pads.length >= 2) {
          const xs = conn.pads.map(p => p.x), ys = conn.pads.map(p => p.y);
          const spanX = Math.max.apply(null, xs) - Math.min.apply(null, xs);
          const spanY = Math.max.apply(null, ys) - Math.min.apply(null, ys);
          if (Math.max(spanX, spanY) > 1) axis = spanX >= spanY ? 'x' : 'y';
        }
        const rot0 = normRot(conn.rot);
        const dists = [
          ['left', cx - bx0], ['right', bx1 - cx], ['bottom', cy - by0], ['top', by1 - cy],
        ].sort((p, q) => p[1] - q[1]);
        let placed = null, chosen = null, chosenRot = rot0;
        for (const [side] of dists) {
          // edge-facing: pin row parallel to the board edge (left/right edge -> vertical row 'y';
          // top/bottom edge -> horizontal row 'x'); rotate 90 deg when the row is perpendicular
          const wantAxis = (side === 'left' || side === 'right') ? 'y' : 'x';
          const rotate = !!axis && axis !== wantAxis;
          const rot = rotate ? ((rot0 + 90) % 360) : rot0;
          const bw = rotate ? bh0 : bw0, bh = rotate ? bw0 : bh0;
          for (const inset of [0, 15, 30, 50]) {
            let nx = cx, ny = cy;
            if (side === 'left') { nx = bx0 + bw / 2 + inset; ny = Math.min(Math.max(cy, by0 + bh / 2), by1 - bh / 2); }
            else if (side === 'right') { nx = bx1 - bw / 2 - inset; ny = Math.min(Math.max(cy, by0 + bh / 2), by1 - bh / 2); }
            else if (side === 'bottom') { ny = by0 + bh / 2 + inset; nx = Math.min(Math.max(cx, bx0 + bw / 2), bx1 - bw / 2); }
            else { ny = by1 - bh / 2 - inset; nx = Math.min(Math.max(cx, bx0 + bw / 2), bx1 - bw / 2); }
            const nb = { x0: nx - bw / 2, y0: ny - bh / 2, x1: nx + bw / 2, y1: ny + bh / 2 };
            if (!overlaps(conn.ref, nb, 18)) { placed = { x: nx, y: ny }; chosen = side; chosenRot = rot; break; }
          }
          if (placed) break;
        }
        if (!placed) { layoutRules.skipped.push(conn.ref + ': no free edge slot'); continue; }
        const rotated = chosenRot !== rot0;
        await eda.pcb_PrimitiveComponent.modify(conn.c.getState_PrimitiveId(), {
          x: placed.x, y: placed.y, rotation: chosenRot, layer: conn.layer,
        });
        const bw = rotated ? bh0 : bw0, bh = rotated ? bw0 : bh0;
        boxes.set(conn.ref, { x0: placed.x - bw / 2, y0: placed.y - bh / 2, x1: placed.x + bw / 2, y1: placed.y + bh / 2 });
        movedConnectors.push({ ref: conn.ref, side: chosen, rotated: rotated, rotation: chosenRot,
          from: [Math.round(conn.x), Math.round(conn.y)], to: [Math.round(placed.x), Math.round(placed.y)] });
      }
    }
    if (moved.length || movedConnectors.length) {
      await eda.pcb_Document.save();
      await new Promise(r => eda.sys_Timer.setTimeoutTimer('wr', 500, r));
      comps = await eda.pcb_PrimitiveComponent.getAll();
    }
    layoutRules = { enabled: true, moved: moved, moved_connectors: movedConnectors, locked: Array.from(lockedRefs), skipped: layoutRules.skipped };
  } catch (e) {
    layoutRules = { enabled: true, moved: [], moved_connectors: [], locked: Array.from(lockedRefs), skipped: ['error: ' + String((e && e.message) || e)] };
  }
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
  layout_rules: layoutRules,
  components: placed
};
