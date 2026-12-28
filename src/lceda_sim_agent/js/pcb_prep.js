// Prepare PCB: open PCB document, draw board outline (Edge.Cuts layer 11), sync schematic -> PCB.
// args: { width_mil, height_mil, force? }
const a = __CLI__.args || {};
const W = Number(a.width_mil || 1180);
const H = Number(a.height_mil || 788);
await eda.dmt_Project.waitForReady();
let info = null;
for (let i = 0; i < 12; i++) {
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info && info.data && info.data.some(b => b.schematic && b.pcb)) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
const board = ((info && info.data) || []).find(b => b.schematic && b.pcb);
if (!board) throw new Error('no PCB document in project');
const pcbUuid = board.pcb.uuid;
const tabId = await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);

let comps = await eda.pcb_PrimitiveComponent.getAll();
let outlineId = null;
let createdOutline = false;
let imported = false;
if (a.force || !comps || comps.length === 0) {
  const x0 = -W / 2;
  const y0 = -H / 2;
  const poly = eda.pcb_MathPolygon.createPolygon([x0, y0, 'L', x0 + W, y0, x0 + W, y0 + H, x0, y0 + H, x0, y0]);
  const outline = await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false);
  if (!outline) throw new Error('board outline failed');
  outlineId = outline.getState_PrimitiveId();
  createdOutline = true;
  imported = await eda.pcb_Document.importChanges(undefined, true);
  if (!imported) throw new Error('importChanges failed');
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1500, r));
  comps = await eda.pcb_PrimitiveComponent.getAll();
}
await eda.pcb_Document.save();
return {
  pcbUuid: pcbUuid,
  tabId: tabId,
  outlineId: outlineId,
  createdOutline: createdOutline,
  imported: imported,
  count: (comps || []).length,
  refs: (comps || []).map(c => c.getState_Designator()).sort()
};
