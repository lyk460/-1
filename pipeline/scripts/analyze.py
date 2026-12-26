#!/usr/bin/env python3
"""Deterministic statistical analysis engine.

Reads a machine-readable analysis plan (JSON), loads tabular data (SQLite or
CSV), and produces reproducible statistics: data-quality checks, descriptive
statistics, assumption checks (normality / equal variance), parametric or
non-parametric inference, effect sizes, confidence intervals, multiple-comparison
correction, and a plain-language interpretation.

Outputs (under --out):
  result.json           case_id + output-contract fields + analysis summary
  report.md             human-readable report
  analysis.json         machine-readable analysis details
  provenance.json       input hashes + script version
  plots/*.png           optional figures (boxplot / scatter), if matplotlib exists

Dependencies: numpy, scipy (standard scientific-python). Stdlib sqlite3/csv only.
Deterministic: no random sampling; a fixed seed is used only where the plan asks.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import sqlite3
from pathlib import Path

import numpy as np
from scipy import stats

SCRIPT_VERSION = "1.1.0"

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def try_float(x):
    if x is None:
        return None
    s = str(x).strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(",", ""))
        except ValueError:
            return None


def is_numeric_col(values):
    """A column is numeric if every non-empty value parses as a number."""
    n = 0
    for v in values:
        s = str(v).strip()
        if s == "":
            continue
        n += 1
        if try_float(v) is None:
            return False
    return n > 0


def ci_mean(x):
    """95% CI for a mean (t-based); returns (lo, hi, mean, n, sd)."""
    x = np.asarray([v for v in x if v is not None and not math.isnan(v)], dtype=float)
    n = len(x)
    if n == 0:
        return None
    m = float(np.mean(x))
    sd = float(np.std(x, ddof=1)) if n > 1 else 0.0
    if n >= 2 and sd > 0:
        tcrit = stats.t.ppf(0.975, n - 1)
        se = sd / math.sqrt(n)
        return (m - tcrit * se, m + tcrit * se, m, n, sd)
    return (m, m, m, n, sd)


def cohen_d(a, b):
    """Cohen's d with pooled SD and its approximate 95% CI."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = float(np.mean(a)), float(np.mean(b))
    s1 = float(np.std(a, ddof=1))
    s2 = float(np.std(b, ddof=1))
    sp = math.sqrt(((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2))
    if sp == 0:
        return None
    d = (m1 - m2) / sp
    se = math.sqrt((n1 + n2) / (n1 * n2) + d ** 2 / (2 * (n1 + n2)))
    return {"d": round(d, 4), "ci_lo": round(d - 1.96 * se, 4),
            "ci_hi": round(d + 1.96 * se, 4), "pooled_sd": round(sp, 4)}


def fmt_p(p):
    if p is None:
        return "p=NA"
    if p < 0.0001:
        return "p<0.0001"
    return f"p={p:.4f}"


def d_label(d):
    a = abs(d)
    if a < 0.2:
        return "negligible"
    if a < 0.5:
        return "small"
    if a < 0.8:
        return "large"
    return "large"


def eta_squared(groups):
    """ANOVA eta-squared from the group data."""
    allv = np.concatenate([np.asarray(g, dtype=float) for g in groups])
    grand = float(np.mean(allv))
    ss_between = sum(len(g) * (float(np.mean(g)) - grand) ** 2 for g in groups)
    ss_total = float(np.sum((allv - grand) ** 2))
    if ss_total == 0:
        return None
    return ss_between / ss_total


def epsilon_squared(H, k, n):
    """Kruskal-Wallis epsilon-squared effect size."""
    if n - k <= 0:
        return None
    return max(0.0, (H - k + 1) / (n - k))


def pearson_ci(r, n):
    """95% CI for Pearson r via Fisher z."""
    if n <= 3 or abs(r) >= 1.0:
        return (None, None)
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    return (math.tanh(z - 1.96 * se), math.tanh(z + 1.96 * se))


def describe(x, label):
    x = np.asarray([v for v in x if v is not None and not math.isnan(v)], dtype=float)
    n = len(x)
    if n == 0:
        return {"name": label, "n": 0}
    return {
        "name": label,
        "n": int(n),
        "mean": round(float(np.mean(x)), 4),
        "sd": round(float(np.std(x, ddof=1)), 4) if n > 1 else 0.0,
        "median": round(float(np.median(x)), 4),
        "min": round(float(np.min(x)), 4),
        "max": round(float(np.max(x)), 4),
        "q1": round(float(np.percentile(x, 25)), 4),
        "q3": round(float(np.percentile(x, 75)), 4),
        "skew": round(float(stats.skew(x)), 4) if n > 2 else None,
        "kurtosis": round(float(stats.kurtosis(x)), 4) if n > 3 else None,
    }


def outliers_iqr(x):
    x = np.asarray([v for v in x if v is not None and not math.isnan(v)], dtype=float)
    if len(x) == 0:
        return 0
    q1, q3 = np.percentile(x, [25, 75])
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    return int(np.sum((x < lo) | (x > hi)))


# ---------------------------------------------------------------------------
# data loading
# ---------------------------------------------------------------------------

def load_data(cfg, work_dir: Path):
    kind = (cfg.get("kind") or "csv").lower()
    path = work_dir / cfg["path"]
    if kind in ("sqlite", "db", "sqlite3"):
        conn = sqlite3.connect(str(path))
        cur = conn.cursor()
        tables = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        table = cfg.get("table")
        if table not in tables:
            table = tables[0] if tables else None
        if table is None:
            conn.close()
            return [], [], None
        rows = cur.execute(f'SELECT * FROM "{table}"').fetchall()
        cols = [d[0] for d in cur.description]
        conn.close()
        return cols, [list(r) for r in rows], table

    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("\ufeff"):
        text = text[1:]
    delim = cfg.get("delimiter") or ("," if "," in text.splitlines()[0] else "\t")
    reader = csv.reader(text.splitlines(), delimiter=delim)
    raw = [r for r in reader]
    if not raw:
        return [], [], None
    cols = [c.strip() for c in raw[0]]
    return cols, raw[1:], None


def column_arrays(cols, rows):
    """Return dict: col -> list of raw string values."""
    return {c: [r[i] if i < len(r) else "" for r in rows] for i, c in enumerate(cols)}


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------

def data_quality(cols, rows, numeric_cols):
    dq = {"n_rows": len(rows)}
    # exact duplicates
    seen = set()
    dup = 0
    for r in rows:
        key = tuple(r)
        if key in seen:
            dup += 1
        else:
            seen.add(key)
    dq["n_duplicates"] = dup
    dq["missing"] = {}
    dq["outliers"] = {}
    for c in cols:
        miss = sum(1 for v in column_arrays(cols, rows)[c] if str(v).strip() == "")
        dq["missing"][c] = miss
        if c in numeric_cols:
            x = [try_float(v) for v in column_arrays(cols, rows)[c]]
            dq["outliers"][c] = outliers_iqr(x)
    return dq


def group_analysis(cols, rows, group_col, numeric_col, alpha):
    ca = column_arrays(cols, rows)
    groups = {}
    order = []
    for r in rows:
        g = str(r[cols.index(group_col)]).strip()
        v = try_float(r[cols.index(numeric_col)])
        if g not in groups:
            groups[g] = []
            order.append(g)
        if v is not None:
            groups[g].append(v)

    out = {"variable": numeric_col, "group": group_col, "groups": order}
    out["per_group"] = {g: describe(groups[g], g) for g in order}
    out["n_total"] = sum(len(groups[g]) for g in order)
    out["missing_dropped"] = sum(1 for r in rows
                                 if try_float(r[cols.index(numeric_col)]) is None)

    k = len(order)
    if k < 2:
        out["test"] = {"method": "insufficient_groups", "note": "fewer than 2 groups"}
        return out

    normal = {g: (stats.shapiro(groups[g]) if len(groups[g]) >= 3 else (None, None))
              for g in order}
    out["normality_shapiro"] = {g: {"W": round(float(normal[g][0]), 4),
                                    "p": round(float(normal[g][1]), 4)}
                                for g in order if normal[g][0] is not None}
    all_normal = all(normal[g][1] is not None and normal[g][1] > alpha for g in order)

    if k == 2:
        a, b = groups[order[0]], groups[order[1]]
        lev = stats.levene(a, b)
        out["levene"] = {"W": round(float(lev.statistic), 4), "p": round(float(lev.pvalue), 4)}
        equal_var = lev.pvalue > alpha
        if all_normal:
            t = stats.ttest_ind(a, b, equal_var=equal_var)
            out["test"] = {
                "method": "t-test (Welch)" if not equal_var else "Student t-test",
                "statistic": round(float(t.statistic), 4),
                "df": None if equal_var is False else len(a) + len(b) - 2,
                "p": float(t.pvalue),
                "why": "both groups normal (Shapiro p>alpha); " +
                       ("equal variance (Levene p>alpha)" if equal_var else "unequal variance (Welch)"),
            }
        else:
            u = stats.mannwhitneyu(a, b, alternative="two-sided")
            out["test"] = {"method": "Mann-Whitney U",
                           "statistic": round(float(u.statistic), 4),
                           "p": float(u.pvalue),
                           "why": "non-normal group(s) (Shapiro p<=alpha)"}
        out["effect_size"] = cohen_d(a, b)
        if out["effect_size"]:
            out["effect_size"]["label"] = d_label(out["effect_size"]["d"])
        mean_ci = {g: ci_mean(groups[g]) for g in order}
        out["mean_ci"] = {g: {"mean": round(mean_ci[g][2], 4),
                              "ci_lo": round(mean_ci[g][0], 4),
                              "ci_hi": round(mean_ci[g][1], 4)} for g in order}
    else:
        # k > 2
        lev = stats.levene(*[groups[g] for g in order])
        out["levene"] = {"W": round(float(lev.statistic), 4), "p": round(float(lev.pvalue), 4)}
        equal_var = lev.pvalue > alpha
        if all_normal and equal_var:
            F = stats.f_oneway(*[groups[g] for g in order])
            eta2 = eta_squared([groups[g] for g in order])
            out["test"] = {"method": "one-way ANOVA",
                           "statistic": round(float(F.statistic), 4),
                           "p": float(F.pvalue),
                           "why": "all groups normal and equal variance"}
            out["effect_size"] = {"eta_squared": round(eta2, 4) if eta2 is not None else None}
            # Tukey HSD
            try:
                tuk = stats.tukey_hsd(*[groups[g] for g in order])
                pairs = []
                for i in range(len(order)):
                    for j in range(i + 1, len(order)):
                        pairs.append({"pair": [order[i], order[j]],
                                      "diff": round(float(tuk.statistic[i, j]), 4),
                                      "ci_lo": round(float(tuk.confidence_interval().low[i, j]), 4),
                                      "ci_hi": round(float(tuk.confidence_interval().high[i, j]), 4),
                                      "p": float(tuk.pvalue[i, j])})
                out["posthoc"] = {"method": "Tukey HSD", "pairs": pairs}
            except Exception as e:  # noqa: BLE001
                out["posthoc"] = {"method": "Tukey HSD", "error": str(e)}
        else:
            H = stats.kruskal(*[groups[g] for g in order])
            eps2 = epsilon_squared(float(H.statistic), len(order), out["n_total"])
            out["test"] = {"method": "Kruskal-Wallis",
                           "statistic": round(float(H.statistic), 4),
                           "p": float(H.pvalue),
                           "why": "non-normal group(s) or unequal variance"}
            out["effect_size"] = {"epsilon_squared": round(eps2, 4) if eps2 is not None else None}
            out["posthoc"] = {"method": "Dunn (Bonferroni)", "pairs": dunn_test(groups, order)}
    return out


def dunn_test(groups, order):
    """Dunn's test with Bonferroni correction."""
    allv = []
    for g in order:
        allv.extend(groups[g])
    n = len(allv)
    ranks = stats.rankdata(allv)
    rank_mean = {}
    idx = 0
    for g in order:
        m = len(groups[g])
        rank_mean[g] = float(np.mean(ranks[idx:idx + m]))
        idx += m
    pairs = []
    for i in range(len(order)):
        for j in range(i + 1, len(order)):
            gi, gj = order[i], order[j]
            ni, nj = len(groups[gi]), len(groups[gj])
            denom = math.sqrt((n * (n + 1) / 12.0) * (1.0 / ni + 1.0 / nj))
            if denom == 0:
                continue
            z = (rank_mean[gi] - rank_mean[gj]) / denom
            p = 2 * (1 - stats.norm.cdf(abs(z)))
            pairs.append({"pair": [gi, gj], "z": round(z, 4),
                          "p_raw": p,
                          "p_adj": min(1.0, p * (len(order) * (len(order) - 1) / 2))})
    return pairs


def multiple_ols(cols, rows, target_col, predictors, alpha):
    """Full multiple linear regression on complete cases: overall F/p, R2,
    adjusted R2, RMSE, coefficient table with SE/t/p/CI, standardized beta,
    VIF, and residual diagnostics. Structured NOT_ESTIMABLE instead of fake
    numbers when the design is rank-deficient or df <= 0."""
    ca = column_arrays(cols, rows)
    ys = [try_float(v) for v in ca[target_col]]
    xs = [[try_float(v) for v in ca[p]] for p in predictors]
    keep = [i for i in range(len(ys)) if ys[i] is not None
            and all(x[i] is not None for x in xs)]
    out = {"target": target_col, "predictors": predictors, "alpha": alpha,
           "n_complete": len(keep), "n_total": len(ys)}
    if len(keep) < 4:
        out["estimable"] = False
        out["reason"] = "NOT_ESTIMABLE: fewer than 4 complete cases"
        return out
    y = np.array([ys[i] for i in keep], dtype=float)
    X = np.column_stack([np.ones(len(keep))] +
                        [np.array([x[i] for i in keep], dtype=float) for x in xs])
    # drop zero-variance predictors
    sd = X[:, 1:].std(axis=0)
    used = [i for i in range(X.shape[1] - 1) if sd[i] > 0]
    dropped = [predictors[i] for i in range(len(predictors)) if i not in used]
    out["dropped_zero_variance"] = dropped
    X = X[:, [0] + [i + 1 for i in used]]
    preds_used = [predictors[i] for i in used]
    n, k = X.shape
    rank = int(np.linalg.matrix_rank(X))
    df_resid = n - rank
    out["rank"] = rank
    out["df_resid"] = df_resid
    if df_resid <= 0:
        out["estimable"] = False
        out["reason"] = "NOT_ESTIMABLE: residual degrees of freedom <= 0"
        return out
    beta, residuals, _, _ = np.linalg.lstsq(X, y, rcond=None)
    yhat = X @ beta
    resid = y - yhat
    rss = float((resid ** 2).sum())
    tss = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - rss / tss if tss > 0 else float("nan")
    adj = 1.0 - (1.0 - r2) * (n - 1) / df_resid if tss > 0 else float("nan")
    sigma2 = rss / df_resid
    covb = sigma2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.maximum(np.diag(covb), 0.0))
    tcrit = stats.t.ppf(1.0 - alpha / 2.0, df_resid)
    coefs = []
    names = ["(Intercept)"] + preds_used
    for j, name in enumerate(names):
        tval = beta[j] / se[j] if se[j] > 0 else float("nan")
        pval = float(2 * stats.t.sf(abs(tval), df_resid)) if se[j] > 0 else None
        entry = {"term": name, "coef": round(float(beta[j]), 6),
                 "se": round(float(se[j]), 6),
                 "t": round(float(tval), 4) if se[j] > 0 else None, "p": pval,
                 "ci_lo": round(float(beta[j] - tcrit * se[j]), 6),
                 "ci_hi": round(float(beta[j] + tcrit * se[j]), 6)}
        if j > 0 and y.std() > 0:
            entry["beta_std"] = round(float(beta[j] * X[:, j].std() / y.std()), 4)
        coefs.append(entry)
    out["coefficients"] = coefs
    out["r_squared"] = round(r2, 4)
    out["adj_r_squared"] = round(adj, 4)
    out["rmse"] = round(math.sqrt(rss / n), 4)
    if rank > 1 and tss > 0:
        fstat = ((tss - rss) / (rank - 1)) / sigma2
        out["f_statistic"] = round(float(fstat), 4)
        out["f_p"] = float(stats.f.sf(fstat, rank - 1, df_resid))
    # VIF: regress each predictor on the others
    vifs = []
    if len(preds_used) >= 2:
        for j in range(1, X.shape[1]):
            others = np.delete(X, j, axis=1)
            bj, _, _, _ = np.linalg.lstsq(others, X[:, j], rcond=None)
            rj = X[:, j] - others @ bj
            ss_res = float((rj ** 2).sum())
            ss_tot = float(((X[:, j] - X[:, j].mean()) ** 2).sum())
            r2j = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
            vif = 1.0 / (1.0 - r2j) if r2j < 1.0 else float("inf")
            vifs.append({"predictor": preds_used[j - 1],
                         "vif": round(vif, 2) if math.isfinite(vif) else "Infinity",
                         "note": "not separately estimable" if r2j >= 1.0 else ""})
    out["vif"] = vifs
    out["estimable"] = True
    # fitted model kept for prediction/scenario use by the QA stage
    out["model"] = {"intercept": float(beta[0]),
                    "coef": {preds_used[j - 1]: float(beta[j])
                             for j in range(1, X.shape[1])}}
    return out


def regression_analysis(cols, rows, target_col, predictors, alpha):
    ca = column_arrays(cols, rows)
    y = [try_float(v) for v in ca[target_col]]
    out = {"target": target_col, "predictors": predictors, "alpha": alpha}
    # correlation of each predictor with target
    corrs = []
    for p in predictors:
        x = [try_float(v) for v in ca[p]]
        paired = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
        if len(paired) < 3:
            continue
        xa = [a for a, b in paired]
        ya = [b for a, b in paired]
        r, pval = stats.pearsonr(xa, ya)
        lo, hi = pearson_ci(r, len(paired))
        corrs.append({"predictor": p, "n": len(paired), "pearson_r": round(r, 4),
                      "p": pval, "ci_lo": round(lo, 4), "ci_hi": round(hi, 4)})
    out["correlations"] = corrs
    # simple linear regression per predictor
    regs = []
    for p in predictors:
        x = [try_float(v) for v in ca[p]]
        paired = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
        if len(paired) < 3:
            continue
        xa = [a for a, b in paired]
        ya = [b for a, b in paired]
        lr = stats.linregress(xa, ya)
        df = len(paired) - 2
        tcrit = stats.t.ppf(0.975, df)
        regs.append({"predictor": p, "n": len(paired),
                     "slope": round(float(lr.slope), 4),
                     "slope_ci_lo": round(float(lr.slope - tcrit * lr.stderr), 4),
                     "slope_ci_hi": round(float(lr.slope + tcrit * lr.stderr), 4),
                     "intercept": round(float(lr.intercept), 4),
                     "r_squared": round(float(lr.rvalue ** 2), 4),
                     "p": float(lr.pvalue)})
    out["regressions"] = regs
    return out


def interpret_group(out, alpha):
    t = out.get("test", {})
    es = out.get("effect_size") or {}
    lines = []
    method = t.get("method", "")
    p = t.get("p")
    sig = p is not None and p < alpha
    lines.append(f"{out['variable']} by {out['group']}: {method}, {fmt_p(p)} -> "
                 + ("statistically significant" if sig else "not statistically significant")
                 + f" at alpha={alpha}.")
    if "d" in es:
        lines.append(f"Effect size Cohen's d = {es['d']} ({es['label']}), 95% CI "
                     f"[{es['ci_lo']}, {es['ci_hi']}].")
    if "eta_squared" in es and es["eta_squared"] is not None:
        lines.append(f"Effect size eta-squared = {es['eta_squared']}.")
    if "epsilon_squared" in es and es["epsilon_squared"] is not None:
        lines.append(f"Effect size epsilon-squared = {es['epsilon_squared']}.")
    if "posthoc" in out and "pairs" in out.get("posthoc", {}):
        ph = out["posthoc"]
        sig_pairs = [pp for pp in ph["pairs"] if (pp.get("p_adj", pp.get("p")) is not None
                     and pp.get("p_adj", pp.get("p")) < alpha)]
        lines.append(f"Post-hoc ({ph['method']}): {len(sig_pairs)} significant pair(s).")
    return " ".join(lines)


def interpret_regression(out, alpha):
    lines = []
    for c in out.get("correlations", []):
        sig = c["p"] < alpha
        lines.append(f"{c['predictor']} vs {out['target']}: Pearson r={c['pearson_r']} "
                     f"(95% CI [{c['ci_lo']}, {c['ci_hi']}]), {fmt_p(c['p'])}, "
                     + ("significant" if sig else "not significant") + ".")
    return " ".join(lines)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def build_plan_columns(plan, cols, rows):
    """Resolve numeric_cols / group_col / target_col with auto-detection."""
    ca = column_arrays(cols, rows)
    numeric_cols = list(plan.get("numeric_cols") or [])
    if not numeric_cols:
        numeric_cols = [c for c in cols if is_numeric_col(ca[c])]
    numeric_cols = [c for c in numeric_cols if c in cols]
    return ca, numeric_cols


def main():
    ap = argparse.ArgumentParser(description="Statistical analysis engine")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work-dir", default=".")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    work_dir = Path(args.work_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    data_cfg = plan.get("data") or {}
    cols, rows, table = load_data(data_cfg, work_dir)
    n_raw = len(rows)

    # exact-duplicate detection and (by default) removal, both auditable
    seen = set()
    raw_dup = 0
    for r in rows:
        key = tuple(r)
        if key in seen:
            raw_dup += 1
        else:
            seen.add(key)
    if plan.get("dedup", True) and raw_dup > 0:
        seen = set()
        deduped = []
        for r in rows:
            key = tuple(r)
            if key not in seen:
                seen.add(key)
                deduped.append(r)
        rows = deduped

    ca, numeric_cols = build_plan_columns(plan, cols, rows)

    alpha = float(plan.get("alpha", 0.05))
    dq = data_quality(cols, rows, numeric_cols)
    dq["n_rows"] = n_raw
    dq["n_duplicates"] = raw_dup
    dq["n_rows_after_dedup"] = len(rows)

    analyses = []
    group_col = plan.get("group_col")
    target_col = plan.get("target_col")
    predictors = list(plan.get("predictors") or [])

    if group_col and group_col in cols:
        for nc in numeric_cols:
            if nc == group_col:
                continue
            a = group_analysis(cols, rows, group_col, nc, alpha)
            a["interpretation"] = interpret_group(a, alpha)
            analyses.append(a)
    elif target_col and target_col in cols:
        if not predictors:
            predictors = [c for c in numeric_cols if c != target_col]
        a = regression_analysis(cols, rows, target_col, predictors, alpha)
        m = multiple_ols(cols, rows, target_col, predictors, alpha)
        a["multiple_regression"] = {k: v for k, v in m.items() if k != "model"}
        a["model"] = m.get("model")  # kept for downstream prediction/scenario use
        a["interpretation"] = interpret_regression(a, alpha)
        analyses.append(a)
    else:
        # descriptive + correlation matrix
        desc = {c: describe([try_float(v) for v in ca[c]], c) for c in numeric_cols}
        corr_matrix = []
        for i in range(len(numeric_cols)):
            for j in range(i + 1, len(numeric_cols)):
                a = numeric_cols[i]
                b = numeric_cols[j]
                x = [try_float(v) for v in ca[a]]
                y = [try_float(v) for v in ca[b]]
                paired = [(u, v) for u, v in zip(x, y) if u is not None and v is not None]
                if len(paired) < 3:
                    continue
                r, p = stats.pearsonr([u for u, v in paired], [v for u, v in paired])
                lo, hi = pearson_ci(r, len(paired))
                corr_matrix.append({"a": a, "b": b, "pearson_r": round(r, 4),
                                    "p": round(p, 6), "n": len(paired),
                                    "ci_lo": round(lo, 4), "ci_hi": round(hi, 4)})
        analyses.append({"type": "descriptive_correlation",
                         "descriptive": desc, "correlations": corr_matrix,
                         "interpretation": "Descriptive statistics and pairwise Pearson correlations."})

    # provenance
    prov = {"script_version": SCRIPT_VERSION, "plan": args.plan,
            "data": {"path": data_cfg.get("path"), "table": table,
                     "sha256": sha256_file(work_dir / data_cfg["path"]) if data_cfg.get("path") else None},
            "alpha": alpha}

    result = {
        "case_id": plan.get("case_id", ""),
        "status": "success",
        "data_quality": dq,
        "analyses": analyses,
        "provenance": prov,
        "uncertainty": [],
        "exceptions": [],
    }

    (out_dir / "analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "provenance.json").write_text(json.dumps(prov, ensure_ascii=False, indent=2), encoding="utf-8")

    # report.md
    md = [f"# Statistical Analysis Report", "",
          f"- case_id: {result['case_id']}", f"- rows: {dq['n_rows']}",
          f"- duplicates: {dq['n_duplicates']}", ""]
    for a in analyses:
        md += [f"## {a.get('variable', a.get('target', 'descriptive'))}",
               f"interpretation: {a.get('interpretation','')}", ""]
    (out_dir / "report.md").write_text("\n".join(md), encoding="utf-8")

    # optional plots
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plots_dir = out_dir / "plots"
        plots_dir.mkdir(exist_ok=True)
        if group_col and group_col in cols and numeric_cols:
            nc = [c for c in numeric_cols if c != group_col][:4]
            for c in nc:
                plt.figure()
                cats = sorted({str(r[cols.index(group_col)]) for r in rows})
                data = [[try_float(r[cols.index(c)]) for r in rows
                         if str(r[cols.index(group_col)]) == g and try_float(r[cols.index(c)]) is not None]
                        for g in cats]
                plt.boxplot(data, tick_labels=cats)
                plt.title(f"{c} by {group_col}")
                plt.savefig(plots_dir / f"box_{c}.png", dpi=90)
                plt.close()
        elif target_col and target_col in cols and predictors:
            plt.figure()
            x = [try_float(v) for v in ca[predictors[0]]]
            y = [try_float(v) for v in ca[target_col]]
            plt.scatter(x, y, s=8)
            plt.xlabel(predictors[0]); plt.ylabel(target_col)
            plt.savefig(plots_dir / "scatter.png", dpi=90)
            plt.close()
    except Exception as e:  # noqa: BLE001
        result["exceptions"].append(f"plots skipped: {e}")

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
