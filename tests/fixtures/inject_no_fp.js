// Test fixture: add a symbol-only resistor (no footprint, no device) with two stub wires
// and net labels, so the auto-footprint stage has something to fix.
// args: { ref?: "R99", value?: "10k", x?: 1400, y?: 900, symQuery?: "电阻", symRe?: "电阻" }
const a = __CLI__.args || {};
const ref = a.ref || 'R99';
const value = a.value === undefined ? '10k' : a.value;
const x = Number(a.x || 1400), y = Number(a.y || 900);
let _tid = 0;
function sleep(ms) { return new Promise(r => eda.sys_Timer.setTimeoutTimer('inj' + (_tid++), ms, r)); }
async function retry(fn, n) {
  let last = null;
  for (let i = 0; i < (n || 16); i++) {
    try { return await fn(); } catch (e) { last = e; await sleep(1500); }
  }
  throw last;
}
await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 10; i++) {
  pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  if (pages && pages.length) break;
  await sleep(800);
}
const tabId = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
const symQuery = a.symQuery || '电阻';
const symRe = new RegExp(a.symRe || '电阻_Resistor|^电阻$');
const syms = await retry(() => eda.lib_Symbol.search(symQuery, undefined, undefined, undefined, 8, 1));
const s = syms.find(v => symRe.test(v.name)) || syms[0];
const comp = await eda.sch_PrimitiveComponent.create({libraryType: '2', libraryUuid: s.libraryUuid, uuid: s.uuid}, x, y, undefined, 0, false, true, true);
const id = comp.getState_PrimitiveId();
await eda.sch_PrimitiveComponent.modify(id, value ? {designator: ref, otherProperty: {Value: value}} : {designator: ref});
await sleep(800);
const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
const pinList = [];
for (const p of pins) {
  const px = p.x, py = p.y;
  const left = px < x;
  const xe = left ? px - 40 : px + 40;
  await eda.sch_PrimitiveWire.create([[px, py, xe, py]]);
  await eda.sch_PrimitiveAttribute.createNetLabel(xe, py, left ? 'AAA' : 'BBB');
  pinList.push({ n: String(p.pinNumber), x: px, y: py });
}
await sleep(1200);
await eda.sch_Document.save();
return { ref: ref, value: value, sym: s.name, id: id, pins: pinList };
