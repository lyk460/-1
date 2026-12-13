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

Deterministic, auditable cleaning of tabular research data. Target scenario:
published aggregate tables whose transcription carries injected faults — mojibake /
encoding errors, inconsistent units, mixed numeric/text cells, duplicate records,
and missing-value sentinels. Every change is recorded and reversible; originals are
never overwritten; missing or invalid source values are marked, never imputed.

## When to use

- The case provides tabular data plus a data dictionary, per-metric unit/QC rules,
  and/or a cleaning workorder.
- The task asks to clean, repair, deduplicate, convert units/formats, or produce a
  data quality report.

## Hard rules (do not violate)

1. Read the actual files. Never assume content from file names, labels, or the
   topic's domain.
2. Never overwrite or modify the original input. Copy it to a work directory first.
3. Never impute or invent missing / invalid source values. Mark them and state why.
4. Record every change: original value, new value, rule id, and reason.
5. Do not infer population statistics on aggregated data.
6. Every number in the quality report must be recomputed from the cleaned table —
   never restated from memory.
7. Do not fabricate software state, benchmark scores, or data. A partial result must
   say exactly what it could not do.
8. Preserve precision: parse cells as text first; convert numerically only where the
   dictionary specifies a unit factor; round only to the dictionary's precision.

## Inputs (read at start)

- `/input/case.json` — `case_id`, task description, referenced file paths, and the
  `output_contract` (if present).
- `/input/task.md` — the case's task instructions.
- Data files listed by case.json (tables / transcripts; CSV, TSV, JSON, or text).
- A data dictionary: field names, semantics, units, types, allowed ranges, missing
  sentinels, precision.
- Per-metric unit/QC rules.
- A cleaning workorder: the explicit list of required cleaning actions.

If case.json does not enumerate the dictionary/rules/workorder, look in the input
directory for files whose names suggest them. If a needed item is truly absent,
record it as a limitation and proceed only on the available evidence — never guess
a value or a unit factor.

## Workflow

### Phase 0 — Inventory and snapshot

1. List every input file with size and SHA-256 hash.
2. Read `/input/case.json`; record `case_id`, referenced files, and `output_contract`.
3. Copy all inputs byte-for-byte under `/app/work/raw/`. Work only on the copies.

### Phase 1 — Read and parse

1. Read the dictionary, unit/QC rules, and workorder in full.
2. For each table file, detect and repair:
   - Encoding: detect mojibake (UTF-8 bytes decoded as GBK/latin-1, or the reverse)
     and re-decode; strip BOM; normalize line endings.
   - Delimiter: sniff CSV/TSV/semicolon; honor quoted fields.
   - Structure: locate the header row; handle ragged rows; do not silently drop rows.
3. Load every cell as text to preserve precision; convert only per the dictionary.

### Phase 2 — Build the field model

For each table, build a field model from the dictionary:

- canonical name, input column, dtype (text / int / float / date / category),
- `unit_in` → `unit_out` and factor (only if the dictionary/workorder requires it),
- missing sentinels (`""`, `-999`, `NA`, `not detected`, `nd`, …),
- below-detection-limit sentinels (`<LOD`, `< limit`, …),
- true-zero forms (`0`, `0.0`),
- allowed/QC range (physical or QC bounds), precision (significant digits).

If the dictionary is absent or ambiguous, write the field model as a table and mark
every assumption MEDIUM/LOW confidence. Never invent a unit factor.

### Phase 3 — Execute the workorder

Perform only the actions the workorder and dictionary require. For each action,
apply the matching primitive and append to the change log:

1. **Encoding repair** — re-decode mojibake; record a before/after summary.
2. **Missing-value classification** — classify each blank/sentinel as exactly one
   of `not_recorded`, `not_detected`, `below_detection_limit`, `true_zero`,
   `invalid`, or `valid`. Never replace a missing value with an estimate.
3. **Outlier / QC flagging** — flag values outside the QC range or physically
   impossible. Keep the row; add a flag and a reason. Drop a row only if the
   workorder explicitly says so, and record that decision.
4. **Unit conversion** — apply only the dictionary factor; keep original value and
   unit in the change log; round to the dictionary's precision.
5. **Format normalization** — parse dates (keep the original text), normalize
   numbers and scientific notation, standardize categorical text (trim/case)
   without changing meaning.
6. **Deduplication** — deduplicate on the dictionary's real primary key(s). For
   near-duplicates (case/space/unit-spelling differences), normalize the key and
   group; keep the row the workorder specifies (default: the one with the most
   complete valid values), and record which rows were removed and why.

### Phase 4 — Quality report and self-check

1. Build a field-level issue list: missing count/rate, outlier count, duplicate
   groups, conversion count, and every action's affected rows.
2. Recompute every number in the report from the cleaned table. If a number does
   not match, fix the report — never the table.
3. State input version, rule set, tool/script version, and the exact command so
   another person can rerun and reproduce the result.

### Phase 5 — Write outputs under `/app/output`

- `result.json` — all fields from the case's `output_contract` (if present), plus
  `case_id`, `status`, `summary`, `uncertainty`, `exceptions`, and paths to the
  artifacts below (see Output contract).
- `cleaned/` — the cleaned table(s) in a reproducible format (CSV with header, or
  JSON), plus a flags view of every issue.
- `quality_report.md` and machine-readable `quality_report.json` — the field-level
  issue list, with every number recomputed.
- `change_log.jsonl` — one record per change:
  `{table, row_id, field, value_before, value_after, rule_id, reason}`.
- `provenance.json` — input hashes, dictionary/rules/workorder source, script
  version, log path, run time.
- `run.log` — the full command output.

### Determinism and reproducibility

- No randomness, no reliance on unspecified seeds.
- Stable row ordering (input order unless the workorder says otherwise).
- Write the resolved cleaning plan to `cleaning_plan.json` so the run is
  reproducible and inspectable.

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
- **Mojibake that cannot be confidently re-decoded** → keep the bytes, mark the cell,
  report it as unresolved.
- **Unknown unit / missing factor** → do not convert; report and mark.
- **Primary-key conflicts** → report the conflicting groups; do not silently drop.
- **Corrupt / unreadable file** → report the error; continue with readable inputs.
- **Permission denied / missing file** → record the failure; never invent content.

## Minimal example (illustrative, not a real case result)

See `examples/minimal_example.md`.

## Using the bundled script

`scripts/clean_data.py` applies a machine-readable cleaning plan deterministically.
The agent reads the dictionary / rules / workorder, writes `cleaning_plan.json`,
then runs the script; the script emits the cleaned tables, the change log, the
quality report, and `result.json`, so report numbers are guaranteed to match the
table.

```bash
python3 scripts/clean_data.py --plan cleaning_plan.json --work-dir /app/work --out /app/output
```
