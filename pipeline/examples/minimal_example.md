# Minimal call example (illustrative)

> Synthetic example showing the interface and the full five-stage flow. It is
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

- `run.log`: one line per stage (import/clean/analyze/visualize/report)
  with status, error (if any) and elapsed time.
- `cleaned/groups.csv`: 24 -> 10 rows (14 exact-duplicate groups removed).
- `analysis/analysis.json`: one-way ANOVA p=0.0011, η²=0.8558, Tukey HSD
  significant pairs.
- `viz/figures/bar_group.pdf|png`: baseline at 0, `Value (a.u.)` axis, mean ± SD
  error bars, significance stars.
- `report.md`: numbers back-filled from the analysis JSON — per-group n/mean/SD,
  test statistic and p, effect size, post-hoc pairs.
- `result.json`: `case_id`, `status`, `steps`, `pipeline` (command/version),
  `uncertainty`, `exceptions`, plus every field the case's `output_contract`
  declares (re-checked field by field before delivering).

Each number in the report can be traced to `analysis.json`, `change_log.jsonl`
and `quality_report.json`, so the whole chain can be rerun and checked item by
item. `verify_chain.py` is a manual diagnostic only — run it by hand to locate a
suspected mismatch; it is not part of the automatic chain.
