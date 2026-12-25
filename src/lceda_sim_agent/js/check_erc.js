// Run schematic ERC and return a compact summary.
const drc = await eda.sch_Drc.check(true, false, true);
const detail = (drc || []).map(x => ({
  rule: x.rule || x.ruleName || '',
  type: x.type || x.errorType || '',
  message: x.message || x.msg || '',
  ref: x.designator || x.ref || '',
  pin: x.pinNumber || x.pin || '',
}));
return { violations: detail.length, passed: detail.length === 0, detail };
