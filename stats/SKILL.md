---
name: statistical-analysis
description: >-
  Reproducible statistical analysis and interpretation of research data (SQLite
  databases or CSV tables): data-quality checks, descriptive statistics,
  normality and equal-variance assumption checks, parametric or non-parametric
  inference with effect sizes and confidence intervals, multiple-comparison
  correction, and plain-language interpretation. Trigger on: statistical analysis,
  group comparison, t-test, ANOVA, Kruskal-Wallis, correlation, regression,
  effect size, confidence interval, hypothesis test, interpret results, describe
  data, compare groups, analyze the dataset.
---

# Statistical Analysis & Interpretation

Deterministic, auditable statistics for tabular research data. It turns a dirty
table (missing values, outliers, duplicates, a SQLite database or CSV export)
into a reproducible statistical result: descriptive statistics, a correctly
chosen test with its assumptions checked, an effect size with a confidence
interval, and a plain-language interpretation that separates statistical
significance from practical importance.

## When to use

- The case provides tabular data (SQLite database and/or CSV) plus a data
  dictionary or field descriptions.
- The task asks to describe data, compare groups, test a hypothesis, quantify an
  association, or interpret results.

## Hard rules (do not violate)

1. Read the actual files. Never assume content from file names, labels, or the
   topic's domain.
2. Never overwrite the original input. Work on a copy.
3. Check assumptions before choosing a test (normality, equal variance); never
   force a parametric test onto non-normal small samples.
4. Always report an effect size and a confidence interval with a p-value. A p-value
   alone is not a result; `p < alpha` is not "proved effective".
5. Report missing/outlier/duplicate handling explicitly: how many rows were
   dropped or flagged and why. Never silently treat missing as zero.
6. Correct for multiple comparisons; do not "shop" for significance by switching
   methods.
7. State units and significant figures for every statistic.
8. Do not fabricate data, software state, or benchmark scores. A partial result
   must say what it could not do.
9. Determinism: no random sampling unless the plan sets a seed; record versions,
   hashes, and the exact command so another person can rerun the same numbers.
10. **Frame the question before touching the data**: write down the hypothesis,
    outcome/predictor roles, the design (independent groups, number of groups),
    the target effect, and the multiplicity family before running any test.
11. **Distinguish confirmatory from exploratory**: run the planned analysis first
    and report it; a non-significant planned result is the result. Label anything
    found while exploring as exploratory — do not try alternative tests, subgroups,
    or outlier-removal schemes until `p < alpha`.
12. **A non-significant result is not evidence of no effect** (a small sample may
    simply be underpowered). Report "no evidence of a difference", never "no
    difference".

## Inputs (read at start)

- `/input/case.json` — `case_id`, task description, data source paths, the data
  dictionary, and the `output_contract` (if present).
- `/input/task.md` — the case's task instructions.
- Data: a SQLite database (`.db` / `.sqlite`) and/or CSV/TSV tables.
- A data dictionary: field names, semantics, units, types, and which field is the
  group/class variable versus a numeric measurement.

## Workflow

### Phase 0 — Frame the question (before touching the data)

Write a short analysis intent before loading data. State:

- the hypothesis or research question;
- outcome and predictor/group roles (from the task, not yet from the data);
- the design: number of groups (independent comparisons). If the data are
  paired/repeated, flag it in `exceptions` and do not run an independent test —
  this skill does not automate paired designs.
- the target effect (what difference/association matters in the field's units);
- the multiplicity family (how many tests will be run together).

This pre-registration is what makes the final numbers interpretable: tests chosen
after peeking at the data cannot be treated as confirmatory. Mark any analysis
added later as exploratory.

### Phase 1 — Inventory, snapshot, and contract

1. List every input file with size and SHA-256 hash.
2. Read `/input/case.json`; record `case_id`, data source, and `output_contract`.
3. **Read the `output_contract` now and write down every mandatory field name** (and
   whether a rendered PDF/PNG preview is required). This is the Phase 4 delivery
   checklist — a missing mandatory field loses points even if the statistics are
   correct.
4. Copy inputs under `/app/work/raw/`; work only on copies.

### Phase 2 — Read and understand (ask before guessing units/types)

1. Read the dictionary and field semantics. Determine each column's role:
   - numeric / continuous (measurement),
   - categorical / group (the factor whose levels are compared),
   - identifier (not analyzed),
   - target (for regression / prediction tasks).
2. Record each field's **unit and type** (μg vs mg, string vs numeric, date vs
   category). If the dictionary does not state a field's unit or type and the
   task needs that field, **do not hard-compute it** — flag the field, ask for
   the correct口径 in `result.json.uncertainty`, and continue with the fields
   whose units/types are known. A wrong unit silently corrupts every number
   downstream.
3. Load the data. For SQLite, enumerate tables and columns (`PRAGMA table_info`);
   for CSV, sniff delimiter and read cells as text to preserve precision.

### Phase 3 — Run the engine

Write `analysis_plan.json` (data source, `group_col`/`target_col`/`predictors`,
α, dedup) and run `analyze.py` (see *Using the bundled scripts*). The engine
deterministically performs data quality (missingness, IQR outliers, exact
duplicates with row indices), descriptive statistics (n/mean/SD/median/
quartiles/skew/kurtosis per variable and group), assumption checks
(Shapiro–Wilk, Levene), inference, effect sizes with 95% CIs, and writes a
back-filled interpretation into `report.md`. Your job after the run is to
review `column_resolution`, the warnings, and the interpretation — not to
redo the arithmetic.

The engine's decision rules (know them; you must defend the choice):

| Design | Rule |
|---|---|
| Two groups, numeric | both normal + equal var → Student t; normal + unequal var → Welch; non-normal → Mann–Whitney U |
| ≥3 groups, numeric | normal + equal var → one-way ANOVA + Tukey HSD; otherwise → Kruskal–Wallis + Dunn-Bonferroni |
| Two numeric variables | Pearson r (Fisher-z 95% CI); non-normal → Spearman ρ |
| Two categorical variables | chi-square + Cramér's V (0.1/0.3/0.5); sparse-cell warning |
| Numeric target vs predictors | per-predictor simple regression: slope, R², p, slope 95% CI |
| Effect sizes | Cohen's d (0.2/0.5/0.8); η² (0.01/0.06/0.14) or ε²; r; Cramér's V; mean difference / slope with CIs |
| Multiplicity | post-hoc pairs (Tukey/Dunn) AND the variable family per group set (Holm: `p_raw`, `p_holm`, `family_size`); no method-shopping |
| Continuous-looking grouping column (>20 distinct numeric values) | refused as a factor; named in `exceptions`, `status: partial` |

Interpretation discipline (the engine's wording follows this; keep it when
you edit): statistically significant ≠ practically important; the CI is the
range for the estimate, not for individuals; a non-significant result is "no
evidence of a difference", never "no difference"; results from the plan are
confirmatory, anything added after seeing the data is exploratory.

### Phase 4 — Write outputs under `/app/output`

- `result.json` — all fields from the case's `output_contract` (if present), plus
  `case_id`, `status`, `data_quality`, `analyses`, `provenance`, `uncertainty`,
  `exceptions`. `status` is `partial` when any variable failed or the grouping
  column was rejected (named in `exceptions`), `failed` when nothing ran —
  `result.json` is written in every case.

**Before delivering, re-check the Phase 1 contract checklist field by field.**
Every mandatory `output_contract` field must be present in `result.json` with a
real value (not `null`, not an empty placeholder). Add any missing field now;
do not deliver a `result.json` that omits a mandatory field. For a case with no
declared contract, deliver the default root fields: `case_id`, `status`,
`data_quality`, `analyses`, `provenance`, `uncertainty`, `exceptions`.
- `report.md` — human-readable report with the numbers back-filled: per-group
  n/mean/SD/median/range, test statistic and p (plus Holm-adjusted p for a
  multi-variable family), effect size with CI, post-hoc counts, regression
  r/slope/R²/CI.
- `analysis.json` — machine-readable full analysis.
- `provenance.json` — input hashes, script version, α, command, Python version.
- `cleaned_table.csv` — the post-dedup table the statistics came from.
- `plots/` — boxplots (group comparisons) or scatter plots (regression), when
  matplotlib is available.

### Phase 5 — Verify consistency (advisory)

```bash
python3 scripts/verify_stats.py --out-dir /app/output -o /app/output/verify_stats.json
```

Re-opens the outputs and checks: p-values in [0,1], every CI brackets its
estimate, R² in [0,1], group n sums to n_total, Holm p ≥ raw p, and the report
actually carries the analysis numbers. A failed check is evidence — fix the
report, never the data.

## Exception handling

- **Sample too small / zero variance in a group** → report; do not run a test that
  is undefined.
- **Assumptions fail** → use the non-parametric alternative; say so.
- **High missingness** → report the proportion; do not impute silently.
- **Grouping column looks continuous** (>20 distinct numeric values) → refuse to
  use it as a factor, name it in `exceptions`, deliver `status: partial`, and
  ask for the correct grouping variable.
- **One variable's test fails** → record the named exception; the other
  variables still complete; `status: partial`.
- **Data file unreadable / plan broken** → `result.json` is still written with
  `status: failed` and the named error.
- **Unknown units / ambiguous field type** → do not hard-compute it; flag the
  field, record the question in `uncertainty`, and continue with the fields whose
  units/types are known, marking the affected field `partial` — never guess a
  unit or type.
- **Database connection failure / missing table** → record the error; continue
  with readable inputs.

## Minimal example (illustrative, not a real case result)

See `examples/minimal_example.md`.

## Using the bundled scripts

`scripts/analyze.py` runs the whole pipeline deterministically from a machine-
readable `analysis_plan.json` (data source, group/target/predictors, α, dedup).
`scripts/verify_stats.py` audits the outputs' internal consistency (advisory).
The agent reads the case and dictionary, writes the plan, then runs:

```bash
python3 scripts/analyze.py --plan analysis_plan.json \
  --case /input/case.json --task-md /input/task.md \
  --work-dir /app/work --out /app/output
python3 scripts/verify_stats.py --out-dir /app/output -o /app/output/verify_stats.json
```

Always pass `--case` and `--task-md` when they exist. The engine then:

- **Resolves columns deterministically** (recorded in `column_resolution`):
  the plan's explicit `group_col`/`target_col` win; otherwise case.json keys
  (`target`/`target_column`/`value_key`, `group_by`/`group_key`/`group`), then
  task text (a 分组/grouped-by cue names the grouping column; the first
  numeric column the task mentions becomes the target), then a low-cardinality
  integer column as grouping **only with a grouping cue**. The grouping column
  is never used as the target. If nothing resolves, the run is descriptive.
- **Fills the case's `output_contract` at the result root** in any of its
  forms (field list / dict / JSON-Schema / JSON string): `sources`,
  `uncertainty`, `change_records`, `cleaned_table`, `figures`,
  `chart_choice`, `outlier_scan`, `duplicate_report`,
  `variance_homogeneity` and more are produced from the actual run; fields it
  cannot produce are named in `contract_fields.unpopulated` and
  `uncertainty` — never fabricated. A declared field that would overwrite an
  existing root key is preserved under `contract_field_values` instead.
- **Loads messy inputs robustly**: headerless `.data` files (numeric first
  row → synthetic `col_N` names, no row lost), UTF-8/UTF-16/GB18030 decoding,
  `,`/`;`/tab/`|`-delimited files, leading-decimal values (`.28`), and SQLite
  side tables named notes/metadata/provenance are skipped when a real table
  exists.
- **Writes `cleaned_table.csv`** (post-dedup rows) and records every change
  (duplicate row indices, outlier flags with bounds) for audit.
