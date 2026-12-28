// Auto-assign footprints to schematic parts that have none (symbol-only / device without footprint).
// args: { dry_run?: bool, default_package?: "0603", explicit?: { REF: "C25804" }, max_per_query?: 12 }
//
// Flow: group parts by designator -> keep parts that already have a footprint ->
//  1) explicit[ref] or part supplierId (LCSC Cxxxx) -> look up device by LCSC id
//  2) otherwise infer category (ref prefix) + value + package hint -> search device library,
//     score candidates (footprint bound, pad numbers cover symbol pins, package/category/value match)
//  -> replace via eda.sys_DeviceStandardization.applyDevices(keepDesignator, allPages)
//  -> verify footprint after replace + compare netlist before/after for the affected pins.
const a = __CLI__.args || {};
const out = {
  dry_run: !!a.dry_run, total_parts: 0, needs: 0, kept: 0,
  assigned: [], skipped: [], unresolved: [], failed: [], warnings: [], queries: [],
  netlist_checked: false,
};
let _tid = 0;
function sleep(ms) {
  return new Promise(r => eda.sys_Timer.setTimeoutTimer('sf' + (_tid++), ms, r));
}
async function retry(fn, n, ms) {
  let last = null;
  for (let i = 0; i < (n || 16); i++) {
    try { return await fn(); } catch (e) { last = e; await sleep(ms || 1500); }
  }
  throw last;
}

// ---- open schematic ---------------------------------------------------------
await eda.dmt_Project.waitForReady();
let pages = [];
for (let i = 0; i < 10; i++) {
  pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
  if (pages && pages.length) break;
  await sleep(800);
}
if (!pages || !pages.length) throw new Error('no schematic pages in project');
const tabId = await eda.dmt_EditorControl.openDocument(pages[0].uuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId);

// ---- collect parts ----------------------------------------------------------
const raw = await eda.sch_PrimitiveComponent.getAll('part', true);
const infos = [];
for (const c of raw) {
  const id = c.getState_PrimitiveId();
  const other = c.getState_OtherProperty() || {};
  const fp = c.getState_Footprint();
  const comp = c.getState_Component();
  const pins = [];
  try {
    const ps = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
    for (const p of (ps || [])) {
      const n = String(p.getState_PinNumber ? p.getState_PinNumber() : p.pinNumber);
      if (n && pins.indexOf(n) < 0) pins.push(n);
    }
  } catch (e) { /* keep pins empty */ }
  infos.push({
    id: id, ref: String(c.getState_Designator() || '').trim(), name: String(c.getState_Name() || ''),
    lcsc: String(c.getState_SupplierId() || '').trim(), mfr: String(c.getState_ManufacturerId() || '').trim(),
    fp: (fp && fp.uuid) ? { name: fp.name || '', uuid: fp.uuid, libraryUuid: fp.libraryUuid || '' } : null,
    dev: (comp && comp.uuid) ? { name: comp.name || '', uuid: comp.uuid, libraryUuid: comp.libraryUuid || '' } : null,
    symName: (c.getState_Symbol() && c.getState_Symbol().name) || '',
    addIntoPcb: c.getState_AddIntoPcb(), addIntoBom: c.getState_AddIntoBom(),
    other: other, pins: pins,
  });
}
out.total_parts = infos.length;

const groups = {};
for (const it of infos) {
  if (!it.ref) { out.skipped.push({ ref: '', id: it.id, reason: 'empty designator' }); continue; }
  (groups[it.ref] = groups[it.ref] || []).push(it);
}
const refs = Object.keys(groups).sort();

// ---- helpers ----------------------------------------------------------------
function stripVal(v) {
  const s = String(v == null ? '' : v).trim();
  if (!s || s[0] === '=' || s.indexOf('{') >= 0) return '';
  return s;
}
function categoryOf(ref) {
  const m = String(ref).toUpperCase().match(/^([A-Z]+)/);
  const p = m ? m[1] : '';
  if (p === 'LED') return 'LED';
  if (p === 'D' || p === 'ZD' || p === 'TVS' || p === 'VD') return 'D';
  if (p === 'R' || p === 'RP' || p === 'RN' || p === 'VR') return 'R';
  if (p === 'C' || p === 'CP' || p === 'EC') return 'C';
  if (p === 'L' || p === 'FB' || p === 'FL') return 'L';
  if (p === 'Q' || p === 'VT') return 'Q';
  if (p === 'U' || p === 'IC') return 'U';
  if (p === 'J' || p === 'P' || p === 'CN' || p === 'CON' || p === 'H' || p === 'JP' || p === 'XS' || p === 'XH' || p === 'PH') return 'J';
  if (p === 'SW' || p === 'S' || p === 'K' || p === 'KEY' || p === 'BTN') return 'SW';
  if (p === 'Y' || p === 'X' || p === 'XTAL' || p === 'OSC') return 'Y';
  if (p === 'F') return 'F';
  return '';
}
const CAT_WORD = { R: '电阻', C: '电容', L: '电感', LED: 'LED', D: '二极管', Q: '三极管', U: '', J: '排针', SW: '轻触开关', Y: '晶振', F: '保险丝' };
const STRICT_VALUE = { R: 1, C: 1, L: 1, D: 1, Q: 1, U: 1 };
function defaultPackage(cat, pins, dp) {
  const base = dp || '0603';
  if (cat === 'R' || cat === 'C' || cat === 'L' || cat === 'LED') return base;
  if (cat === 'D') return 'SOD-123';
  if (cat === 'Q') return pins <= 3 ? 'SOT-23' : '';
  if (cat === 'U') { if (pins <= 8) return 'SOIC-8'; if (pins <= 14) return 'SOIC-14'; if (pins <= 16) return 'SOIC-16'; return ''; }
  if (cat === 'J') return '2.54';
  return '';
}
const PKG_RE = /(0201|0402|0603|0805|1206|1210|1812|SOT-23-6|SOT-23-5|SOT-23|SOT-223|SOD-123FL|SOD-123|SOD-323|SOD-523|SOIC-16|SOIC-14|SOIC-8|SOP-8|TSSOP-\d+|MSOP-\d+|QFN-\d+|DIP-8|DIP-14|DIP-16|DO-35|DO-41|TO-220|TO-92|SMA|SMB|SMC)/i;
function normValue(cat, v) {
  let s = String(v || '').trim();
  if (!s) return '';
  s = s.replace(/Ω|欧姆|\bohms?\b/gi, '').trim();
  s = s.replace(/\s+/g, ' ');
  if (cat === 'R') {
    const m = s.match(/^(\d+)([kKmMrR])(\d+)$/);
    if (m) s = m[1] + '.' + m[3] + (m[2].toLowerCase() === 'r' ? '' : m[2].toLowerCase());
  }
  return s;
}
function altValue(cat, v) {
  const s = String(v || '').trim();
  let m = s.match(/^0\.(\d+)uf$/i);
  if (m) {
    const n = parseFloat('0.' + m[1]) * 1000;
    return (Math.round(n * 100) / 100) + 'nF';
  }
  m = s.match(/^(\d+(?:\.\d+)?)nf$/i);
  if (m) return (parseFloat(m[1]) / 1000) + 'uF';
  return '';
}
function pkgMatch(pkg, fpName, supFp, desc) {
  const p = String(pkg || '').toUpperCase().replace(/\s+/g, '');
  if (!p) return true;
  const hay = (String(fpName || '') + ' ' + String(supFp || '')).toUpperCase().replace(/\s+/g, '');
  const all = hay + ' ' + String(desc || '').toUpperCase();
  if (p === '2.54') return /2\.54/.test(all) && /HDR|HEADER|PZ|PIN|XH|PH|排针|1X\d|1\*\d/.test(all);
  if (p === 'SOIC-8' || p === 'SOP-8') return /(SOIC|SOP)-?8/.test(hay);
  if (p === 'SOIC-14') return /(SOIC|SOP)-?14/.test(hay);
  if (p === 'SOIC-16') return /(SOIC|SOP)-?16/.test(hay);
  if (p === 'SOT-23') return /SOT-?23/.test(hay) && !/SOT-?23-?[56]/.test(hay);
  if (p === 'SOD-123') return /SOD-?123/.test(hay);
  return hay.indexOf(p) >= 0 || all.indexOf(p) >= 0;
}
function catMatch(cat, fpName, type, desc, name) {
  const fp = String(fpName || '').toUpperCase();
  const t = (String(type || '') + ' ' + String(desc || '') + ' ' + String(name || '')).toUpperCase();
  switch (cat) {
    case 'R': return /电阻|RESISTOR/.test(t) || /^R\d{4}/.test(fp) || /^RES/.test(fp);
    case 'C': return /电容|CAPACITOR|MLCC/.test(t) || /^C\d{4}/.test(fp) || /^CAP/.test(fp);
    case 'L': return /电感|INDUCTOR|磁珠|FERRITE/.test(t) || /^L\d{4}/.test(fp) || /^IND/.test(fp);
    case 'LED': return /LED|发光/.test(t) || /^LED/.test(fp);
    case 'D': return /二极管|DIODE|稳压|TVS|整流/.test(t) || /^SOD|^DO-|^SMA|^SMB|^SMC/.test(fp);
    case 'Q': return /三极管|MOS|MOSFET|TRANSISTOR|场效应/.test(t) || /^SOT/.test(fp);
    case 'U': return /(SOIC|SOP|TSSOP|MSOP|QFN|DIP|SOT-23-5|SOT-23-6)/.test(fp) || /运放|放大器|芯片|IC|LDO|MCU|比较器|稳压器|OPAMP|AMPLIFIER/.test(t);
    case 'J': return /排针|排母|连接器|HEADER|CONNECTOR|端子/.test(t) || /HDR|HEADER|PZ|XH|PH|CONN/.test(fp);
    case 'SW': return /开关|SWITCH|按键|BUTTON/.test(t);
    case 'Y': return /晶振|CRYSTAL|OSCILLATOR/.test(t);
    case 'F': return /保险丝|FUSE/.test(t);
    default: return true;
  }
}
function valueMatch(cat, value, o, desc, name) {
  const v = normValue(cat, value).toUpperCase();
  if (!v) return { ok: true, score: 0 };
  const hay = [o.Value, o['LCSC Part Name'], desc, name, o.Type, o.Tolerance].join(' ').toUpperCase();
  if (hay.indexOf(v) >= 0) return { ok: true, score: 40 };
  const alt = altValue(cat, v);
  if (alt && hay.indexOf(alt.toUpperCase()) >= 0) return { ok: true, score: 35 };
  return { ok: !STRICT_VALUE[cat], score: 0 };
}

// ---- candidate search + scoring ---------------------------------------------
const searchCache = {};
const geoCache = {};
const targetCache = {};
async function searchDevices(q, limit) {
  const key = q + '|' + limit;
  if (key in searchCache) return searchCache[key];
  const r = await retry(() => eda.lib_Device.search(q, undefined, undefined, undefined, limit, 1));
  out.queries.push(q);
  searchCache[key] = r || [];
  return searchCache[key];
}
async function padNumbers(fp) {
  const key = (fp.libraryUuid || '') + '|' + fp.uuid;
  if (key in geoCache) return geoCache[key];
  let nums = null;
  try {
    const g = await eda.lib_Footprint.getGeometry(fp.uuid, fp.libraryUuid);
    if (g && g.pads) nums = Array.from(new Set(g.pads.map(p => String(p.padNumber))));
  } catch (e) { nums = null; }
  geoCache[key] = nums;
  return nums;
}
function padsOk(pins, pads) {
  if (!pads || !pads.length) return false;
  for (const p of pins) if (pads.indexOf(p) < 0) return false;
  if (pins.length <= 2) return pads.length === pins.length;
  return pads.length >= pins.length;
}
async function scoreCandidate(c, ctx) {
  const o = c.otherProperty || {};
  const fp = c.footprint || (c.footprintUuid ? { uuid: c.footprintUuid, libraryUuid: c.libraryUuid, name: c.footprintName || '' } : null);
  if (!fp || !fp.uuid) return { ok: false, reason: 'no footprint' };
  const fpName = fp.name || c.footprintName || '';
  const supFp = String(o['Supplier Footprint'] || '');
  const type = String(o.Type || '');
  const desc = String(c.description || o.Description || o['LCSC Part Name'] || '');
  const name = String(c.name || '');
  if (!catMatch(ctx.cat, fpName, type, desc, name)) return { ok: false, reason: 'category mismatch' };
  if (!pkgMatch(ctx.pkg, fpName, supFp, desc)) return { ok: false, reason: 'package mismatch' };
  const vm = valueMatch(ctx.cat, ctx.value, o, desc, name);
  if (!vm.ok) return { ok: false, reason: 'value mismatch' };
  const pads = await padNumbers(fp);
  if (!padsOk(ctx.pins, pads)) return { ok: false, reason: 'pad/pin mismatch' };
  const part = String(o['Supplier Part'] || o.supplierId || c.supplierId || '');
  if (!part) return { ok: false, reason: 'no supplier id' };
  let score = 50 + vm.score;
  if (String(o['JLCPCB Part Class'] || '') === 'Basic Part') score += 15;
  if (supFp && ctx.pkg && supFp.toUpperCase().replace(/\s+/g, '') === String(ctx.pkg).toUpperCase().replace(/\s+/g, '')) score += 10;
  const des = String(o.Designator || '').toUpperCase();
  if (ctx.cat && des && des[0] === (ctx.cat === 'LED' ? 'D' : ctx.cat)) score += 5;
  if (ctx.cat === 'R' && /厚膜/.test(type)) score += 5;
  if (ctx.cat === 'C' && /X7R/.test(desc + ' ' + type)) score += 5;
  return {
    ok: true, score: score,
    cand: {
      lcsc: part, name: name, fp: fpName, cls: String(o['JLCPCB Part Class'] || ''),
      value: String(o.Value || ''), desc: desc.slice(0, 80), fpUuid: fp.uuid, fpLib: fp.libraryUuid || '',
    },
  };
}
function buildQueries(cat, value, pkg, pins) {
  const qs = [];
  const v = normValue(cat, value);
  const word = CAT_WORD[cat] || '';
  const add = (q) => { q = String(q || '').trim(); if (q && qs.indexOf(q) < 0) qs.push(q); };
  if (cat === 'J') {
    if (v) add(v + ' 2.54');
    add('排针 2.54 ' + pins);
    add('排针 2.54 1x' + pins);
    return qs;
  }
  if (v) {
    if (pkg) add(v + ' ' + pkg);
    add(v);
    const alt = altValue(cat, v);
    if (alt) { if (pkg) add(alt + ' ' + pkg); add(alt); }
  }
  if (!v && word) { if (pkg) add(word + ' ' + pkg); add(word); }
  if (pkg && word) add(word + ' ' + pkg);
  return qs;
}

// ---- netlist parser (Protel2) ------------------------------------------------
function parseNets(txt) {
  const map = {};
  const lines = String(txt || '').split(/\r?\n/);
  let inNet = false, net = null;
  for (const rawLine of lines) {
    const l = rawLine.trim();
    if (!l) continue;
    if (l === '(') { inNet = true; net = null; continue; }
    if (l === ')') { inNet = false; net = null; continue; }
    if (!inNet) continue;
    if (net === null) { net = l; continue; }
    const tok = l.split(/\s+/)[0];
    const i = tok.indexOf('-');
    if (i > 0) map[tok.slice(0, i) + '|' + tok.slice(i + 1)] = net;
  }
  return map;
}
async function exportNetlist(name) {
  const f = await eda.sch_ManufactureData.getNetlistFile(name, 'Protel2');
  return await f.text();
}

// ---- plan --------------------------------------------------------------------
const plan = [];
for (const ref of refs) {
  const units = groups[ref];
  const noFp = units.filter(u => !u.fp);
  if (!noFp.length) { out.kept += 1; continue; }
  if (noFp.length !== units.length) {
    out.warnings.push({ ref: ref, warning: 'some units have a footprint and some do not; replacing whole part' });
  }
  if (units.some(u => u.addIntoPcb === false)) {
    out.skipped.push({ ref: ref, reason: 'addIntoPcb=false' });
    continue;
  }
  if (ref.indexOf('?') >= 0) {
    out.skipped.push({ ref: ref, reason: 'unannotated designator' });
    continue;
  }
  const symNames = Array.from(new Set(units.map(u => u.symName).filter(Boolean)));
  if (symNames.length > 1) {
    out.skipped.push({ ref: ref, reason: 'designator shared by different symbols: ' + symNames.join(',') });
    continue;
  }
  const pins = [];
  for (const u of units) for (const p of u.pins) if (pins.indexOf(p) < 0) pins.push(p);
  pins.sort();
  const u0 = units[0];
  const o = u0.other || {};
  const cat = categoryOf(ref);
  let value = stripVal(o.Value) || stripVal(o.Comment) || '';
  let valueFrom = value ? 'property' : '';
  if (!value) {
    const sn = String(u0.symName || '').trim();
    if (/^[A-Za-z0-9][A-Za-z0-9_.+\/-]{1,}$/.test(sn)) { value = sn; valueFrom = 'symbol'; }
  }
  let pkgHint = String(o['Supplier Footprint'] || o.Footprint || o['封装'] || o.Package || o.package || '').trim();
  if (!pkgHint) {
    const m = (value + ' ' + u0.name).match(PKG_RE);
    if (m) pkgHint = m[1];
  }
  if (pkgHint === '0603' || pkgHint === '0805' || pkgHint === '0402' || pkgHint === '1206') pkgHint = pkgHint; // keep
  const pkg = pkgHint || defaultPackage(cat, pins.length, a.default_package || '0603');
  const lcsc = units.map(u => u.lcsc).find(x => x) || '';
  const explicit = (a.explicit || {})[ref] || '';
  out.needs += 1;
  const pinNames = [];
  for (const u of units) {
    try {
      const ps = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(u.id);
      for (const pp of (ps || [])) {
        const nn = String(pp.getState_PinNumber ? pp.getState_PinNumber() : pp.pinNumber);
        const nm = String((pp.getState_PinName ? pp.getState_PinName() : pp.pinName) || '');
        const lbl = nm && nm !== nn ? (nn + ':' + nm) : nn;
        if (nn && pinNames.indexOf(lbl) < 0) pinNames.push(lbl);
      }
    } catch (e) {}
  }
  const item = {
    ref: ref, ids: units.map(u => u.id), pins: pins, pin_names: pinNames, category: cat, value: value,
    value_from: valueFrom, package: pkg, symbol: u0.symName || '',
    from: { device: u0.dev ? u0.dev.name : '', fp: '', lcsc: lcsc },
    target: null, source: '', queries: [],
  };
  // 1) explicit / LCSC id
  const wantLcsc = explicit || lcsc;
  if (wantLcsc) {
    try {
      const r = await retry(() => eda.lib_Device.getByLcscIds([wantLcsc]));
      const dev = (r || [])[0];
      if (dev && dev.footprint && dev.footprint.uuid) {
        let fpName = dev.footprint.name || '';
        if (!fpName) {
          try { const f = await eda.lib_Footprint.get(dev.footprint.uuid, dev.footprint.libraryUuid); fpName = (f && f.name) || ''; } catch (e) {}
        }
        item.target = {
          lcsc: String((dev.otherProperty && dev.otherProperty['Supplier Part']) || wantLcsc), name: dev.name || '',
          fp: fpName, cls: String((dev.otherProperty && dev.otherProperty['JLCPCB Part Class']) || ''),
          value: String((dev.otherProperty && dev.otherProperty.Value) || ''),
        };
        item.source = explicit ? 'explicit' : 'lcsc';
      } else if (explicit) {
        out.failed.push({ ref: ref, error: 'footprint_map: LCSC id ' + explicit + ' not found or has no footprint' });
        continue;
      } else {
        out.warnings.push({ ref: ref, warning: 'LCSC id ' + wantLcsc + ' has no footprint; falling back to search' });
      }
    } catch (e) {
      if (explicit) {
        out.failed.push({ ref: ref, error: 'footprint_map: LCSC lookup failed for ' + explicit + ': ' + (e && e.message || e) });
        continue;
      }
      out.warnings.push({ ref: ref, warning: 'LCSC lookup failed for ' + wantLcsc + ': ' + (e && e.message || e) });
    }
  }
  // 2) search by category / value / package
  if (!item.target) {
    const key = [cat, normValue(cat, value), pkg, pins.join(',')].join('|');
    if (targetCache[key]) {
      item.target = targetCache[key].target;
      item.source = targetCache[key].source;
      item.queries = targetCache[key].queries;
    } else {
      const qs = buildQueries(cat, value, pkg, pins);
      const limit = Math.min(20, Math.max(6, Number(a.max_per_query || 12)));
      let best = null;
      const tried = [];
      for (const q of qs) {
        let res = [];
        try { res = await searchDevices(q, limit); } catch (e) {
          out.warnings.push({ ref: ref, warning: 'search failed for "' + q + '": ' + (e && e.message || e) });
          continue;
        }
        tried.push(q + ' (' + res.length + ')');
        for (const c of res) {
          const sc = await scoreCandidate(c, { cat: cat, value: value, pkg: pkg, pins: pins });
          if (!sc.ok) continue;
          if (!best || sc.score > best.score) best = sc;
        }
        if (best && best.score >= 90) break;  // strong match (value + package + pads + basic)
        if (best && qs.indexOf(q) >= 1 && best.score >= 75) break;
      }
      item.queries = tried;
      if (best) {
        item.target = best.cand;
        item.source = 'search';
        targetCache[key] = { target: best.cand, source: 'search', queries: tried };
      }
    }
  }
  if (item.target) plan.push(item);
  else {
    const hasValue = !!normValue(cat, value);
    const reason = !cat && !hasValue ? 'unknown category and empty value: cannot guess a device'
      : !hasValue ? 'no value/part number: cannot pick a device with the right value'
      : 'no library device matched (value/package/pad count)';
    out.unresolved.push({
      ref: ref, category: cat, value: value, value_from: valueFrom, package: pkg, pins: pins,
      pin_names: pinNames, symbol: u0.symName || '', queries: item.queries, reason: reason,
      suggest: 'set Value/Supplier Footprint on the part, or pass footprint_map {"' + ref + '": "<LCSC Cxxxx>"}',
    });
  }
}

if (out.dry_run || !plan.length) {
  out.assigned = plan.map(p => ({ ref: p.ref, from: p.from, target: p.target, source: p.source, value_in: p.value, package: p.package, pins: p.pins, queries: p.queries, planned: true }));
  return out;
}

// ---- netlist before -----------------------------------------------------------
let netsBefore = null;
try {
  netsBefore = parseNets(await exportNetlist('nl_before_fp'));
} catch (e) {
  out.warnings.push({ warning: 'netlist export before replace failed: ' + (e && e.message || e) });
}

// ---- replace ------------------------------------------------------------------
const repl = plan.map(p => ({ primitiveIds: p.ids, target: { supplierId: p.target.lcsc } }));
let applyRes = null;
try {
  applyRes = await eda.sys_DeviceStandardization.applyDevices(repl, { allPages: true, keepDesignator: true });
} catch (e) {
  out.failed.push({ refs: plan.map(p => p.ref), error: String(e && e.message || e) });
  return out;
}
const appliedRefs = {};
for (const it of ((applyRes && applyRes.applied) || [])) {
  for (const d of (it.devices || [])) appliedRefs[d.designator] = it;
}
for (const it of ((applyRes && applyRes.skipped) || [])) {
  for (const d of (it.devices || [])) out.failed.push({ ref: d.designator, error: 'skipped: ' + it.reason });
}
for (const it of ((applyRes && applyRes.failed) || [])) {
  for (const d of (it.devices || [])) out.failed.push({ ref: d.designator, error: 'failed: ' + it.message });
}
await sleep(2000);

// ---- verify + netlist after -----------------------------------------------------
let netsAfter = null;
if (netsBefore) {
  try {
    netsAfter = parseNets(await exportNetlist('nl_after_fp'));
    out.netlist_checked = true;
  } catch (e) {
    out.warnings.push({ warning: 'netlist export after replace failed: ' + (e && e.message || e) });
  }
}
const afterRaw = await eda.sch_PrimitiveComponent.getAll('part', true);
const afterByRef = {};
for (const c of afterRaw) {
  const r = String(c.getState_Designator() || '').trim();
  if (r) (afterByRef[r] = afterByRef[r] || []).push(c);
}
for (const p of plan) {
  const ap = appliedRefs[p.ref];
  if (!ap) continue;
  const now = afterByRef[p.ref] || [];
  const fpNames = Array.from(new Set(now.map(c => (c.getState_Footprint() && c.getState_Footprint().name) || '').filter(Boolean)));
  const lcscNow = (now.map(c => c.getState_SupplierId()).find(x => x)) || ap.toSupplierId || '';
  if (!fpNames.length) {
    out.failed.push({ ref: p.ref, error: 'footprint still empty after replace' });
    continue;
  }
  let netOk = null, netDiff = [];
  if (netsBefore && netsAfter) {
    netOk = true;
    for (const pin of p.pins) {
      const k = p.ref + '|' + pin;
      const b = netsBefore[k] || null, af = netsAfter[k] || null;
      if (b !== af) { netOk = false; netDiff.push({ pin: pin, before: b, after: af }); }
    }
  }
  out.assigned.push({
    ref: p.ref, from: p.from, source: p.source, value_in: p.value, value_from: p.value_from, package: p.package, pins: p.pins,
    target: { lcsc: lcscNow, name: p.target.name, fp: fpNames.join('+'), cls: p.target.cls, value: p.target.value },
    net_ok: netOk, net_diff: netDiff, queries: p.queries,
  });
  if (netOk === false) out.warnings.push({ ref: p.ref, warning: 'netlist changed after replace', diff: netDiff });
}
try {
  await eda.sch_Document.save();
} catch (e) {
  out.warnings.push({ warning: 'save failed: ' + (e && e.message || e) });
}
return out;
