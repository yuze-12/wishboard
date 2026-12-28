// Place PCB components.
// args: { positions: { REF: [x_mil, y_mil] | {x, y, rotation?} } }
const a = __CLI__.args || {};
const POS = a.positions || {};
const comps = await eda.pcb_PrimitiveComponent.getAll();
const placed = [];
const missing = [];
const unplaced = [];
for (const ref of Object.keys(POS)) {
  const c = (comps || []).find(x => x.getState_Designator() === ref);
  if (!c) { missing.push(ref); continue; }
  const p = POS[ref];
  const x = Array.isArray(p) ? Number(p[0]) : Number(p.x);
  const y = Array.isArray(p) ? Number(p[1]) : Number(p.y);
  const rotation = (!Array.isArray(p) && p && p.rotation) ? Number(p.rotation) : 0;
  await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), { x: x, y: y, rotation: rotation, layer: 1 });
  placed.push(ref);
}
for (const c of (comps || [])) {
  const r = c.getState_Designator();
  if (!(r in POS)) unplaced.push(r);
}
await eda.pcb_Document.save();
return { placed: placed, missing: missing, unplaced: unplaced, count: (comps || []).length };
