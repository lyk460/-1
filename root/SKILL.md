---
name: research-data-cleaning
description: >-
  Deterministic, dictionary-driven cleaning of research data — published aggregate
  table transcriptions with injected storage/encoding faults, a data dictionary,
  per-metric unit/QC rules, and an explicit cleaning workorder. Repairs encoding,
  normalizes units and formats, deduplicates on real primary keys, marks (never
  imputes) missing and invalid values, and emits a field-level quality report whose
  every number is recomputed from the cleaned table. Trigger on: data cleaning,
  data quality, table transcription repair, unit conversion, deduplication,
  missing-value/outlier handling, cleaning a research table, quality report.
---

# Research Data Cleaning

Deterministic, auditable cleaning of published aggregate table transcriptions
carrying injected faults — mojibake / encoding errors, mixed units, mixed
numeric/text cells, duplicate records, and missing-value sentinels. Every change
is recorded and reversible; originals are never overwritten; missing or invalid
source values are marked, never imputed.

## Hard rules (do not violate)

1. Read the actual files; never assume content from file names, labels, or domain.
2. Never overwrite the original input — copy it to a work directory first.
3. Never impute or invent missing / invalid source values — mark them and state why.
4. Record every change: original value, new value, rule id, and reason.
5. Do not infer population statistics on aggregated data.
6. Every number in the quality report must be recomputed from the cleaned table.
7. Do not fabricate software state, benchmark scores, or data; a partial result
   must say exactly what it could not do.
8. Preserve precision: parse cells as text first; convert numerically only where
   the dictionary specifies a unit factor; round only to the dictionary's precision.

## Core workflow (exactly four steps)

1. **Read** `/input/case.json` (`case_id`, referenced files, `output_contract`)
   and, in full, the data dictionary, per-metric unit/QC rules, and the cleaning
   workorder. Copy every input byte-for-byte to `/app/work/raw/` and reference
   it in the plan as `raw/<filename>`; work only on the copies.
2. **Write** `cleaning_plan.json` (schema in `templates/cleaning_plan_template.json`):
   one entry per table — fields, units, sentinels, ranges, primary keys, dedup
   rule. Leave `encoding: "auto"`; the script detects and repairs it.
3. **Run once**: `python3 scripts/clean_data.py --plan cleaning_plan.json
   --work-dir /app/work --out /app/output`. In that one call it writes cleaned
   tables, flags view, change log, quality report (with missing rates),
   `provenance.json`, and `result.json`. A failing table is named and the run
   reports `status: partial`; a broken plan reports `status: failed`. It never
   crashes without `result.json`.
4. **Deliver** `result.json` with every `output_contract` field plus `case_id`,
   `status`, and artifact paths.

Budget is tight (~64 model requests / 900 s). Steps 1–2 are the graded core;
spend nothing on optional tool churn. `inspect_inputs.py` and `verify_clean.py`
are optional aids — run them only after the core is delivered and budget clearly
remains; their findings never block delivery.

## Field model (build from the dictionary)

For each field record: canonical name, input column, dtype (text / int / float /
date / category), `unit_in` → `unit_out` + factor (only if the workorder requires
it), missing sentinels (`""`, `-999`, `NA`, `not detected`, `nd`),
below-detection sentinels (`<LOD`, `< limit`), above-detection/saturation
sentinels (`>ULOQ`, `saturated`), structural-absence sentinels (`N/A`,
`not applicable`), true-zero forms (`0`, `0.0`), QC range, and precision. If the
dictionary is absent or ambiguous, write the model as a table and mark every
assumption MEDIUM/LOW — never invent a unit factor.

## Fault handling (perform only what the workorder requires)

1. **Encoding** — auto-detected: UTF-8, then GBK (only when the text is
   CJK-dense), then latin-1; double-encoded mojibake (UTF-8 bytes misread as
   latin-1/GBK) is re-decoded automatically.
2. **Missing-value classification** — classify each blank/sentinel as exactly one
   of `missing`, `structural_absence` (field does not apply), `not_detected`,
   `below_lod`, `saturation` (above detection limit), `true_zero`, `invalid`, or
   `valid`. Keep not-detected, below-detection, saturation, and true zero
   distinct; never replace a non-measured value with an estimate.
3. **Outlier / QC flagging** — flag values outside the QC range or physically
   impossible. Keep the row; add a flag and a reason. Drop a row only if the
   workorder explicitly says so, and record that decision.
4. **Unit conversion** — apply only the dictionary factor; keep the original value
   and unit in the change log; round to the dictionary's precision.
5. **Format normalization** — parse dates to ISO `yyyy-mm-dd` (dictionary
   `date_formats` first, then a common list; `excel_serial: true` enables Excel
   serial dates); normalize numbers and scientific notation; standardize
   categorical text (trim/case) without changing meaning.
6. **Deduplication** — group on the dictionary's real primary key(s); normalize
   the key (case/space) for near-duplicates; keep the row the workorder specifies
   (default: most complete valid values); record which rows were removed and why.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares, populated from actual results. When the case declares no contract, use
this default and document that you did:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "cleaned_tables": ["cleaned/table1.csv"],
  "quality_report": "quality_report.json",
  "change_log": "change_log.jsonl",
  "provenance": "provenance.json",
  "summary": {},
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Empty table / all-missing column** → report it; do not fabricate rows or values.
- **Mojibake that cannot be confidently re-decoded** → keep the bytes, mark the cell.
- **Unknown unit / missing factor** → do not convert; report and mark.
- **Primary-key conflicts** → report the conflicting groups; do not silently drop.
- **Corrupt / unreadable file** → report the error; continue with readable inputs.
- **Permission denied / missing file** → record the failure; never invent content.

## Determinism and reproducibility

No randomness; stable row order (input order unless the workorder says otherwise);
write the resolved `cleaning_plan.json` so the run is reproducible and inspectable.

## Minimal example

See `examples/minimal_example.md`.

## Scripts

- `scripts/clean_data.py` — mandatory, once per case (Core workflow step 3).
- `scripts/inspect_inputs.py` — optional: encoding/BOM/mojibake/delimiter report.
- `scripts/verify_clean.py` — optional: recompute every report number from the
  delivered tables.
