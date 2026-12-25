// Mark all pins that are NOT listed in `wired` as No-Connected.
// Must be invoked separately from wire drawing (mixing breaks wire.create).
// args: { wired: { REF: ["1", "2", ...], ... } }
// Handles multi-unit components (several placed primitives sharing one designator).
const a = __CLI__.args || {};
const wired = a.wired || {};
const comps = await eda.sch_PrimitiveComponent.getAll();
let n = 0;
const skipped = [];
for (const c of comps) {
  const ref = c.getState_Designator();
  if (!ref) continue;
  const wl = wired[ref];
  if (!wl) { skipped.push(ref); continue; }
  const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  for (const p of pins) {
    if (wl.map(String).includes(String(p.pinNumber))) continue;
    const ap = p.toAsync();
    ap.setState_NoConnected(true);
    await ap.done();
    n++;
  }
}
return { marked: n, skipped };
