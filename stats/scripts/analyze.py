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
import re
import sqlite3
import sys
from pathlib import Path

import numpy as np
from scipy import stats

SCRIPT_VERSION = "3.0.0"

# ---------------------------------------------------------------------------
# column name normalization + resolution (case keys -> task.md -> data hints)
# ---------------------------------------------------------------------------

def norm_key(s):
    """Normalize a column name for matching: lowercase, collapse _/space/-."""
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def match_column(name, cols):
    """Find the data column matching `name` by normalized key; None if none."""
    n = norm_key(name)
    for c in cols:
        if norm_key(c) == n:
            return c
    return None


_TARGET_KEYS = ("target", "target_column", "value_key", "y", "outcome", "y_key")
_GROUP_KEYS = ("group_by", "group_key", "group", "by", "factor", "group_column")
_GROUP_CUE_RE = None  # lazily built


def _group_cue_re():
    global _GROUP_CUE_RE
    if _GROUP_CUE_RE is None:
        _GROUP_CUE_RE = re.compile(
            r"(?:按|按照|以)\s*([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff ]{0,30}?)\s*(?:分组|分类)"
            r"|group(?:ed)?\s+by\s+([A-Za-z_][\w ]{0,30})"
            r"|by\s+([A-Za-z_][\w ]{0,30})\s+group", re.IGNORECASE)
    return _GROUP_CUE_RE


def _low_cardinality_numeric(col_vals):
    """Distinct integer-like values in [2, 10] -> plausible encoded grouping."""
    vals = [try_float(v) for v in col_vals]
    vals = [v for v in vals if v is not None]
    if len(vals) < 4:
        return False
    distinct = sorted(set(vals))
    if not (2 <= len(distinct) <= 10):
        return False
    return all(abs(v - round(v)) < 1e-9 for v in distinct)


def resolve_columns(plan, case, task_text, cols, rows):
    """Resolve (target_col, group_col) deterministically and record the source.

    Priority: plan explicit > case.json explicit keys > task.md grouping cue /
    column mention order > low-cardinality numeric grouping (only with a
    grouping cue) > univariate. The grouping column NEVER becomes the target.
    """
    ca = column_arrays(cols, rows)
    resolution = {"target": None, "group": None, "candidates": [], "source": {}}

    target = plan.get("target_col")
    if target:
        resolution["target"] = target
        resolution["source"]["target"] = "plan"
    group = plan.get("group_col")
    if group:
        resolution["group"] = group
        resolution["source"]["group"] = "plan"

    case = case or {}
    if not target:
        for k in _TARGET_KEYS:
            if case.get(k):
                m = match_column(case[k], cols)
                if m:
                    resolution["target"] = m
                    resolution["source"]["target"] = f"case.{k}"
                    break
    if not group:
        for k in _GROUP_KEYS:
            if case.get(k):
                m = match_column(case[k], cols)
                if m:
                    resolution["group"] = m
                    resolution["source"]["group"] = f"case.{k}"
                    break

    # task.md / task text: grouping cue, then mention order for the target
    text = task_text or str(case.get("task") or "")
    if text and not group:
        for m in _group_cue_re().finditer(text):
            for gname in m.groups():
                if not gname:
                    continue
                mc = match_column(gname.strip(), cols)
                if mc:
                    resolution["group"] = mc
                    resolution["source"]["group"] = "task_md_grouping_cue"
                    break
            if resolution["group"]:
                break
    if text:
        mentions = [c for c in cols if c in text or norm_key(c) in norm_key(text)]
        resolution["candidates"] = mentions
        if not resolution["target"] and mentions:
            numeric_mentions = [c for c in mentions
                                if is_numeric_col(ca[c]) and c != resolution["group"]]
            if numeric_mentions:
                resolution["target"] = numeric_mentions[0]
                resolution["source"]["target"] = "task_md_mention_order"

    # low-cardinality numeric column as grouping, ONLY with a grouping cue
    if not group and text and re.search(r"分组|group", text, re.IGNORECASE):
        for c in cols:
            if c != resolution["target"] and _low_cardinality_numeric(ca[c]):
                resolution["group"] = c
                resolution["source"]["group"] = "low_cardinality_numeric_with_cue"
                break

    # hard rule: the grouping column is never the target
    if resolution["target"] and resolution["target"] == resolution["group"]:
        resolution["target"] = None
        resolution["source"]["target"] = "cleared_equals_group"

    return resolution


# ---------------------------------------------------------------------------
# output contract normalization + root-level field fill
# ---------------------------------------------------------------------------

def normalize_contract(raw):
    """Accept dict / list / JSON-Schema / JSON-string contract; return field list."""
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:  # noqa: BLE001
            return [raw] if raw.strip() else []
    if isinstance(raw, list):
        out = []
        for item in raw:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                out.append(item.get("name") or item.get("field") or "")
        return [f for f in out if f]
    if isinstance(raw, dict):
        if "properties" in raw:
            req = raw.get("required") or []
            return list(req) or list(raw["properties"].keys())
        if "fields" in raw:
            return normalize_contract(raw["fields"])
        return list(raw.keys())
    return []


def build_contract_fields(fields, ctx):
    """Fill every declared contract field with a REAL value from the run context.

    ctx keys: data_path, data_sha256, change_records, figures, chart_choice,
    cleaned_table, outlier_scan, duplicate_report, variance_homogeneity,
    analyses, report_path, plan_path, uncertainty, exceptions, status, case_id.
    Returns (values, unpopulated).
    """
    providers = {
        "case_id": lambda: ctx.get("case_id"),
        "status": lambda: ctx.get("status"),
        "sources": lambda: ([{"path": ctx["data_path"], "sha256": ctx["data_sha256"]}]
                            if ctx.get("data_path") else None),
        "uncertainty": lambda: ctx.get("uncertainty") or [],
        "exceptions": lambda: ctx.get("exceptions") or [],
        "change_records": lambda: ctx.get("change_records") or [],
        "figures": lambda: ctx.get("figures") or [],
        "chart_choice": lambda: ctx.get("chart_choice"),
        "cleaned_table": lambda: ctx.get("cleaned_table"),
        "outlier_scan": lambda: ctx.get("outlier_scan"),
        "duplicate_report": lambda: ctx.get("duplicate_report"),
        "variance_homogeneity": lambda: ctx.get("variance_homogeneity"),
        "analyses": lambda: ctx.get("analyses"),
        "results_table": lambda: ctx.get("analyses"),
        "analysis": lambda: ctx.get("analyses"),
        "report": lambda: ctx.get("report_path"),
        "report_md": lambda: ctx.get("report_path"),
        "plan": lambda: ctx.get("plan_path"),
        "data_quality": lambda: ctx.get("data_quality"),
        "provenance": lambda: ctx.get("provenance"),
    }
    values, unpopulated = {}, []
    for f in fields:
        if f in providers:
            v = providers[f]()
            if v is not None:
                values[f] = v
            else:
                unpopulated.append(f)
        else:
            unpopulated.append(f)
    return values, unpopulated


# ---------------------------------------------------------------------------
# robust input loading (encoding, delimiter, headerless, sqlite table choice)
# ---------------------------------------------------------------------------

def _decode_text(raw_bytes):
    """UTF-8 (with BOM) -> UTF-16 (BOM/NUL pattern) -> GB18030; record encoding."""
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return raw_bytes.decode(enc), enc
        except (UnicodeDecodeError, UnicodeError):
            pass
    try:
        return raw_bytes.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw_bytes.decode("gb18030", errors="replace"), "gb18030"


def _guess_delimiter(lines):
    """Pick the delimiter with the most consistent column count (>1)."""
    best, best_score = ",", 0
    for d in (",", ";", "\t", "|"):
        counts = [len(line.split(d)) for line in lines[:10] if line.strip()]
        if counts and min(counts) > 1 and len(set(counts)) == 1:
            score = min(counts)
            if score > best_score:
                best, best_score = d, score
    return best


def _row_is_numeric(row):
    vals = [c for c in row if str(c).strip()]
    if not vals:
        return False
    numeric = sum(1 for c in vals if try_float(c) is not None)
    return numeric >= 0.8 * len(vals)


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
            # skip notes/metadata/provenance side tables when a real one exists
            real = [t for t in tables
                    if not re.search(r"notes|metadata|provenance|readme", t, re.IGNORECASE)]
            table = real[0] if real else (tables[0] if tables else None)
        if table is None:
            conn.close()
            return [], [], None
        rows = cur.execute(f'SELECT * FROM "{table}"').fetchall()
        cols = [d[0] for d in cur.description]
        conn.close()
        return cols, [list(r) for r in rows], table

    text, _enc = _decode_text(path.read_bytes())
    lines = text.splitlines()
    if not lines:
        return [], [], None
    delim = cfg.get("delimiter") or _guess_delimiter(lines)
    reader = csv.reader(lines, delimiter=delim)
    raw = [r for r in reader]
    if not raw:
        return [], [], None
    # headerless data (e.g. UCI .data): first row numeric like the rest
    if _row_is_numeric(raw[0]) and len(raw) > 1 and _row_is_numeric(raw[1]):
        cols = [f"col_{i + 1}" for i in range(len(raw[0]))]
        return cols, raw, None
    cols = [c.strip() for c in raw[0]]
    return cols, raw[1:], None

try:  # Windows consoles default to GBK; never crash on CJK output
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass


def holm_adjust(p_values):
    """Holm-Bonferroni adjusted p-values for a family of tests (same order)."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m - rank) * p_values[i])
        running = max(running, val)
        adj[i] = running
    return adj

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
        # raw mean difference with 95% CI (domain units), direction = order[0] - order[1]
        n1, n2 = len(a), len(b)
        m1, m2 = float(np.mean(a)), float(np.mean(b))
        s1 = float(np.std(a, ddof=1)) if n1 > 1 else 0.0
        s2 = float(np.std(b, ddof=1)) if n2 > 1 else 0.0
        diff = m1 - m2
        if n1 >= 2 and n2 >= 2 and (s1 > 0 or s2 > 0):
            se = math.sqrt(s1 ** 2 / n1 + s2 ** 2 / n2)
            dfw = (se ** 2) ** 2 / ((s1 ** 2 / n1) ** 2 / (n1 - 1) + (s2 ** 2 / n2) ** 2 / (n2 - 1))
            tcrit = stats.t.ppf(0.975, dfw)
            out["mean_difference"] = {
                "direction": f"{order[0]} - {order[1]}",
                "diff": round(diff, 4),
                "ci_lo": round(diff - tcrit * se, 4),
                "ci_hi": round(diff + tcrit * se, 4),
            }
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


def cramers_v(table):
    """Cramer's V from a contingency table (categorical association strength)."""
    table = np.asarray(table, dtype=float)
    n = table.sum()
    min_dim = min(table.shape) - 1
    if min_dim <= 0 or n == 0:
        return None
    chi2 = float(stats.chi2_contingency(table, correction=False)[0])
    return float(np.sqrt(chi2 / (n * min_dim)))


def categorical_association(cols, rows, col_a, col_b, alpha):
    """Chi-square independence test + Cramer's V for two categorical columns."""
    ia, ib = cols.index(col_a), cols.index(col_b)
    pairs = [(str(r[ia]).strip(), str(r[ib]).strip()) for r in rows
             if str(r[ia]).strip() != "" and str(r[ib]).strip() != ""]
    n = len(pairs)
    levels_a = sorted({p[0] for p in pairs})
    levels_b = sorted({p[1] for p in pairs})
    if len(levels_a) < 2 or len(levels_b) < 2:
        return {"type": "categorical_association", "col_a": col_a, "col_b": col_b,
                "n": n, "test": {"method": "chi-square (independence)", "p": None},
                "effect_size": None,
                "interpretation": ("association undefined: fewer than 2 levels in one "
                                   "column after removing empty cells.")}
    table = np.zeros((len(levels_a), len(levels_b)))
    ia_ = {v: i for i, v in enumerate(levels_a)}
    ib_ = {v: i for i, v in enumerate(levels_b)}
    for x, y in pairs:
        table[ia_[x], ib_[y]] += 1
    try:
        chi2, p, dof, _expected = stats.chi2_contingency(table, correction=False)
        v = cramers_v(table)
        warn = ""
        if min(table.shape) > 1:
            row_sums = table.sum(axis=1, keepdims=True)
            col_sums = table.sum(axis=0, keepdims=True)
            expected = (row_sums * col_sums) / table.sum()
            if (expected < 5).any():
                warn = (" some expected cell counts < 5; chi-square may be "
                        "unreliable — consider Fisher's exact test.")
        label = "small" if v < 0.1 else ("medium" if v < 0.3 else "large")
    except Exception as e:  # noqa: BLE001
        return {"type": "categorical_association", "col_a": col_a, "col_b": col_b,
                "n": n, "error": f"{type(e).__name__}: {e}",
                "interpretation": "association could not be computed."}
    sig = p is not None and p < alpha
    interp = (f"{col_a} x {col_b}: chi-square test of independence "
              f"statistic={round(float(chi2), 4)}, df={int(dof)}, "
              f"p={round(float(p), 6)} -> "
              + ("statistically associated" if sig else "not statistically associated")
              + f" at alpha={alpha}. Effect size Cramer's V = {round(v, 4)} ({label}); "
              + "V measures association strength only, not a causal or directional effect.")
    if warn:
        interp += warn
    return {"type": "categorical_association",
            "col_a": col_a, "col_b": col_b, "n": n,
            "levels_a": levels_a, "levels_b": levels_b,
            "contingency": [[int(x) for x in row] for row in table],
            "test": {"method": "chi-square (independence)",
                     "statistic": round(float(chi2), 4), "dof": int(dof),
                     "p": round(float(p), 6)},
            "effect_size": {"cramers_v": round(v, 4), "label": label},
            "interpretation": interp}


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
    ci_handled = False
    if "d" in es and "ci_lo" in es and "ci_hi" in es:
        ci_handled = True
        lo, hi = es["ci_lo"], es["ci_hi"]
        width = hi - lo
        base = ("The 95% CI "
                f"[{lo}, {hi}] is the range for the estimated effect, not for "
                "individual observations;")
        if lo > 0 or hi < 0:
            lines.append(f"{base} it excludes zero, so the effect's direction is well-supported.")
        elif width <= 0.2:  # narrower than Cohen's d 'small' threshold
            lines.append(f"{base} it is narrow and centered near zero — consistent "
                         "with no effect larger than small (here a 'no meaningful "
                         "difference' reading is defensible).")
        else:
            lines.append(f"{base} it straddles zero and is wide — inconclusive: no "
                         "evidence of a difference, and the sample may be underpowered.")
    if out.get("mean_difference"):
        md = out["mean_difference"]
        lines.append(f"Mean difference ({md['direction']}) = {md['diff']} in the "
                     f"outcome's own units, 95% CI [{md['ci_lo']}, {md['ci_hi']}].")
    if sig:
        lines.append("Statistical significance does not by itself mean practical "
                     "importance; judge the effect size and CI in the field's context.")
    elif p is not None and not ci_handled:
        lines.append("A non-significant result is not evidence of no effect — the "
                     "sample may simply be underpowered.")
    return " ".join(lines)


def interpret_regression(out, alpha):
    lines = []
    for c in out.get("correlations", []):
        sig = c["p"] < alpha
        lines.append(f"{c['predictor']} vs {out['target']}: Pearson r={c['pearson_r']} "
                     f"(95% CI [{c['ci_lo']}, {c['ci_hi']}]), {fmt_p(c['p'])}, "
                     + ("significant" if sig else "not significant") + ".")
    lines.append("Confidence intervals are ranges for the estimated r/slope, not for "
                 "individual observations; significance does not by itself imply "
                 "practical importance. A non-significant result is not evidence of "
                 "no effect — the sample may be underpowered.")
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


def _num(x, nd=4):
    if x is None:
        return "n/a"
    if isinstance(x, float):
        return str(round(x, nd))
    return str(x)


def _render_analysis_md(a, alpha):
    """One analysis block for report.md with numbers back-filled."""
    md = []
    if "variable" in a and "group" in a:
        md += [f"## {a['variable']} by {a['group']}", ""]
        for g in a.get("groups", []):
            d = (a.get("per_group") or {}).get(g) or {}
            md += [f"- {g}: n={d.get('n')}, mean={_num(d.get('mean'))}, sd={_num(d.get('sd'))}, "
                   f"median={_num(d.get('median'))} [{_num(d.get('min'))}, {_num(d.get('max'))}]"]
        t = a.get("test") or {}
        line = f"- test: {t.get('method', 'n/a')} (statistic={_num(t.get('statistic'))}, {fmt_p(t.get('p'))})"
        if t.get("p_holm") is not None:
            line += f"; Holm-adjusted p={_num(t['p_holm'])} (family of {t.get('family_size')})"
        md += [line, f"- why: {t.get('why', '')}"]
        es = a.get("effect_size") or {}
        if "d" in es and es["d"] is not None:
            md += [f"- effect size: Cohen's d={_num(es['d'])} ({es.get('label', '')}) "
                   f"95% CI [{_num(es.get('ci_lo'))}, {_num(es.get('ci_hi'))}]"]
        elif es.get("eta_squared") is not None:
            md += [f"- effect size: eta-squared={_num(es['eta_squared'])}"]
        elif es.get("epsilon_squared") is not None:
            md += [f"- effect size: epsilon-squared={_num(es['epsilon_squared'])}"]
        if a.get("mean_difference"):
            mdd = a["mean_difference"]
            md += [f"- mean difference ({mdd['direction']}): {_num(mdd['diff'])} "
                   f"95% CI [{_num(mdd['ci_lo'])}, {_num(mdd['ci_hi'])}] (outcome units)"]
        ph = a.get("posthoc") or {}
        if ph.get("pairs"):
            sig = [pp for pp in ph["pairs"]
                   if (pp.get("p_adj", pp.get("p")) is not None
                       and float(pp.get("p_adj", pp.get("p", 1))) < alpha)]
            md += [f"- post-hoc ({ph.get('method')}): {len(sig)} significant pair(s)"]
        md += [f"- interpretation: {a.get('interpretation', '')}", ""]
    elif "target" in a and "predictors" in a:
        md += [f"## {a['target']} (regression)", ""]
        for c in a.get("correlations", []):
            md += [f"- {c['predictor']}: Pearson r={_num(c['pearson_r'])} "
                   f"(95% CI [{_num(c['ci_lo'])}, {_num(c['ci_hi'])}]), {fmt_p(c['p'])}"]
        for r in a.get("regressions", []):
            md += [f"- {r['predictor']}: slope={_num(r['slope'])} "
                   f"(95% CI [{_num(r['slope_ci_lo'])}, {_num(r['slope_ci_hi'])}]), "
                   f"R2={_num(r['r_squared'])}, {fmt_p(r['p'])}"]
        md += [f"- interpretation: {a.get('interpretation', '')}", ""]
    elif a.get("type") == "categorical_association":
        md += [f"## {a['col_a']} x {a['col_b']} (categorical association)", ""]
        t = a.get("test") or {}
        md += [f"- test: {t.get('method', 'n/a')} (statistic={_num(t.get('statistic'))}, "
               f"df={_num(t.get('dof'))}, {fmt_p(t.get('p'))}); n={a.get('n')}"]
        es = a.get("effect_size") or {}
        if es and es.get("cramers_v") is not None:
            md += [f"- effect size: Cramer's V={_num(es['cramers_v'])} ({es.get('label', '')})"]
        md += [f"- interpretation: {a.get('interpretation', '')}", ""]
    else:
        md += ["## Descriptive statistics", ""]
        for col, d in (a.get("descriptive") or {}).items():
            md += [f"- {col}: n={d.get('n')}, mean={_num(d.get('mean'))}, "
                   f"sd={_num(d.get('sd'))}, median={_num(d.get('median'))}, "
                   f"[{_num(d.get('min'))}, {_num(d.get('max'))}]"]
        if a.get("correlations"):
            md += ["", "Top pairwise correlations:"]
            for c in sorted(a["correlations"], key=lambda x: -abs(x["pearson_r"]))[:5]:
                md += [f"- {c['a']} x {c['b']}: r={_num(c['pearson_r'])}, {fmt_p(c['p'])}"]
        md += [f"- interpretation: {a.get('interpretation', '')}", ""]
    return md


def main():
    ap = argparse.ArgumentParser(description="Statistical analysis engine")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--case", default="",
                    help="case.json path: explicit column keys + output_contract")
    ap.add_argument("--task-md", default="",
                    help="task.md path: grouping cues and column mentions")
    ap.add_argument("--work-dir", default=".")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        _run(args, out_dir)
    except Exception as e:  # noqa: BLE001 — result.json must exist even on failure
        case_id = ""
        try:
            case_id = json.loads(Path(args.plan).read_text(encoding="utf-8")).get("case_id", "")
        except Exception:  # noqa: BLE001
            pass
        result = {"case_id": case_id, "status": "failed",
                  "exceptions": [f"{type(e).__name__}: {e}"], "uncertainty": []}
        (out_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)


def _run(args, out_dir: Path):
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    work_dir = Path(args.work_dir)

    data_cfg = plan.get("data") or {}
    cols, rows, table = load_data(data_cfg, work_dir)
    n_raw = len(rows)

    # exact-duplicate detection and (by default) removal, both auditable
    seen = set()
    raw_dup = 0
    dup_indices = []
    for i, r in enumerate(rows):
        key = tuple(r)
        if key in seen:
            raw_dup += 1
            dup_indices.append(i)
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

    # deterministic column resolution: case.json explicit keys -> task text
    # cues -> low-cardinality grouping; the plan's explicit choices win
    case = {}
    if getattr(args, "case", None):
        try:
            case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            case = {}
    task_text = str(case.get("task") or "")
    if getattr(args, "task_md", None):
        try:
            task_text += "\n" + Path(args.task_md).read_text(encoding="utf-8",
                                                              errors="replace")
        except Exception:  # noqa: BLE001
            pass
    resolution = resolve_columns(plan, case, task_text, cols, rows)

    alpha = float(plan.get("alpha", 0.05))
    dq = data_quality(cols, rows, numeric_cols)
    dq["n_rows"] = n_raw
    dq["n_duplicates"] = raw_dup
    dq["n_rows_after_dedup"] = len(rows)

    analyses = []
    exceptions = []
    group_col = plan.get("group_col") or resolution.get("group")
    target_col = plan.get("target_col") or resolution.get("target")
    predictors = list(plan.get("predictors") or [])

    # guard: a continuous column must not be used as the grouping factor
    group_col_blocked = None
    if group_col and group_col in cols:
        gi = cols.index(group_col)
        vals = [str(r[gi]).strip() for r in rows]
        distinct = set(vals)
        numeric_like = sum(1 for v in distinct if try_float(v) is not None)
        if len(distinct) > 20 and numeric_like >= 0.9 * len(distinct):
            group_col_blocked = (f"group_col '{group_col}' has {len(distinct)} distinct "
                                 f"numeric values; it looks continuous, not categorical. "
                                 f"Confirm the grouping variable with the data dictionary.")
            exceptions.append(group_col_blocked)

    if group_col and group_col in cols and not group_col_blocked:
        test_cols = [nc for nc in numeric_cols if nc != group_col]
        for nc in test_cols:
            try:
                a = group_analysis(cols, rows, group_col, nc, alpha)
                a["interpretation"] = interpret_group(a, alpha)
                analyses.append(a)
            except Exception as e:  # noqa: BLE001 — one failed variable must not kill the run
                exceptions.append(f"{nc}: {type(e).__name__}: {e}")
        # family-wise Holm correction across the variables tested on the same groups
        ps = [(i, a["test"]["p"]) for i, a in enumerate(analyses)
              if isinstance((a.get("test") or {}).get("p"), float)]
        if len(ps) > 1:
            adj = holm_adjust([p for _, p in ps])
            for (i, raw), ph in zip(ps, adj):
                analyses[i]["test"]["p_raw"] = round(raw, 6)
                analyses[i]["test"]["p_holm"] = round(ph, 6)
                analyses[i]["test"]["family_size"] = len(ps)
                analyses[i]["test"]["significant_after_holm"] = ph < alpha
    elif target_col and target_col in cols:
        if not predictors:
            predictors = [c for c in numeric_cols if c != target_col]
        try:
            a = regression_analysis(cols, rows, target_col, predictors, alpha)
            a["interpretation"] = interpret_regression(a, alpha)
            analyses.append(a)
        except Exception as e:  # noqa: BLE001
            exceptions.append(f"regression: {type(e).__name__}: {e}")
    elif not group_col_blocked:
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

    # categorical x categorical association (chi-square + Cramer's V), if planned
    for pair in list(plan.get("categorical_assoc") or []):
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            continue
        ca_col, cb_col = pair
        if ca_col not in cols or cb_col not in cols:
            exceptions.append(f"categorical_assoc: column {ca_col}/{cb_col} not in data")
            continue
        try:
            a = categorical_association(cols, rows, ca_col, cb_col, alpha)
            analyses.append(a)
        except Exception as e:  # noqa: BLE001
            exceptions.append(f"categorical_assoc {ca_col}x{cb_col}: {type(e).__name__}: {e}")

    # provenance
    prov = {"script_version": SCRIPT_VERSION, "plan": args.plan,
            "command": " ".join(sys.argv), "python": sys.version.split()[0],
            "data": {"path": data_cfg.get("path"), "table": table,
                     "sha256": sha256_file(work_dir / data_cfg["path"]) if data_cfg.get("path") else None},
            "alpha": alpha}

    status = "partial" if exceptions else "success"

    # ---- contract-facing artifacts -------------------------------------
    # variance homogeneity (first grouped analysis that computed Levene)
    var_hom = None
    for a in analyses:
        if a.get("levene"):
            var_hom = {"method": "Levene", **a["levene"],
                       "equal_variance": a["levene"]["p"] > alpha}
            break
    # outlier scan per numeric column (IQR 1.5 flags, never removed)
    outlier_scan = {}
    for c in numeric_cols:
        vals = [try_float(v) for v in ca[c]]
        vals = [v for v in vals if v is not None]
        if len(vals) >= 4:
            q1, q3 = np.percentile(np.asarray(vals, dtype=float), [25, 75])
            iqr = q3 - q1
            lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            idx = [i for i, v in enumerate(vals) if v < lo or v > hi]
            if idx:
                outlier_scan[c] = {"n_flagged": len(idx),
                                   "row_indices": idx[:20],
                                   "bounds": [round(float(lo), 4), round(float(hi), 4)]}
    # cleaned table (post-dedup) written alongside the outputs
    cleaned_rel = "cleaned_table.csv"
    try:
        with (out_dir / cleaned_rel).open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            w.writerows(rows)
    except Exception:  # noqa: BLE001
        cleaned_rel = None
    change_records = []
    if raw_dup:
        change_records.append({"action": "dedup", "n_removed": raw_dup,
                               "removed_row_indices": dup_indices[:50],
                               "policy": "exact duplicates removed" if plan.get("dedup", True)
                               else "exact duplicates kept (plan.dedup=false)"})
    duplicate_report = {"n_duplicates": raw_dup,
                        "duplicate_row_indices": dup_indices[:50],
                        "removed": bool(plan.get("dedup", True))}

    result = {
        "case_id": plan.get("case_id", "") or case.get("case_id", ""),
        "status": status,
        "data_quality": dq,
        "analyses": analyses,
        "provenance": prov,
        "uncertainty": exceptions,
        "exceptions": exceptions,
        "column_resolution": resolution,
        "sources": ([{"path": data_cfg.get("path"), "table": table,
                      "sha256": prov["data"]["sha256"]}] if data_cfg.get("path") else []),
        "change_records": change_records,
        "cleaned_table": cleaned_rel,
        "outlier_scan": outlier_scan,
        "duplicate_report": duplicate_report,
        "variance_homogeneity": var_hom,
    }

    # fill every field the case's output_contract declares, at the ROOT level;
    # a declared field that would overwrite an existing root key with a
    # different value is moved aside instead (never silently lost)
    contract_fields = normalize_contract(case.get("output_contract"))
    if contract_fields:
        ctx = dict(result)
        ctx.update({"data_path": data_cfg.get("path"),
                    "data_sha256": prov["data"]["sha256"],
                    "figures": [], "chart_choice": None,
                    "report_path": "report.md", "plan_path": args.plan})
        values, unpopulated = build_contract_fields(contract_fields, ctx)
        conflicts = []
        for k, v in values.items():
            if k in result and result[k] != v:
                conflicts.append({"field": k, "kept": "existing root value"})
                result.setdefault("contract_field_values", {})[k] = v
            else:
                result[k] = v
        result["contract_fields"] = {"declared": contract_fields,
                                     "populated": sorted(values.keys()),
                                     "unpopulated": unpopulated,
                                     "conflicts": conflicts}
        if unpopulated:
            result["uncertainty"] = result["uncertainty"] + [
                f"contract field not produced by this run: {f}" for f in unpopulated]

    (out_dir / "analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "provenance.json").write_text(json.dumps(prov, ensure_ascii=False, indent=2), encoding="utf-8")

    # report.md (numbers back-filled from the analysis itself)
    md = [f"# Statistical Analysis Report", "",
          f"- case_id: {result['case_id']}",
          f"- status: {status}",
          f"- rows: {dq['n_rows']} (duplicates removed: {dq['n_duplicates']}; analyzed: {dq['n_rows_after_dedup']})",
          f"- alpha: {alpha}", ""]
    if exceptions:
        md += ["## Warnings", ""]
        md += [f"- {e}" for e in exceptions]
        md += [""]
    for a in analyses:
        try:
            md += _render_analysis_md(a, alpha)
        except Exception:  # noqa: BLE001
            md += [f"## {a.get('variable', a.get('target', 'analysis'))}",
                   f"- interpretation: {a.get('interpretation', '')}", ""]
    (out_dir / "report.md").write_text("\n".join(md), encoding="utf-8")

    # optional plots
    figures = []
    chart_choice = None
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plots_dir = out_dir / "plots"
        plots_dir.mkdir(exist_ok=True)
        if group_col and group_col in cols and numeric_cols and not group_col_blocked:
            chart_choice = f"boxplot per numeric column by {group_col}"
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
                figures.append(f"plots/box_{c}.png")
        elif target_col and target_col in cols and predictors:
            chart_choice = f"scatter {predictors[0]} vs {target_col}"
            plt.figure()
            x = [try_float(v) for v in ca[predictors[0]]]
            y = [try_float(v) for v in ca[target_col]]
            plt.scatter(x, y, s=8)
            plt.xlabel(predictors[0]); plt.ylabel(target_col)
            plt.savefig(plots_dir / "scatter.png", dpi=90)
            plt.close()
            figures.append("plots/scatter.png")
    except Exception as e:  # noqa: BLE001
        result["exceptions"].append(f"plots skipped: {e}")

    # back-fill figure facts into the result (and any contract figures field)
    if figures:
        result["figures"] = figures
        result["chart_choice"] = chart_choice
        if result.get("contract_fields"):
            declared = result["contract_fields"]["declared"]
            for ff in ("figures", "chart_choice"):
                if ff in declared:
                    result["contract_fields"]["populated"] = sorted(
                        set(result["contract_fields"]["populated"]) | {ff})
                    result["contract_fields"]["unpopulated"] = [
                        f for f in result["contract_fields"]["unpopulated"] if f != ff]
                    result["uncertainty"] = [u for u in result["uncertainty"]
                                             if not u.endswith(f": {ff}")]
        (out_dir / "analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
