---
name: multistep-data-analysis
description: >-
  Orchestrates a full multi-step scientific data-analysis chain in one
  environment: data import and field alignment, cleaning, statistical analysis,
  publication-grade visualization, and report generation with numbers
  back-filled from computed results, each step with checkpoints, an audit trail
  and honest partial results. Trigger on: multi-step analysis, data analysis
  pipeline, clean and analyze, import then analyze then plot then report,
  end-to-end data analysis, reproducible workflow, run the analysis chain.
---

# Multi-step Data Analysis

Runs the real shape of a research request — a raw table plus one sentence of
need ("handle the missing and duplicates, test group differences, make the
figure, give me a report for group meeting") — as a reproducible chain of five
stages, each consuming the previous stage's artifacts:

1. **import** — SQLite/CSV in, standardized CSV out, with an inferred field map
   (column, type, missing count).
2. **clean** — exact-duplicate removal, missing/outlier marking, change log.
3. **analyze** — descriptive + inferential statistics with assumption checks,
   effect sizes and confidence intervals.
4. **visualize** — publication-grade figures with units, error-bar definitions
   and significance marks.
5. **report** — numbers back-filled from the computed JSON, never hardcoded.

Any stage that fails records its error and does not erase earlier artifacts;
the final `result.json` carries the status of every stage.

## When to use

- The case provides tabular data (SQLite/CSV) plus a dictionary and a request
  that spans more than one step (clean → analyze → plot → report).
- The task asks to produce, from raw data, an analyzable table AND statistics
  AND figures AND a written summary whose numbers match.

## Hard rules (do not violate)

1. Read the actual files and dictionary; never assume structure from labels.
2. Never overwrite the original input; import to `/app/work/raw/` first.
3. Record every cleaning decision: how many rows were dropped/deduplicated and
   by what rule; never silently treat missing as zero.
4. Check statistical assumptions before choosing a test; always report effect
   size and confidence interval with a p-value; correct for multiple comparisons.
5. Match the chart to the data and purpose; never truncate a bar baseline; state
   the error-bar definition and sample size.
6. Report numbers must be back-filled from computed results — the same number
   appears in `result.json`, the figure, and the report, and can be recomputed.
7. Save partial deliverables early; a failed stage must not hide the stages that
   succeeded.
8. Determinism: no randomness; record input hashes, script versions, and the
   exact command so the chain can be rerun.
9. Do not fabricate data, software state, or benchmark scores.

## Inputs (read at start)

- `/input/case.json` — `case_id`, task, data source paths, the data dictionary,
  and the `output_contract` (if present).
- `/input/task.md` — the case task.
- Data: SQLite (`.db`/`.sqlite`) and/or CSV/TSV; a dictionary with field names,
  semantics, units, types, and roles (group vs measurement vs target vs time).

## Workflow

### Phase 0 — Inventory and snapshot
List inputs with size and SHA-256; copy them under `/app/work/raw/`.

### Phase 1 — Write the pipeline plan
Write `/app/work/pipeline_plan.json` from the dictionary and the task. It
declares the raw source, the analysis config (group/target/predictors), the
figures, and the report title. See
`templates/pipeline_plan_template.json`.

### Phase 2 — Run the pipeline
One command runs all five stages, checkpointing each:

```bash
python3 scripts/run_pipeline.py --plan /app/work/pipeline_plan.json \
  --work-dir /app/work --out /app/output
```

The driver reuses the bundled, independently tested scripts `clean_data.py`,
`analyze.py` and `visualize.py`; it derives their sub-plans from the pipeline
plan and the inferred field types, so the same plan runs on any same-shaped data.

### Phase 3 — Verify the chain
Check `/app/output/run.log` (one line per stage with status/error), the cleaned
table under `/app/output/cleaned/`, the analysis under
`/app/output/analysis/analysis.json`, the figures under `/app/output/viz/`,
the final `report.md`, and the audit `/app/output/verify.json`. The driver runs
the audit automatically as the last stage: it verifies the cleaned row count
matches the quality report and the analysis, every declared figure exists, the
report is back-filled from the analysis numbers, and `result.json` is well
formed. **The audit is advisory: its findings are recorded in `verify.json` and
`result.json.verify`, but a failed audit check never changes the overall
`status` and never enters `exceptions`** — the five core stages alone decide
`success`/`partial`/`failed`. Re-run it standalone with
`scripts/verify_chain.py` if needed.

### Phase 4 — Write the output contract
`/app/output/result.json` must contain `case_id`, `status`, `steps` (per-stage
status and artifacts), `uncertainty`, `exceptions`, and every field the case's
`output_contract` declares. If a stage failed, `status` is `partial` and the
failure is named; never claim success for a broken chain.

## Stage responsibilities

| stage | input | output (checkpoint) |
|---|---|---|
| import | SQLite/CSV | `raw/<table>.csv`, field map |
| clean | raw CSV | `cleaned/<table>.csv`, `change_log.jsonl`, `quality_report.json` |
| analyze | cleaned CSV | `analysis/analysis.json`, `analysis/result.json`, `analysis/report.md` |
| visualize | cleaned CSV | `viz/figures/*.pdf/*.png`, `viz/result.json` |
| report | all above | `report.md` (numbers back-filled from analysis.json), `result.json`, `run.log` |
| verify | all above | `verify.json` (advisory audit of row counts, figures, back-fill, result schema; never gates status) |

## Output contract

`result.json` must include `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "steps": [],
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Empty table / missing columns / wrong types** → import fails with a named
  error; later stages report `failed`/`skipped`, not fake numbers.
- **Database connection failure / encoding error** → recorded, partial CSV (if
  readable) kept.
- **Division by zero / zero variance** → the analysis step records the issue and
  skips the undefined test.
- **Export failure / font missing / permission denied** → partial figures kept
  and the limitation named.
- **A middle stage fails** → earlier artifacts remain; the report still lists
  every stage with its status.

## Using the bundled scripts directly

Each stage can also be run alone (useful to debug one link):

```bash
python3 scripts/clean_data.py  --plan cleaning_plan.json      --work-dir /app/work --out /app/output
python3 scripts/analyze.py     --plan analysis_plan.json      --work-dir /app/output --out /app/output/analysis
python3 scripts/visualize.py   --plan visualization_plan.json --work-dir /app/output --out /app/output/viz
python3 scripts/verify_chain.py --out-dir /app/output -o /app/output/verify.json
```

See `examples/minimal_example.md` for a complete call and illustrative output.
