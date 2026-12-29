// Read-only PCB geometry dump for the pre-order DFM self check.
// Returns board outline bbox (mil), components + pads, vias, tracks (copper lines), pours / strings count.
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

const out = {
  board: null, components: [], pads: [], vias: [], lines: [],
  pours: 0, fills: 0, strings: 0, layers: [],
  counts: { components: 0, pads: 0, vias: 0, lines: 0, fills: 0 },
};

// ---- board outline (layer 11) bbox from polyline polygons
let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity, outlinePts = 0;
try {
  const polys = await eda.pcb_PrimitivePolyline.getAll();
  for (const pl of (polys || [])) {
    if (pl.getState_Layer() !== 11) continue;
    const poly = pl.getState_Polygon() || {};
    const pts = poly.polygon || [];
    // polygon format: [x0, y0, 'L', x1, y1, x2, y2, ...] -> numbers come in (x, y) pairs
    let k = 0;
    while (k < pts.length) {
      if (typeof pts[k] === 'number' && typeof pts[k + 1] === 'number') {
        const x = Number(pts[k]), y = Number(pts[k + 1]);
        if (isFinite(x) && isFinite(y)) {
          if (x < minX) minX = x; if (x > maxX) maxX = x;
          if (y < minY) minY = y; if (y > maxY) maxY = y;
          outlinePts++;
        }
        k += 2;
      } else {
        k += 1;
      }
    }
  }
} catch (e) {}
if (outlinePts > 0 && isFinite(minX)) {
  out.board = {
    x0: minX, y0: minY, x1: maxX, y1: maxY,
    width_mil: maxX - minX, height_mil: maxY - minY,
    width_mm: (maxX - minX) * 0.0254, height_mm: (maxY - minY) * 0.0254,
  };
}

// ---- layers
try {
  const ls = await eda.pcb_Layer.getAllLayers();
  out.layers = (ls || []).map(l => ({ id: l.id ?? l.layerId, name: l.name, type: l.type }));
} catch (e) {}

// ---- components
const compByRef = {};
try {
  const comps = await eda.pcb_PrimitiveComponent.getAll();
  out.counts.components = (comps || []).length;
  for (const c of (comps || [])) {
    const ref = c.getState_Designator() || '';
    const fp = (c.getState_Footprint() || {}).name || '';
    const item = {
      ref: ref, footprint: fp, layer: c.getState_Layer(),
      x: Number(c.getState_X()), y: Number(c.getState_Y()),
      rotation: Number(c.getState_Rotation()) || 0,
      supplier: c.getState_SupplierId ? (c.getState_SupplierId() || '') : '',
      value: (c.getState_OtherProperty && (c.getState_OtherProperty() || {}).Value) || '',
      pads: [],
    };
    compByRef[ref] = item;
    out.components.push(item);
  }
} catch (e) {}

// ---- pads (absolute coordinates, mil)
const padToRef = {};
const compIdToRef = [];
try {
  const comps = await eda.pcb_PrimitiveComponent.getAll();
  for (const c of (comps || [])) {
    const ref = c.getState_Designator() || '';
    const cid = c.getState_PrimitiveId() || '';
    if (cid && ref) compIdToRef.push([cid, ref]);
  }
  // longest prefix first so a component id never shadows a longer one
  compIdToRef.sort((a, b) => b[0].length - a[0].length);
} catch (e) {}
function refOfPad(pid) {
  for (const [cid, ref] of compIdToRef) {
    if (pid === cid || pid.indexOf(cid) === 0) return ref;
  }
  return '';
}
try {
  const pads = await eda.pcb_PrimitivePad.getAll();
  out.counts.pads = (pads || []).length;
  for (const p of (pads || [])) {
    const pid = p.getState_PrimitiveId() || '';
    const shape = p.getState_Pad() || [];
    const w = Number(shape[1] || 0), h = Number(shape[2] || 0);
    const holeRaw = p.getState_Hole ? p.getState_Hole() : null;
    let hole = null;
    if (Array.isArray(holeRaw)) {
      // hole format: ['ROUND', diameter] (or ['SLOT', w, h])
      const nums = holeRaw.filter(v => typeof v === 'number' || (typeof v === 'string' && /^\d+(\.\d+)?$/.test(v)));
      hole = nums.length ? Number(nums[0]) || null : null;
    } else if (typeof holeRaw === 'number') hole = holeRaw;
    else if (holeRaw && typeof holeRaw === 'object') hole = Number(holeRaw.diameter || holeRaw.size || 0) || null;
    const item = {
      id: pid, ref: refOfPad(pid), num: p.getState_PadNumber() || '',
      net: p.getState_Net() || '', layer: p.getState_Layer(),
      x: Number(p.getState_X()), y: Number(p.getState_Y()),
      rotation: Number(p.getState_Rotation()) || 0,
      shape: shape[0] || '', w: w, h: h, hole: hole,
    };
    out.pads.push(item);
    if (item.ref && compByRef[item.ref]) compByRef[item.ref].pads.push({ num: item.num, net: item.net, x: item.x, y: item.y, w: w, h: h });
  }
} catch (e) {}

// ---- vias
try {
  const vias = await eda.pcb_PrimitiveVia.getAll();
  out.counts.vias = (vias || []).length;
  for (const v of (vias || [])) {
    out.vias.push({
      x: Number(v.getState_X()), y: Number(v.getState_Y()),
      hole: Number(v.getState_HoleDiameter()), diameter: Number(v.getState_Diameter()),
      net: v.getState_Net() || '',
    });
  }
} catch (e) {}

// ---- tracks (copper lines)
try {
  const lines = await eda.pcb_PrimitiveLine.getAll();
  const arr = (lines || []);
  out.counts.lines = arr.length;
  for (const l of arr) {
    const layer = l.getState_Layer();
    // copper layers only (1=top, 2=bottom, 15+ inner); silkscreen lines inside footprints are not listed here
    if (layer !== 1 && layer !== 2 && !(layer >= 15 && layer <= 30)) continue;
    out.lines.push({
      net: l.getState_Net() || '', layer: layer, width: Number(l.getState_LineWidth()),
      x1: Number(l.getState_StartX()), y1: Number(l.getState_StartY()),
      x2: Number(l.getState_EndX()), y2: Number(l.getState_EndY()),
    });
  }
} catch (e) {}

// ---- pours / fills / strings
try { out.pours = (await eda.pcb_PrimitivePour.getAll()).length; } catch (e) {}
try {
  const fills = await eda.pcb_PrimitiveFill.getAll();
  out.fills = (fills || []).length;
  out.counts.fills = out.fills;
} catch (e) {}
try { out.strings = (await eda.pcb_PrimitiveString.getAll()).length; } catch (e) {}
return out;
