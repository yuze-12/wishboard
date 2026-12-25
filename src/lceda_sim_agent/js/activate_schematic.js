// Activate the first schematic page of the opened project so schematic APIs work.
await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 10; i++) {
  pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  if (pages && pages.length) break;
  await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 800, r));
}
if (!pages || !pages.length) throw new Error('no schematic pages in project');
const page = pages[0];
const tabId = await eda.dmt_EditorControl.openDocument(page.uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);
return { page: page.name, uuid: page.uuid, count: pages.length };
