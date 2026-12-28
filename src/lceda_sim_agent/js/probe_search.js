// Probe the LCEDA device library: search by keyword and return candidates.
// args: { queries: ["NE5532", ...], limit?: 5, retries?: 8 }
// The library list may still be initialising right after `open`; retry briefly.
const a = __CLI__.args || {};
const queries = a.queries || [];
const limit = a.limit || 5;
const retries = a.retries || 8;
const out = {};
for (const q of queries) {
  let lastErr = null;
  let items = null;
  for (let i = 0; i < retries; i++) {
    try {
      items = await eda.lib_Device.search(q, undefined, undefined, undefined, limit, 1);
      lastErr = null;
      break;
    } catch (e) {
      lastErr = (e && e.message || e);
      await new Promise(r => eda.sys_Timer.setTimeoutTimer('w' + i, 1200, r));
    }
  }
  if (lastErr) { out[q] = 'ERR ' + lastErr; continue; }
  out[q] = (items || []).slice(0, limit).map(d => ({
    name: d.name,
    uuid: d.uuid,
    lcsc: d.otherProperty?.supplierId || d.supplierId || '',
    footprint: d.footprintName || d.footprint?.name || d.otherProperty?.footprint || '',
    description: (d.description || d.otherProperty?.description || '').slice(0, 80),
    cls: String(d.otherProperty?.['JLCPCB Part Class'] || ''),
    mpn: String(d.otherProperty?.['Manufacturer Part'] || d.name || ''),
  }));
}
return out;
