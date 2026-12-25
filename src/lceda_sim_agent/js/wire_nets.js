// Connect pins to nets: draw a short stub wire from each pin and put a net label
// on the far end (same label name = same net in LCEDA).
// args: { nets: { REF: { pinNumber: netName, ... }, ... }, len?: 30 }
// Handles multi-unit components (several placed primitives sharing one designator).
const a = __CLI__.args || {};
const nets = a.nets || {};
const LEN = a.len || 30;
const comps = await eda.sch_PrimitiveComponent.getAll();
const byRef = {};
for (const c of comps) {
  const d = c.getState_Designator();
  if (!d) continue;
  (byRef[d] = byRef[d] || []).push(c);
}
const log = { stubs: 0, labels: 0, errors: [] };
function endPoint(p, len) {
  const rot = ((p.rotation % 360) + 360) % 360;
  if (rot === 0) return [p.x + len, p.y];
  if (rot === 180) return [p.x - len, p.y];
  if (rot === 90) return [p.x, p.y + len];
  if (rot === 270) return [p.x, p.y - len];
  return [p.x + len, p.y];
}
for (const [ref, map] of Object.entries(nets)) {
  const list = byRef[ref];
  if (!list || !list.length) { log.errors.push('missing component ' + ref); continue; }
  const byNum = {};
  for (const c of list) {
    const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
    for (const p of pins) byNum[String(p.pinNumber)] = p;
  }
  for (const [pinNo, net] of Object.entries(map)) {
    const p = byNum[String(pinNo)];
    if (!p) { log.errors.push('missing pin ' + ref + '.' + pinNo); continue; }
    const [xe, ye] = endPoint(p, LEN);
    const w = await eda.sch_PrimitiveWire.create([[p.x, p.y, xe, ye]]);
    if (!w) { log.errors.push('wire fail ' + ref + '.' + pinNo); continue; }
    // createNetLabel returns void on success; do not test its return value
    await eda.sch_PrimitiveAttribute.createNetLabel(xe, ye, net);
    log.stubs++;
    log.labels++;
  }
}
return log;
