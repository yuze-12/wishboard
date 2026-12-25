// Delete a project by uuid (used to rebuild a case cleanly).
// args: { uuid: "<project uuid>" }
const a = __CLI__.args || {};
if (!a.uuid) throw new Error('uuid is required');
const r = await eda.dmt_Project.deleteProject(a.uuid);
return { deleted: r !== false, uuid: a.uuid };
