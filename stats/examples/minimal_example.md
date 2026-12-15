# Minimal call example (illustrative)

> Synthetic example showing the interface and the complete flow. It is NOT a
> formal test-case result; real results are produced by the evaluator on the
> platform's fixed cases.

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
- `value`: numeric outcome, unit arbitrary; higher is "more".

## 3. Analysis plan (`analysis_plan.json`)

```json
{
  "schema_version": "1.0",
  "case_id": "example-case",
  "data": {"kind": "csv", "path": "raw/groups.csv"},
  "group_col": "group",
  "numeric_cols": ["value"],
  "alpha": 0.05,
  "dedup": true
}
```

## 4. Run

```bash
python3 scripts/analyze.py --plan analysis_plan.json --work-dir /app/work --out /app/output
python3 scripts/verify_stats.py --out-dir /app/output -o /app/output/verify_stats.json
```

## 5. Illustrative output (excerpt)

- Data quality: missing=0, outliers=0, duplicates removed (exact rows).
- Descriptive per group: n, mean, SD, median, quartiles.
- Assumptions: Shapiro–Wilk per group; Levene for equal variance.
- Inference: groups normal + equal variance → one-way ANOVA; F, p; Tukey HSD
  post-hoc pairwise differences with 95% CI. When several numeric variables are
  tested against the same groups, each test also carries a Holm-adjusted
  `p_holm` with `family_size` and `significant_after_holm`.
- Effect size: η² with its label.
- Interpretation: whether the group effect is statistically significant, the
  estimated pairwise differences and their CIs, and remaining uncertainty.

`result.json` carries `case_id`, `status`, `data_quality`, `analyses`,
`provenance`, `uncertainty`, `exceptions`; `report.md` is the human-readable
version with every number back-filled (per-group n/mean/SD, test statistic,
p and Holm-adjusted p, effect size with CI). `verify_stats.py` re-opens the
outputs and confirms p-values in range, CIs bracketing their estimates, and
the report carrying the analysis numbers. If the data file is unreadable the
run still writes `result.json` with `status: failed`; if a grouping column is
continuous, the run refuses to use it and explains why (`status: partial`).
