// Place components on the current schematic page by LCSC id.
// args: { parts: [ {ref, lcsc, x, y, unit?: 1|2|...}, ... ] }
// Multi-unit symbols (e.g. NE5532 dual op-amp): unit 1 = default part,
// unit 2..n = symbol.subPartNames[unit-2] (resolved via lib_Symbol.get).
const a = __CLI__.args || {};
const parts = a.parts || [];
if (!parts.length) throw new Error('parts is empty');
const placed = [];
const errors = [];
for (const p of parts) {
  try {
    const r = await eda.lib_Device.getByLcscIds([p.lcsc]);
    const dev = (r || [])[0];
    if (!dev) { errors.push('device not found: ' + p.lcsc); continue; }
    let subPart = undefined;
    if (p.unit && Number(p.unit) > 1) {
      const sym = await eda.lib_Symbol.get(dev.symbol.uuid);
      const names = (sym && sym.subPartNames) || [];
      // subPartNames includes the first part too (e.g. ["NE5532DR.2","NE5532DR.3"])
      subPart = names[Number(p.unit) - 1] || names[Number(p.unit) - 2];
      if (!subPart) { errors.push('no sub-part ' + p.unit + ' for ' + p.ref + ' (names=' + names.join(',') + ')'); continue; }
    }
    const c = await eda.sch_PrimitiveComponent.create(dev, p.x, p.y, subPart, 0, false, true, true);
    if (!c) { errors.push('create returned null: ' + p.ref); continue; }
    const id = c.getState_PrimitiveId();
    await eda.sch_PrimitiveComponent.modify(id, { designator: p.ref });
    const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    placed.push({
      ref: p.ref, lcsc: p.lcsc, name: dev.name, unit: p.unit || 1,
      sub: c.getState_SubPartName ? c.getState_SubPartName() : '',
      pins: (pins || []).map(q => ({
        n: String(q.pinNumber), name: q.pinName || '', x: q.x, y: q.y, rot: q.rotation,
      })),
    });
  } catch (e) {
    errors.push(p.ref + ': ' + (e && e.message || e));
  }
}
if (errors.length) throw new Error('place failed: ' + errors.join('; '));
return { count: placed.length, parts: placed };
