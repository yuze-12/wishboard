// Create a new .eprj3 project and open its schematic page.
// args: { friendly, name, description? }
const a = __CLI__.args || {};
const friendly = a.friendly;
const name = a.name;
if (!friendly || !name) throw new Error('friendly and name are required');
const uuid = await eda.dmt_Project.createProject(
  friendly, name, undefined, undefined,
  a.description || 'lceda-sim-agent case project',
  undefined, EDMT_ProjectFileFormat.EPRJ3
);
await eda.dmt_Project.openProject(uuid);
await eda.dmt_Project.waitForReady();
let info = null;
for (let i = 0; i < 12; i++) {
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info && info.data && info.data.some(b => b.schematic)) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
const board = (info?.data || []).find(b => b.schematic);
if (!board) throw new Error('project opened but no schematic board found');
const pageUuid = board.schematic.page[0].uuid;
const tabId = await eda.dmt_EditorControl.openDocument(pageUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
return {
  project: friendly,
  name: name,
  uuid: uuid,
  board: board.name,
  sch: board.schematic.name,
  page: board.schematic.page[0].name,
  pcb: board.pcb ? board.pcb.name : null,
  pcbUuid: board.pcb ? board.pcb.uuid : null,
};
