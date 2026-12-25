// Save the schematic and wait until persistence + canvas consistency are settled.
await eda.sch_Document.save();
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 });
return { saved: true };
