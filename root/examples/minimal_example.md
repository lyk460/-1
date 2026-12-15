# Minimal call example (illustrative)

> This is a synthetic example that shows the interface and the complete flow.
> It is NOT a formal test-case result. Real results are produced by the evaluator
> on the platform's fixed cases.

## 1. Input table (`raw/table1.csv`)

Note the injected faults: mojibake in the header (`Âµg/mL`), a wrong-unit value
(12.34 in `mg/L` where the dictionary wants `µg/mL`), a missing sentinel `-999`,
a below-detection `<LOD`, a duplicate row for `s2`, and an outlier `500`.

```
sample_id,conc_mg_l,temp_c,note
s1,12.34,25.0,ok
s2,0.0,25.1,Âµg/mL
s2,0.0,25.1,ug/mL
s3,-999,24.9,ok
s4,<LOD,25.2,ok
s5,500,24.8,ok
```

## 2. Dictionary (excerpt)

- `conc_mg_l`: dissolved concentration; dtype float; input unit `mg/L`, output
  unit `µg/mL`, factor `1.0` (1 mg/L = 1 µg/mL); precision 3; missing `["-999"]`;
  below-detection `["<LOD"]`; true zero `["0","0.0"]`; QC range `[0, 150]`.
- `sample_id`: primary key.
- `temp_c`: temperature °C; float; precision 1.
- `note`: text.

## 3. Cleaning plan (`cleaning_plan.json`)

```json
{
  "schema_version": "1.0",
  "case_id": "example-case",
  "tables": [
    {
      "id": "table1",
      "path": "raw/table1.csv",
      "format": "csv",
      "encoding": "utf-8",
      "mojibake_from": "latin-1",
      "header": true,
      "primary_key": ["sample_id"],
      "dedup_keep": "first",
      "fields": [
        {"name": "conc_mg_l", "dtype": "float", "unit_in": "mg/L", "unit_out": "ug/mL",
         "factor": 1.0, "precision": 3, "missing": ["-999"], "below_lod": ["<LOD"],
         "true_zero": ["0", "0.0"], "range": [0, 150]},
        {"name": "temp_c", "dtype": "float", "precision": 1},
        {"name": "note", "dtype": "text"}
      ]
    }
  ]
}
```

## 4. Run

```bash
python3 scripts/inspect_inputs.py /app/work/raw/table1.csv -o inspect_report.json
python3 scripts/clean_data.py \
  --plan cleaning_plan.json \
  --work-dir /app/work \
  --out /app/output
python3 scripts/verify_clean.py --out-dir /app/output -o /app/output/verify.json
```

`inspect_inputs.py` detects the encoding, BOM, double-encoded mojibake (with a
repaired preview), delimiter, header shape, and numeric/date column hints —
use it before writing the plan, never guess.

## 5. Illustrative output

`cleaned/table1.csv` (header repaired; `s2` deduplicated; `-999`→empty; `<LOD`→empty;
`500` kept and flagged as outlier):

```
sample_id,conc_mg_l,temp_c,note
s1,12.34,25.0,ok
s2,0.0,25.1,µg/mL
s3,,24.9,ok
s4,,25.2,ok
s5,500.0,24.8,ok
```

`cleaned/table1.flags.csv` (rows: `s3` missing, `s4` below_lod, `s5` outlier,
removed duplicate row). `change_log.jsonl` records every change, and
`quality_report.json` recomputes: missing=1, below_lod=1, outlier=1,
duplicate_groups_removed=1 — matching the cleaned table exactly.
`verify_clean.py` re-opens the outputs and independently confirms row counts,
per-field issue counts (vs `flags.csv`), and conversion counts (vs the change
log, excluding removed duplicates); `all_pass: true` means the report equals
the table. If a table file is unreadable, the run still delivers:
`status: partial` with the failed table named in `summary.failed_tables`.
