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

## Budget rule (read before starting — non-negotiable)

The runtime budget is limited (about 64 model requests / 900 s). Spend it on
the graded core — reading the dictionary/rules/workorder and writing a correct
cleaning plan — not on tool churn.

1. **Exactly one mandatory script run per case**: `clean_data.py`. It applies
   the plan and, in that same call, produces `cleaned/`, the flags view, the
   change log, the quality report (with missing rates), `provenance.json`, and
   `result.json`. It never crashes without `result.json`: a failing table is
   named and the run reports `status: partial`; a broken plan reports
   `status: failed`.
2. `inspect_inputs.py` and `verify_clean.py` are in the package as optional
   aids. **Run them only when the core deliverables are already written and
   budget clearly remains.** Their findings are evidence, never a reason to
   edit the cleaned tables, and they never block delivery.

Never sacrifice a finished core deliverable for a green check.

## Workflow

### Phase 0 — Inventory and snapshot

1. List every input file with size and SHA-256 hash.
2. Read `/input/case.json`; record `case_id`, referenced files, and `output_contract`.
3. Copy all inputs byte-for-byte under `/app/work/raw/`. Work only on the copies.

### Phase 1 — Read and parse

1. Read the dictionary, unit/QC rules, and workorder in full.
2. Determine each table's storage shape from the evidence at hand: encoding
   (UTF-8 / GBK / latin-1), BOM, double-encoded mojibake (UTF-8 bytes misread as
   latin-1/GBK — record `mojibake_from` to re-decode), delimiter, header row.
   The plan carries these as `encoding` / `mojibake_from` / `format` /
   `delimiter` / `header`. If a fault cannot be determined with confidence,
   record it as a limitation instead of guessing.
   (Optional, budget permitting: `python3 scripts/inspect_inputs.py
   /app/work/raw/table1.csv -o inspect_report.json` reports exactly these
   per file.)
3. Load every cell as text to preserve precision; convert only per the
   dictionary.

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
5. **Format normalization** — parse dates (`dtype: "date"`; formats from the
   dictionary's `date_formats`, falling back to a common list; `excel_serial:
   true` enables Excel serial dates) to ISO `yyyy-mm-dd`, keeping the original
   text in the change log; normalize numbers and scientific notation;
   standardize categorical text (trim/case) without changing meaning.
6. **Deduplication** — deduplicate on the dictionary's real primary key(s). For
   near-duplicates (case/space/unit-spelling differences), normalize the key and
   group; keep the row the workorder specifies (default: the one with the most
   complete valid values), and record which rows were removed and why.

### Phase 4 — Quality report and self-check

1. Build a field-level issue list: missing count **and rate**, outlier count,
   duplicate groups, conversion count, and every action's affected rows.
2. Recompute every number in the report from the cleaned table. If a number does
   not match, fix the report — never the table.
3. State input version, rule set, tool/script version, and the exact command so
   another person can rerun and reproduce the result.
4. (Optional, budget permitting) `python3 scripts/verify_clean.py --out-dir
   /app/output -o /app/output/verify.json` re-opens the outputs and
   independently recomputes: cleaned row counts vs the report, per-field issue
   counts vs `flags.csv`, unit-convert counts vs the change log (excluding
   removed duplicates), and that every cleaned table exists. A mismatch means
   the report drifted — fix the report, never the table.

### Phase 5 — Write outputs under `/app/output`

- `result.json` — all fields from the case's `output_contract` (if present), plus
  `case_id`, `status`, `summary`, `uncertainty`, `exceptions`, and paths to the
  artifacts below (see Output contract). `status` is `partial` when any table
  failed (named in `summary.failed_tables`), `failed` when nothing ran.
- `cleaned/` — the cleaned table(s) in a reproducible format (CSV with header, or
  JSON), plus a flags view of every issue.
- `quality_report.md` and machine-readable `quality_report.json` — the field-level
  issue list, with every number recomputed.
- `change_log.jsonl` — one record per change:
  `{table, row_id, field, value_before, value_after, rule_id, reason}`.
- `provenance.json` — input hashes, dictionary/rules/workorder source, script
  version, command, Python version.
- `run.log` — the full command output.
- `verify.json` — only when the optional audit was run.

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

## Using the bundled scripts

**Mandatory (once per case):**

```bash
python3 scripts/clean_data.py --plan cleaning_plan.json --work-dir /app/work --out /app/output
```

It applies the plan deterministically and, in the same call, writes the cleaned
tables, flags view, change log, quality report (with missing rates),
`provenance.json`, and `result.json`. One failing table yields `status:
partial` (named), never a crash without `result.json`.

**Optional post-delivery audits (only when the core is already delivered and
budget clearly remains — see Budget rule):**

- `scripts/inspect_inputs.py <file> ... -o inspect_report.json` — detect
  encoding/BOM/double-encoded mojibake/delimiter/header/column types.
- `scripts/verify_clean.py --out-dir /app/output -o verify.json` — recompute
  every report number from the delivered tables.

See `examples/minimal_example.md` for a complete call and illustrative output.
