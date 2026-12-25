// Clear all primitives on the active schematic page (net labels, wires, components).
// Used when rebuilding a case project in place.
const out = {};
const targets = [
  [eda.sch_PrimitiveAttribute, 'attrs'],
  [eda.sch_PrimitiveWire, 'wires'],
  [eda.sch_PrimitiveComponent, 'comps'],
];
for (const [cls, name] of targets) {
  let ids = [];
  try {
    ids = await cls.getAllPrimitiveId();
  } catch (e) {
    out[name + '_err'] = String(e && e.message || e).slice(0, 120);
    continue;
  }
  let n = 0;
  const errs = [];
  for (const id of (ids || [])) {
    try {
      await cls.delete(id);
      n++;
    } catch (e) {
      errs.push(String(e && e.message || e).slice(0, 60));
    }
  }
  out[name] = n;
  if (errs.length) out[name + '_errs'] = errs.slice(0, 3);
}
return out;
