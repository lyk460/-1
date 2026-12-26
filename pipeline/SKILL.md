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

Runs a raw table plus one sentence of need ("handle the missing and duplicates,
test group differences, make the figure, give me a report") as a deterministic
five-stage chain: import → clean → analyze → visualize → report, each stage
checkpointed and consuming only the previous stage's artifacts. When the case
carries `questions`/`scenario`, a `qa` stage answers each from computed
artifacts only, or marks it unsupported with a reason.

## When to use

- Tabular data (SQLite/CSV) plus a request spanning more than one step
  (clean → analyze → plot → report), or an `output_contract` to satisfy.
- Not for: causal/experimental design, model innovation, prose-only summaries.

## Hard rules (do not violate)

1. Read the actual files, dictionary and `output_contract`; never assume
   structure or content from labels; never fabricate data, states or scores.
2. Never overwrite the original input; import to `/app/work/raw/` first.
3. Record every cleaning decision (rows dropped, rule used); never silently
   treat missing as zero.
4. Check statistical assumptions before choosing a test; report effect size
   and CI with every p-value.
5. Match the chart to the data; never truncate a bar baseline; state the
   error-bar definition and n.
6. Report numbers are back-filled from computed JSON — never hardcoded.
7. A failed stage keeps earlier artifacts; `status=partial` names the failure.
8. Determinism: no randomness without a fixed seed; record input hashes,
   script versions and the exact command.

## Invocation (one command)

```bash
# default: infer the analysis design from the data itself
python3 scripts/run_pipeline.py --data raw/<file.csv|.db> \
  --work-dir /app/work --out /app/output
```

- Inference picks group-comparison (text/class-like column) or regression
  (dictionary target, else last numeric column) plus a matching figure set;
  every choice and reason lands in `pipeline_plan.resolved.json`.
- `--case /input/case.json` (default: `/input/case.json` or
  `<work-dir>/input/case.json`) supplies case_id, questions, scenario and the
  output_contract.
- `--dictionary <file>` field roles (group/target) override inference.
- To force a specific design, write `pipeline_plan.json` (see
  `templates/pipeline_plan_template.json`) and pass `--plan`; explicit
  `analysis`/`visualization` sections override the inferred ones.
- Deps: Python 3.10+, numpy, scipy, matplotlib; stdlib sqlite3/csv. No network.

## Stages and checkpoints

| stage | input → output | evidence |
|---|---|---|
| import | SQLite/CSV → `raw/<table>.csv` | field map, source hash |
| infer | data + optional dictionary | `pipeline_plan.resolved.json` (mode + per-column reasons) |
| clean | raw CSV → `cleaned/<table>.csv` | `change_log.jsonl`, `quality_report.json` |
| analyze | cleaned CSV | `analysis/analysis.json` (group tests with effect sizes, or full multiple OLS: F/p, R², coefficient CI, β_std, VIF) |
| qa | case questions/scenario + artifacts | `answers.json` (supported with evidence, or unsupported with reason; extrapolation flagged, observational ≠ causal) |
| visualize | cleaned CSV | `viz/figures/*.pdf/*.png`, `viz/result.json` (diverging RdBu_r correlation heatmap) |
| report | all above | `report.md` (numbers back-filled; Q&A + human-confirmation sections), `run.log` |

`result.json` carries `case_id`, `status`, `steps`, `design_origin`
(auto/explicit), `questions`, `uncertainty`, `exceptions`, and every field the
case's `output_contract` requires — filled from real artifacts; anything
unfillable is listed in `contract_compliance.required_fields_unpopulated`,
never invented. Re-check the contract field by field before delivering.

## Exceptions

- Empty table / missing columns / wrong types / DB failure / encoding error →
  named at the failing stage; later stages report `failed`/`skipped`.
- Division by zero / zero variance / rank-deficient OLS → the affected test is
  skipped or structured `NOT_ESTIMABLE`; other results are kept.
- Figure export failure → partial figures kept, limitation named.

## Manual tools

- `scripts/verify_chain.py --out-dir /app/output -o verify.json` — run by hand
  ONLY to locate a suspected number mismatch; never in the automatic chain.
- `clean_data.py` / `analyze.py` / `visualize.py` can run alone with their own
  plan JSON to debug one stage (see `examples/minimal_example.md`).
