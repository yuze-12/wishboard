// Export the first schematic page to PNG.
// args: { out (absolute path, forward slashes), width? }
const a = __CLI__.args || {};
if (!a.out) throw new Error('out required');
await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 10; i++) {
  pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  if (pages && pages.length) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
if (!pages || !pages.length) throw new Error('no schematic pages');
const page = pages[0];
const tabId = await eda.dmt_EditorControl.openDocument(page.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
const f = await eda.sch_ManufactureData.getPngFile('schematic', { width: Number(a.width || 1800) });
if (!f) throw new Error('getPngFile returned undefined');
const saved = await eda.sys_FileSystem.saveFileToFileSystem(a.out, f, true);
return { page: page.name, size: f.size, saved: saved };
