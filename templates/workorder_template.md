# Cleaning Workorder Template

Fill this in by reading the case's data dictionary and per-metric unit/QC rules.
Every action below maps to one step the cleaning engine executes and logs. An
action that cannot be mapped should be written out explicitly; never invent a
factor, range, or key.

## Case
- case_id:
- input files:
- dictionary source (file / section):
- unit & QC rules source:
- workorder source:

## Actions

1. **Encoding repair**
   - file: ____________
   - observed fault: mojibake / wrong encoding / BOM
   - fix: (encoding=…, mojibake_from=…)

2. **Missing-value classification**
   - field: ____________
   - sentinels and their meaning: `-999`=not_recorded, `nd`=not_detected, `<LOD`=below_lod, `0`=true_zero
   - action: mark (do not impute)

3. **Outlier / QC flagging**
   - field: ____________  QC range: [min, max]  (source: ____________)
   - action: flag, keep row; drop only if workorder says so

4. **Unit conversion**
   - field: ____________  unit_in → unit_out, factor = ____________  (source: ____________)
   - precision to keep: ____________

5. **Format normalization**
   - field: ____________  (date / number / text)  normalization: ____________

6. **Deduplication**
   - primary key: ____________  (source: ____________)
   - near-duplicate normalization: trim / lowercase / collapse spaces / unit-spelling
   - keep rule: first / last / most_complete

## Outputs
- cleaned table, flags, change_log.jsonl, quality_report.json/.md, provenance.json, result.json
