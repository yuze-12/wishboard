// Export fabrication data: Gerber zip, BOM (xlsx), pick&place (csv), optional STEP, PCB screenshot.
// args: { out_dir (absolute, forward slashes), name, step? }
const a = __CLI__.args || {};
const dir = a.out_dir;
if (!dir) throw new Error('out_dir required');
const name = a.name || 'board';
await eda.pcb_Document.save();
const res = { dir: dir, files: {}, ok: {} };
const gerber = await eda.pcb_ManufactureData.getGerberFile(name + '-Gerber');
res.files.gerber = dir + '/gerber/' + name + '-Gerber.zip';
res.ok.gerber = await eda.sys_FileSystem.saveFileToFileSystem(res.files.gerber, gerber, true);
res.gerber_bytes = gerber ? gerber.size : 0;
const bom = await eda.pcb_ManufactureData.getBomFile(name + '-BOM', 'xlsx');
res.files.bom = dir + '/BOM.xlsx';
res.ok.bom = await eda.sys_FileSystem.saveFileToFileSystem(res.files.bom, bom, true);
const pnp = await eda.pcb_ManufactureData.getPickAndPlaceFile(name + '-PnP', 'csv');
res.files.pnp = dir + '/positions.csv';
res.ok.pnp = await eda.sys_FileSystem.saveFileToFileSystem(res.files.pnp, pnp, true);
if (a.step) {
  const step = await eda.pcb_ManufactureData.get3DFile(name + '-3D', 'step', ['Component Model'], 'Outfit', true);
  res.files.step = dir + '/3D.step';
  res.ok.step = await eda.sys_FileSystem.saveFileToFileSystem(res.files.step, step, true);
  res.step_bytes = step ? step.size : 0;
}
await eda.dmt_Project.waitForReady();
let info = null;
for (let i = 0; i < 12; i++) {
  info = await eda.dmt_Project.getCurrentProjectInfo();
  if (info && info.data && info.data.some(b => b.pcb)) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
const pcbUuid = ((info && info.data) || []).find(b => b.pcb).pcb.uuid;
const tabId = await eda.dmt_EditorControl.openDocument(pcbUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
await eda.pcb_Document.zoomToBoardOutline();
await new Promise(r => eda.sys_Timer.setTimeoutTimer('w', 1000, r));
const img = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
res.files.png = dir + '/pcb.png';
res.ok.png = await eda.sys_FileSystem.saveFileToFileSystem(res.files.png, img, true);
return res;
