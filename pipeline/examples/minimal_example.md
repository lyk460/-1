# Minimal call example (illustrative)

> Synthetic example showing the interface and the full six-stage flow. It is
> NOT a formal test-case result; real results are produced by the evaluator on
> the platform's fixed cases.

## 1. Input data (`raw/groups.csv`)

Three groups with a numeric outcome (8 rows each before dedup):

```
group,value
A,2
A,3
A,4
A,5
B,8
B,9
B,10
B,9
C,4
C,5
C,6
C,5
```

## 2. Dictionary (excerpt)

- `group`: categorical factor, 3 levels (A/B/C).
- `value`: numeric outcome, unit `a.u.`; higher is "more".

## 3. Pipeline plan (`pipeline_plan.json`)

```json
{
  "schema_version": "1.0",
  "case_id": "example-case",
  "raw": {"kind": "csv", "path": "raw/groups.csv"},
  "table_id": "groups",
  "clean": {"dedup": true},
  "analysis": {"group_col": "group", "numeric_cols": ["value"]},
  "visualization": {"figures": [
    {"id": "bar_group", "type": "bar", "x": "group", "y": "value",
     "xlabel": "Group", "ylabel": "Value", "yunit": "a.u.",
     "errorbar": "sd", "source": "groups"}
  ]},
  "report": {"title": "Group comparison"}
}
```

## 4. Run

```bash
python3 scripts/run_pipeline.py --plan pipeline_plan.json --work-dir /app/work --out /app/output
```

## 5. Illustrative output (excerpt)

- `run.log`: one line per stage (import/clean/analyze/visualize/report/verify)
  with status, error (if any) and elapsed time.
- `cleaned/groups.csv`: 24 -> 10 rows (14 exact-duplicate groups removed).
- `analysis/analysis.json`: one-way ANOVA p=0.0011, η²=0.8558, Tukey HSD
  significant pairs.
- `viz/figures/bar_group.pdf|png`: baseline at 0, `Value (a.u.)` axis, mean ± SD
  error bars, significance stars.
- `report.md`: numbers back-filled from the analysis JSON — per-group n/mean/SD,
  test statistic and p, effect size, post-hoc pairs.
- `verify.json`: 12 checks all pass (cleaned rows = quality report = analysis,
  figures exist, report back-filled, result schema). The audit is advisory: a
  failed check is recorded here and in `result.json.verify`, but never changes
  the overall `status` and never enters `exceptions`.
- `result.json`: `case_id`, `status`, `steps`, `pipeline` (command/version),
  `verify`, `uncertainty`, `exceptions`.

Each number in the report can be traced to `analysis.json` and the cleaned table,
and `verify.json` re-checks the hand-offs, so the whole chain can be rerun and
checked item by item.
