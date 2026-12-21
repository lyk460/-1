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

### Phase 0 — Inventory, snapshot, dictionary and contract
List inputs with size and SHA-256; copy them under `/app/work/raw/`.

**Read the data dictionary now** (field names, semantics, units, types, roles:
group vs measurement vs target vs time) and write the field-alignment checklist:
which column maps to which role, any cross-table key alignment, and any
type/unit mismatch. The whole chain's correctness starts from this mapping —
a misread dictionary corrupts every later number.

**Read the `output_contract` from `/input/case.json` now.** List every mandatory
field name it declares (and whether a rendered PDF/PNG preview is required).
This is the Phase 4 delivery checklist — a missing mandatory field loses points
even if the analysis is correct.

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

### Phase 3 — Inspect the evidence chain
After the run, confirm each stage's evidence exists: `/app/output/run.log` (one
line per stage with status/error), the cleaned table under
`/app/output/cleaned/` plus `change_log.jsonl` and `quality_report.json`, the
analysis under `/app/output/analysis/analysis.json`, the figures under
`/app/output/viz/`, and the back-filled `report.md`. These artifacts — plus the
input hashes, script version and command in `result.json` — are the audit
trail; they make every number recomputable.

**Do not run a separate audit script automatically.** Each stage already writes
its own evidence, and a redundant cross-check adds a failure point without new
evidence. `scripts/verify_chain.py` stays available as a *manual* tool: run it
only when you suspect a specific number mismatch and want to locate it.

### Phase 4 — Write the output contract
`/app/output/result.json` must contain `case_id`, `status`, `steps` (per-stage
status and artifacts), `uncertainty`, `exceptions`, and every field the case's
`output_contract` declares. Before delivering, re-check the Phase 0 contract
checklist field by field: every mandatory field must be present with a real
value (not `null`, not an empty placeholder). Add any missing field now. If a
stage failed, `status` is `partial` and the failure is named; never claim
success for a broken chain.

## Stage responsibilities

| stage | input | output (checkpoint) |
|---|---|---|
| import | SQLite/CSV | `raw/<table>.csv`, field map |
| clean | raw CSV | `cleaned/<table>.csv`, `change_log.jsonl`, `quality_report.json` |
| analyze | cleaned CSV | `analysis/analysis.json`, `analysis/result.json`, `analysis/report.md` |
| visualize | cleaned CSV | `viz/figures/*.pdf/*.png`, `viz/result.json` |
| report | all above | `report.md` (numbers back-filled from analysis.json), `result.json`, `run.log` |
| *(manual)* verify | all above | `verify.json` — optional, run by hand only to locate a suspected number mismatch; never part of the automatic chain |

## Output contract

The case's `output_contract` (from `/input/case.json`) is authoritative: read it
in Phase 0 and fill **every** field it declares with a real value; re-check the
checklist before delivering in Phase 4. The default below is only for cases
that declare no contract:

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
```

`scripts/verify_chain.py --out-dir /app/output -o /app/output/verify.json` is a
manual diagnostic only — run it by hand to locate a suspected mismatch; it is
not part of the automatic chain.

See `examples/minimal_example.md` for a complete call and illustrative output.
