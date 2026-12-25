// Export the schematic netlist in Protel2 format and return the text.
// args: { name?: "netlist" }
const a = __CLI__.args || {};
const f = await eda.sch_ManufactureData.getNetlistFile(a.name || 'netlist', 'Protel2');
const txt = await f.text();
return { text: txt };
