// Validate LCSC part numbers against the LCEDA device library (existence + footprint).
// args: { ids: ["C7426", ...] }  -> { "<id>": { ok, lcsc, name, footprint, cls, value, description } }
const a = __CLI__.args || {};
const ids = a.ids || [];
const out = {};
for (const id of ids) {
  let done = false;
  let lastErr = null;
  for (let i = 0; i < 5 && !done; i++) {
    try {
      const r = await eda.lib_Device.getByLcscIds([id]);
      const dev = (r || [])[0];
      if (dev && dev.footprint && dev.footprint.uuid) {
        let fpName = dev.footprint.name || '';
        if (!fpName) {
          try {
            const f = await eda.lib_Footprint.get(dev.footprint.uuid, dev.footprint.libraryUuid);
            fpName = (f && f.name) || '';
          } catch (e) {}
        }
        const op = dev.otherProperty || {};
        out[id] = {
          ok: true, lcsc: String(op['Supplier Part'] || id), name: dev.name || '',
          footprint: fpName, cls: String(op['JLCPCB Part Class'] || ''),
          value: String(op.Value || ''),
          description: String(dev.description || op.Description || '').slice(0, 120),
        };
        done = true;
      } else {
        out[id] = { ok: false, error: 'not found or has no footprint' };
        done = true;
      }
    } catch (e) {
      lastErr = String((e && e.message) || e);
      await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 1000, r));
    }
  }
  if (!done) out[id] = { ok: false, error: lastErr || 'lookup failed' };
}
return out;
