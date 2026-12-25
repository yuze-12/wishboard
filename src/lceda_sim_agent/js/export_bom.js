// Export schematic BOM as CSV text.
// args: { name?: "BOM" }
const a = __CLI__.args || {};
const f = await eda.sch_ManufactureData.getBomFile(a.name || 'BOM', 'csv');
const txt = await f.text();
return { text: txt };
