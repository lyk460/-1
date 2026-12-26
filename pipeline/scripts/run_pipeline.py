#!/usr/bin/env python3
"""Multi-step scientific data-analysis pipeline driver.

Orchestrates five stages in one environment, each consuming the previous
stage's artifacts, with checkpoints, an audit trail, and honest partial results:

  1. import     SQLite/CSV -> standardized CSV + inferred field map
  2. clean      exact-dedup, missing/outlier marking -> cleaned table + change log
  3. analyze    descriptive + inferential stats -> analysis.json
  4. visualize  publication-grade figures -> figures/ + captions
  5. report     numbers back-filled from computed JSON -> report.md

Stages 2-4 reuse the bundled, independently tested scripts clean_data.py,
analyze.py and visualize.py. Each stage writes a checkpoint JSON and a run.log
line; a failing stage records its error and does not erase earlier artifacts.

Dependencies: numpy, scipy, matplotlib (scientific-python), stdlib sqlite3/csv.
Deterministic; no randomness.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

try:
    import numpy as np
    from scipy import stats as _stats
except Exception:  # noqa: BLE001
    np = None
    _stats = None

SCRIPT_VERSION = "1.2.0"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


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


def is_numeric(vals):
    n = 0
    for v in vals:
        if str(v).strip() == "":
            continue
        n += 1
        if try_float(v) is None:
            return False
    return n > 0


# ---------------------------------------------------------------------------
# stage 1: import
# ---------------------------------------------------------------------------

def import_stage(raw_cfg, table_id, work_dir: Path):
    kind = (raw_cfg.get("kind") or "csv").lower()
    path = work_dir / raw_cfg["path"]
    if kind in ("sqlite", "db", "sqlite3"):
        conn = sqlite3.connect(str(path))
        cur = conn.cursor()
        tables = [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        table = raw_cfg.get("table")
        if table not in tables:
            table = tables[0] if tables else None
        if table is None:
            conn.close()
            raise ValueError("no usable table in SQLite database")
        rows = cur.execute(f'SELECT * FROM "{table}"').fetchall()
        cols = [d[0] for d in cur.description]
        conn.close()
        rows = [list(r) for r in rows]
        source = f"sqlite:{raw_cfg['path']}#{table}"
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
        if text.startswith("\ufeff"):
            text = text[1:]
        first = text.splitlines()[0] if text.splitlines() else ""
        delim = raw_cfg.get("delimiter") or ("," if "," in first else "\t")
        reader = csv.reader(text.splitlines(), delimiter=delim)
        data = [r for r in reader]
        if not data:
            raise ValueError("empty CSV input")
        cols = [c.strip() for c in data[0]]
        rows = data[1:]
        source = raw_cfg["path"]

    raw_dir = work_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_csv = raw_dir / f"{table_id}.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow(r)

    col_vals = {c: [r[i] if i < len(r) else "" for r in rows] for i, c in enumerate(cols)}
    field_map = [{"column": c, "inferred_type": "numeric" if is_numeric(col_vals[c]) else "text",
                  "missing_count": sum(1 for v in col_vals[c] if str(v).strip() == "")}
                 for c in cols]

    return {
        "stage": "import", "status": "success", "source": source,
        "columns": cols, "n_rows": len(rows), "standardized_csv": f"raw/{table_id}.csv",
        "field_map": field_map,
    }


# ---------------------------------------------------------------------------
# stage 2-4: sub-process steps
# ---------------------------------------------------------------------------

def run_script(name, args_list, cwd):
    scripts_dir = Path(__file__).parent
    cmd = [sys.executable, str(scripts_dir / name)] + args_list
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    return {"returncode": proc.returncode, "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-4000:]}


def build_clean_plan(pipeline, table_id, import_info):
    cols = import_info["columns"]
    field_map = {f["column"]: f for f in import_info["field_map"]}
    clean_cfg = pipeline.get("clean") or {}
    fields = []
    for c in cols:
        f = field_map.get(c, {})
        d = {"name": c, "dtype": "float" if f.get("inferred_type") == "numeric" else "text"}
        fields.append(d)
    plan = {
        "schema_version": "1.0", "case_id": pipeline.get("case_id", ""),
        "tables": [{
            "id": table_id, "path": f"raw/{table_id}.csv", "format": "csv",
            "header": True, "fields": fields,
            "primary_key": cols if clean_cfg.get("dedup", True) else [],
            "dedup_keep": "first",
        }],
    }
    return plan


def build_analysis_plan(pipeline, table_id):
    a = pipeline.get("analysis") or {}
    return {
        "schema_version": "1.0", "case_id": pipeline.get("case_id", ""),
        "data": {"kind": "csv", "path": f"cleaned/{table_id}.csv"},
        "group_col": a.get("group_col"), "target_col": a.get("target_col"),
        "predictors": list(a.get("predictors") or []),
        "numeric_cols": list(a.get("numeric_cols") or []),
        "alpha": float(a.get("alpha", 0.05)), "dedup": False,
    }


def build_viz_plan(pipeline, table_id):
    v = pipeline.get("visualization") or {}
    return {
        "schema_version": "1.0", "case_id": pipeline.get("case_id", ""),
        "data": {"kind": "csv", "path": f"cleaned/{table_id}.csv"},
        "figures": list(v.get("figures") or []),
        "export": v.get("export") or {"dpi": 300, "width_in": 3.5, "height_in": 2.6, "svg": True},
    }


# ---------------------------------------------------------------------------
# plan inference: fill analysis/visualization from the data itself
# ---------------------------------------------------------------------------

def _read_std_csv(work_dir: Path, rel):
    with open(work_dir / rel, newline="", encoding="utf-8", errors="replace") as fh:
        data = [r for r in csv.reader(fh)]
    return (data[0], data[1:]) if data else ([], [])


def _is_class_like(vals):
    """Small contiguous non-negative integers read as class labels, not
    measurements (Wine's class 1/2/3 — but not Concrete's age 3/7/28/56/90)."""
    nums = sorted({try_float(v) for v in vals
                   if str(v).strip() != "" and try_float(v) is not None})
    if not (2 <= len(nums) <= 12):
        return False
    if any(v < 0 or v != int(v) for v in nums):
        return False
    return nums[-1] - nums[0] <= len(nums)


def _variance(vals):
    xs = [try_float(v) for v in vals if try_float(v) is not None]
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    return sum((x - m) ** 2 for x in xs) / len(xs)


def infer_pipeline_config(imp, work_dir: Path, dictionary=None):
    """Infer the analysis mode and figure set from the imported data.

    Decision rules (recorded, overridable by an explicit plan or a dictionary):
      1. dictionary roles (group/target) win over data-driven guesses;
      2. a text column with 2-12 distinct values, or a class-like integer
         column, triggers group-comparison mode;
      3. otherwise with >= 2 numeric columns, regression mode targets the
         dictionary's target or the last numeric column (UCI convention);
      4. otherwise descriptive-only.
    Every inference is returned in "inference" so the resolved plan is honest.
    """
    roles = {}
    if dictionary:
        for f in dictionary.get("fields", []):
            if f.get("name") and f.get("role"):
                roles[str(f["name"])] = str(f["role"]).lower()

    headers, rows = _read_std_csv(work_dir, imp["standardized_csv"])
    ca = {c: [r[i] if i < len(r) else "" for r in rows] for i, c in enumerate(headers)}
    cols = [c for c in imp["columns"] if c in ca]

    class_cols, numeric_cols, why = [], [], {}
    for c in cols:
        role = roles.get(c)
        vals = ca[c]
        if role == "group":
            class_cols.append(c); why[c] = "dictionary role=group"; continue
        if role in ("target", "measurement", "predictor"):
            numeric_cols.append(c); why[c] = f"dictionary role={role}"; continue
        if is_numeric(vals):
            if _is_class_like(vals):
                class_cols.append(c); why[c] = "class-like integers (contiguous small values)"
            else:
                numeric_cols.append(c); why[c] = "numeric measurement"
        else:
            uniq = len({str(v).strip() for v in vals if str(v).strip()})
            if 2 <= uniq <= 12:
                class_cols.append(c); why[c] = f"text with {uniq} distinct values"
            else:
                why[c] = f"text with {uniq} distinct values (excluded from analysis)"

    figures = []
    analysis = {}
    if class_cols and numeric_cols:
        group_col = class_cols[0]
        measures = [c for c in numeric_cols if c != group_col]
        by_var = sorted(measures, key=lambda c: -_variance(ca[c]))
        analysis = {"mode": "group", "group_col": group_col, "numeric_cols": measures}
        for i, c in enumerate(by_var[:3]):
            figures.append({"id": f"fig_box_{c}", "type": "box", "x": group_col, "y": c,
                            "panel": chr(ord("A") + i), "ylabel": c,
                            "title": f"{c} by {group_col}"})
        figures.append({"id": f"fig_violin_{by_var[0]}", "type": "violin", "x": group_col,
                        "y": by_var[0], "panel": chr(ord("A") + min(3, len(by_var))),
                        "ylabel": by_var[0], "title": f"{by_var[0]} distribution by {group_col}"})
    elif len(numeric_cols) >= 2:
        declared = [c for c in numeric_cols if roles.get(c) == "target"]
        target = declared[0] if declared else numeric_cols[-1]
        predictors = [c for c in numeric_cols if c != target]
        analysis = {"mode": "regression", "target_col": target, "predictors": predictors}
        figures.append({"id": "fig_corr", "type": "heatmap",
                        "columns": [target] + predictors[:9], "panel": "A",
                        "title": "Pairwise Pearson correlations"})
        for i, p in enumerate(predictors[:2]):
            figures.append({"id": f"fig_scatter_{p}", "type": "scatter", "x": p, "y": target,
                            "panel": chr(ord("B") + i), "xlabel": p, "ylabel": target,
                            "title": f"{target} vs {p}"})
        figures.append({"id": f"fig_hist_{target}", "type": "histogram", "x": target,
                        "bins": 20, "panel": "D", "xlabel": target,
                        "title": f"{target} distribution"})
    else:
        analysis = {"mode": "descriptive", "numeric_cols": numeric_cols}

    return {"analysis": analysis, "figures": figures,
            "inference": {"mode": analysis["mode"],
                          "column_reasons": why,
                          "note": "inferred from data; an explicit plan or dictionary role overrides"}}


# ---------------------------------------------------------------------------
# case question answering: map case questions/scenario to computed evidence
# ---------------------------------------------------------------------------

_Q_KINDS = [
    ("group_diff", re.compile(r"差异|不同|区别|比较|显著|是否更|高于|低于|更大|更小|"
                              r"differ|difference|significant|between|higher|lower", re.I)),
    ("correlation", re.compile(r"相关|关联|correlat|relationship|association", re.I)),
    ("prediction", re.compile(r"预测|情景|如果|估算|预计|predict|scenario|estimate|forecast", re.I)),
    ("normality", re.compile(r"正态|normal", re.I)),
    ("quality", re.compile(r"缺失|重复|异常|离群|missing|duplicat|outlier|quality", re.I)),
    ("descriptive", re.compile(r"均值|平均|分布|多少|mean|average|distribut|median", re.I)),
]


def _classify_question(text):
    for kind, pat in _Q_KINDS:
        if pat.search(text):
            return kind
    return "descriptive"


def _match_columns(text, columns):
    """Columns whose name appears in the question text (case-insensitive)."""
    tl = text.lower()
    return [c for c in columns if c.lower() in tl]


def _read_cleaned(out_dir: Path, table_id):
    path = out_dir / "cleaned" / f"{table_id}.csv"
    if not path.exists():
        return None, None, None
    with open(path, newline="", encoding="utf-8", errors="replace") as fh:
        data = [r for r in csv.reader(fh)]
    if not data:
        return None, None, None
    headers, rows = data[0], data[1:]
    ca = {c: [r[i] if i < len(r) else "" for r in rows] for i, c in enumerate(headers)}
    return headers, rows, ca


def _pair_corr(ca, a, b):
    if np is None or _stats is None:
        return None
    xs = [try_float(v) for v in ca[a]]
    ys = [try_float(v) for v in ca[b]]
    paired = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
    if len(paired) < 3:
        return None
    xa = [x for x, _ in paired]
    ya = [y for _, y in paired]
    r, p = _stats.pearsonr(xa, ya)
    n = len(paired)
    if abs(r) < 1 and n > 3:
        z = math.atanh(r)
        zcrit = _stats.norm.ppf(0.975)
        se = 1.0 / math.sqrt(n - 3)
        lo, hi = math.tanh(z - zcrit * se), math.tanh(z + zcrit * se)
    else:
        lo = hi = r
    return {"a": a, "b": b, "pearson_r": round(float(r), 4), "p": float(p),
            "n": n, "ci_lo": round(lo, 4), "ci_hi": round(hi, 4)}


def _describe_col(ca, col):
    xs = [try_float(v) for v in ca[col]]
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    arr = np.array(xs) if np is not None else None
    return {"column": col, "n": len(xs),
            "mean": round(sum(xs) / len(xs), 4),
            "sd": round(float(arr.std(ddof=1)), 4) if arr is not None and len(xs) > 1 else None,
            "median": round(float(np.median(arr)), 4) if arr is not None else None,
            "min": round(min(xs), 4), "max": round(max(xs), 4)}


def _predict_from_model(model, values, ranges):
    """Predict y from the fitted OLS model; flag extrapolation. values may be
    partial: missing predictors are held at their observed mean (recorded)."""
    if not model:
        return None
    y = model["intercept"]
    used, held = {}, {}
    for p, b in model["coef"].items():
        if p in values:
            y += b * values[p]
            used[p] = values[p]
        elif p in ranges and ranges[p].get("mean") is not None:
            y += b * ranges[p]["mean"]
            held[p] = ranges[p]["mean"]
        else:
            return None
    extrapolated = [p for p, v in used.items()
                    if p in ranges and (v < ranges[p]["min"] or v > ranges[p]["max"])]
    return {"prediction": round(y, 4), "used_values": used,
            "held_at_mean": held, "extrapolation": extrapolated}


def _parse_numbered_values(text, columns):
    """Extract 'col = 123' / 'col 为 123' / 'col=123' assignments from text."""
    vals = {}
    for c in columns:
        m = re.search(re.escape(c) + r"\s*(?:=|为|是|:|：)\s*(-?\d+(?:\.\d+)?)", text, re.I)
        if m:
            vals[c] = float(m.group(1))
    return vals


def answer_questions(case, out_dir: Path, table_id, alpha=0.05):
    """Answer every case question from computed artifacts only. Each answer is
    'supported' with evidence locators or 'unsupported' with a reason — never
    an invented number. Returns (answers, scenario_answer or None)."""
    questions = case.get("questions") or case.get("task", {}).get("questions") or []
    norm = []
    for i, q in enumerate(questions):
        if isinstance(q, dict):
            norm.append({"id": q.get("id", f"q{i + 1}"),
                         "text": str(q.get("question", q.get("text", "")))})
        else:
            norm.append({"id": f"q{i + 1}", "text": str(q)})

    analysis = load_json(out_dir / "analysis" / "analysis.json") or {}
    quality = load_json(out_dir / "quality_report.json") or {}
    headers, rows, ca = _read_cleaned(out_dir, table_id)
    columns = headers or []
    analyses = analysis.get("analyses") or []
    group_analyses = {a.get("variable"): a for a in analyses if a.get("variable")}
    reg = next((a for a in analyses if a.get("target")), None)
    model = (reg or {}).get("model")
    ranges = {}
    if ca:
        for c in columns:
            xs = [try_float(v) for v in ca[c] if try_float(v) is not None]
            if xs:
                ranges[c] = {"min": min(xs), "max": max(xs),
                             "mean": sum(xs) / len(xs)}

    answers = []
    for q in norm:
        text = q["text"]
        kind = _classify_question(text)
        matched = _match_columns(text, columns)
        ans = {"id": q["id"], "question": text, "kind": kind, "matched_columns": matched}
        try:
            if kind == "group_diff" and matched:
                target_var = next((c for c in matched if c in group_analyses), None)
                if target_var:
                    a = group_analyses[target_var]
                    t = a.get("test", {})
                    es = a.get("effect_size") or {}
                    ans.update({"status": "supported",
                                "answer": (f"{target_var} by {a.get('group')}: {t.get('method')}, "
                                           f"statistic={t.get('statistic')}, p={t.get('p')}; "
                                           f"effect_size={json.dumps(es, ensure_ascii=False)}; "
                                           f"{a.get('interpretation', '')}"),
                                "evidence": "analysis/analysis.json"})
                else:
                    ans.update({"status": "unsupported",
                                "reason": "no group-comparison result for the mentioned columns"})
            elif kind == "correlation" and len(matched) >= 2 and ca:
                c = _pair_corr(ca, matched[0], matched[1])
                if c:
                    ans.update({"status": "supported",
                                "answer": (f"{matched[0]} vs {matched[1]}: Pearson r={c['pearson_r']} "
                                           f"(95% CI [{c['ci_lo']}, {c['ci_hi']}]), p={c['p']:.4g}, "
                                           f"n={c['n']}. Observational association, not causal."),
                                "evidence": f"cleaned/{table_id}.csv (computed on demand)"})
                else:
                    ans.update({"status": "unsupported",
                                "reason": "insufficient paired observations"})
            elif kind == "prediction":
                vals = _parse_numbered_values(text, columns)
                pred = _predict_from_model(model, vals, ranges) if model else None
                if pred:
                    cave = ["observational association, not causal"]
                    if pred["extrapolation"]:
                        cave.append("EXTRAPOLATION beyond observed range for: "
                                    + ", ".join(pred["extrapolation"]))
                    if pred["held_at_mean"]:
                        cave.append("unspecified predictors held at observed mean: "
                                    + ", ".join(pred["held_at_mean"]))
                    ans.update({"status": "supported",
                                "answer": (f"predicted {reg['target']} = {pred['prediction']} "
                                           f"from the fitted OLS model"),
                                "evidence": "analysis/analysis.json (multiple_regression)",
                                "caveats": cave})
                else:
                    ans.update({"status": "unsupported",
                                "reason": "no fitted regression model or missing predictor values"})
            elif kind == "normality" and matched and ca and _stats is not None:
                xs = [try_float(v) for v in ca[matched[0]]]
                xs = [x for x in xs if x is not None]
                if 3 <= len(xs) <= 5000:
                    w, p = _stats.shapiro(xs)
                    ans.update({"status": "supported",
                                "answer": (f"{matched[0]}: Shapiro-Wilk W={w:.4f}, p={p:.4g} "
                                           f"(n={len(xs)}); diagnostic only, not proof of normality"),
                                "evidence": f"cleaned/{table_id}.csv (computed on demand)"})
                else:
                    ans.update({"status": "unsupported",
                                "reason": f"Shapiro-Wilk requires 3..5000 observations, got {len(xs)}"})
            elif kind == "quality":
                miss = quality.get("missing_cells", quality.get("missing"))
                dq = (analysis.get("data_quality") or {})
                parts = []
                if miss is not None:
                    parts.append(f"missing cells: {miss}")
                if dq.get("n_duplicates") is not None:
                    parts.append(f"exact duplicates removed: {dq['n_duplicates']}")
                out_info = dq.get("outliers") or dq.get("outliers_iqr")
                if out_info is not None:
                    parts.append(f"outliers (IQR rule, flagged not removed): "
                                 f"{json.dumps(out_info, ensure_ascii=False)[:200]}")
                if parts:
                    ans.update({"status": "supported", "answer": "; ".join(parts),
                                "evidence": "quality_report.json + analysis/analysis.json"})
                else:
                    ans.update({"status": "unsupported",
                                "reason": "no quality metrics available"})
            elif matched and ca:
                d = _describe_col(ca, matched[0])
                if d:
                    ans.update({"status": "supported",
                                "answer": (f"{matched[0]}: n={d['n']}, mean={d['mean']}, "
                                           f"sd={d['sd']}, median={d['median']}, "
                                           f"range=[{d['min']}, {d['max']}]"),
                                "evidence": f"cleaned/{table_id}.csv (computed on demand)"})
                else:
                    ans.update({"status": "unsupported", "reason": "column has no numeric values"})
            else:
                ans.update({"status": "unsupported",
                            "reason": "question does not map to any column or computed result"})
        except Exception as e:  # noqa: BLE001
            ans.update({"status": "unsupported", "reason": f"evaluation failed: {e}"})
        answers.append(ans)

    scenario_ans = None
    scenario = case.get("scenario") or case.get("task", {}).get("scenario")
    if scenario:
        if isinstance(scenario, dict) and model:
            vals = {k: try_float(v) for k, v in scenario.items()
                    if k in ranges and try_float(v) is not None}
            pred = _predict_from_model(model, vals, ranges) if vals else None
            if pred:
                scenario_ans = {"status": "supported", "scenario": scenario,
                                "prediction": pred,
                                "caveats": ["observational association, not causal"] +
                                (["EXTRAPOLATION beyond observed range"] if pred["extrapolation"] else [])}
        if scenario_ans is None:
            scenario_ans = {"status": "unsupported",
                            "reason": "scenario could not be mapped to the fitted model"}
    return answers, scenario_ans


# ---------------------------------------------------------------------------
# stage 5: report (numbers back-filled from computed JSON)
# ---------------------------------------------------------------------------

def load_json(path: Path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def fmt_p(p):
    if p is None:
        return "n/a"
    try:
        p = float(p)
    except (TypeError, ValueError):
        return str(p)
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def _num(v, nd=4):
    try:
        return f"{float(v):.{nd}g}"
    except (TypeError, ValueError):
        return str(v)


def _render_analysis(an, pipeline):
    """One analysis block for report.md; raises on malformed input so the
    caller can fall back to the plain interpretation string."""
    md = []
    if "variable" in an and "group" in an:  # group comparison
        md += [f"### {an['variable']} by {an['group']}", ""]
        for g in an.get("groups", []):
            d = (an.get("per_group") or {}).get(g) or {}
            md += [f"- {g}: n={d.get('n')}, mean={_num(d.get('mean'))}, "
                   f"sd={_num(d.get('sd'))}."]
        t = an.get("test") or {}
        md += [f"- test: {t.get('method', 'n/a')} "
               f"(statistic={_num(t.get('statistic'))}, p={fmt_p(t.get('p'))}); "
               f"reason: {t.get('why', '')}"]
        es = an.get("effect_size") or {}
        if "d" in es and es["d"] is not None:
            md += [f"- effect size: Cohen's d={_num(es['d'])} ({es.get('label', '')}) "
                   f"95% CI [{_num(es.get('ci_lo'))}, {_num(es.get('ci_hi'))}]."]
        elif es.get("eta_squared") is not None:
            md += [f"- effect size: eta-squared={_num(es['eta_squared'])}."]
        elif es.get("epsilon_squared") is not None:
            md += [f"- effect size: epsilon-squared={_num(es['epsilon_squared'])}."]
        ph = an.get("posthoc") or {}
        if ph.get("pairs"):
            alpha = float((pipeline.get("analysis") or {}).get("alpha", 0.05))
            sig = [pp for pp in ph["pairs"]
                   if (pp.get("p_adj", pp.get("p")) is not None
                       and float(pp.get("p_adj", pp.get("p", 1))) < alpha)]
            md += [f"- post-hoc ({ph.get('method')}): {len(sig)} significant pair(s)."]
        md += [f"- interpretation: {an.get('interpretation', '')}", ""]
    elif "target" in an and "predictors" in an:  # regression
        md += [f"### {an['target']} (regression)", ""]
        for c in an.get("correlations", []):
            md += [f"- {c['predictor']}: Pearson r={_num(c['pearson_r'])} "
                   f"(95% CI [{_num(c['ci_lo'])}, {_num(c['ci_hi'])}]), p={fmt_p(c['p'])}."]
        for r in an.get("regressions", []):
            md += [f"- {r['predictor']}: slope={_num(r['slope'])} "
                   f"(95% CI [{_num(r['slope_ci_lo'])}, {_num(r['slope_ci_hi'])}]), "
                   f"R2={_num(r['r_squared'])}, p={fmt_p(r['p'])}."]
        md += [f"- interpretation: {an.get('interpretation', '')}", ""]
    else:  # descriptive + correlation
        md += [f"### Descriptive statistics", ""]
        for col, d in (an.get("descriptive") or {}).items():
            md += [f"- {col}: n={d.get('n')}, mean={_num(d.get('mean'))}, "
                   f"sd={_num(d.get('sd'))}."]
        if an.get("correlations"):
            md += ["", "Top pairwise correlations:"]
            for c in sorted(an["correlations"], key=lambda x: -abs(x["pearson_r"]))[:5]:
                md += [f"- {c['a']} x {c['b']}: r={_num(c['pearson_r'])}, p={fmt_p(c['p'])}."]
        md += [f"- interpretation: {an.get('interpretation', '')}", ""]
    return md


def build_report(pipeline, out_dir: Path, steps):
    case_id = pipeline.get("case_id", "")
    title = (pipeline.get("report") or {}).get("title", "Data Analysis Report")
    md = [f"# {title}", "", f"- case_id: {case_id}", f"- generated: {now_iso()}", ""]

    a = load_json(out_dir / "analysis" / "analysis.json")
    q = load_json(out_dir / "quality_report.json")

    # --- 1. Data quality --------------------------------------------------
    md += ["## 1. Data quality", ""]
    dq = (a or {}).get("data_quality") or {}
    if q:
        for t in q.get("tables", []):
            md += [f"- {t['table']}: rows {t['rows_before']} -> {t['rows_after']} "
                   f"({t.get('duplicate_groups_removed', 0)} duplicate groups removed)."]
    if dq.get("n_rows") is not None:
        md += [f"- rows analyzed: {dq.get('n_rows_after_dedup', dq['n_rows'])} "
               f"(duplicates removed: {dq.get('n_duplicates', 0)})."]
    missing = dq.get("missing") or {}
    outliers = dq.get("outliers") or {}
    tot_miss = sum(v for v in missing.values() if isinstance(v, int))
    tot_out = sum(v for v in outliers.values() if isinstance(v, int))
    md += [f"- missing cells: {tot_miss} (by column: "
           + ", ".join(f"{k}={v}" for k, v in missing.items() if v) + ")."]
    md += [f"- outlier rows (IQR 1.5): {tot_out} (by column: "
           + ", ".join(f"{k}={v}" for k, v in outliers.items() if v) + ")."]
    md += [""]

    # --- 2. Analysis (numbers back-filled from analysis.json) -------------
    if a:
        md += ["## 2. Analysis", ""]
        for an in a.get("analyses", []):
            try:
                md += _render_analysis(an, pipeline)
            except Exception:  # noqa: BLE001
                md += [f"### {an.get('variable') or an.get('target') or 'analysis'}",
                       f"- {an.get('interpretation', '')}", ""]

    # --- 2b. Multiple regression summary (numbers back-filled) --------------
    if a:
        for an in a.get("analyses", []):
            m = an.get("multiple_regression")
            if not m:
                continue
            md += ["## 2b. Multiple regression", ""]
            if m.get("estimable"):
                md += [f"- {m['target']} ~ {' + '.join(m['predictors'])}: "
                       f"n={m['n_complete']}, R2={_num(m.get('r_squared'))}, "
                       f"adj R2={_num(m.get('adj_r_squared'))}, "
                       f"RMSE={_num(m.get('rmse'))}, "
                       f"F={_num(m.get('f_statistic'))} (p={fmt_p(m.get('f_p'))})."]
                for c in m.get("coefficients", []):
                    md += [f"- {c['term']}: coef={_num(c['coef'])} "
                           f"(95% CI [{_num(c['ci_lo'])}, {_num(c['ci_hi'])}]), "
                           f"p={fmt_p(c.get('p'))}"
                           + (f", beta_std={_num(c['beta_std'])}" if c.get("beta_std") is not None else "")
                           + "."]
                hi_vif = [v for v in m.get("vif", []) if isinstance(v.get("vif"), (int, float)) and v["vif"] > 10]
                if hi_vif:
                    md += [f"- multicollinearity warning: "
                           + ", ".join(f"{v['predictor']} VIF={v['vif']}" for v in hi_vif) + "."]
            else:
                md += [f"- NOT ESTIMABLE: {m.get('reason', '')} (descriptive results kept)."]
            md += [""]

    # --- 3. Figures -------------------------------------------------------
    v = load_json(out_dir / "viz" / "result.json")
    if v:
        md += ["## 3. Figures", ""]
        for f in v.get("figures", []):
            cap = f.get("caption") or ""
            files = ", ".join(f.get("files", {}).values())
            md += [f"- **{f.get('id', '')}** ({f.get('type', '')}): {cap}", f"  - files: {files}"]
        md += [""]

    md += ["## 4. Steps", ""]
    for s in steps:
        md += [f"- {s['stage']}: {s['status']} ({s.get('elapsed_s', '?')}s)"]
        if s.get("error"):
            md += [f"  - error: {s['error']}"]
    md += [""]

    # --- 5. Case questions & answers (evidence-backed, unsupported named) ----
    qa = load_json(out_dir / "answers.json")
    if qa and qa.get("answers"):
        md += ["## 5. Questions & answers", ""]
        for ans in qa["answers"]:
            head = f"- **{ans.get('id')}** ({ans.get('status')}): {ans.get('question')}"
            md += [head]
            if ans.get("status") == "supported":
                md += [f"  - answer: {ans.get('answer')}",
                       f"  - evidence: {ans.get('evidence')}"]
                for cav in ans.get("caveats", []):
                    md += [f"  - caveat: {cav}"]
            else:
                md += [f"  - reason: {ans.get('reason')}"]
        sc = qa.get("scenario")
        if sc:
            md += ["", f"- **scenario** ({sc.get('status')}): "
                   + (f"prediction={sc.get('prediction')}" if sc.get("status") == "supported"
                      else f"reason: {sc.get('reason')}")]
        md += [""]

    # --- 6. Items for human confirmation ------------------------------------
    confirm = []
    if pipeline.get("__design_origin__") == "auto":
        confirm.append("the analysis design (group/target/figures) was INFERRED from the data; "
                       "verify pipeline_plan.resolved.json before trusting the numbers")
    infer_step = next((s for s in steps if s["stage"] == "infer"), None)
    if infer_step and infer_step.get("mode"):
        confirm.append(f"inferred analysis mode: {infer_step['mode']} "
                       f"(per-column reasons in pipeline_plan.resolved.json)")
    for s in steps:
        if s.get("group_cardinality_warning"):
            confirm.append(s["group_cardinality_warning"])
    if confirm:
        md += ["## 6. Items for human confirmation", ""]
        for c in confirm:
            md += [f"- {c}"]
        md += [""]
    return "\n".join(md)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Multi-step data analysis pipeline")
    ap.add_argument("--plan", default="",
                    help="pipeline_plan.json; optional when --data is given")
    ap.add_argument("--data", default="",
                    help="raw data path (csv/tsv/db/sqlite) relative to --work-dir; "
                         "builds the whole plan by inference when --plan is absent")
    ap.add_argument("--dictionary", default="",
                    help="optional field-role dictionary JSON (fields with name/role); "
                         "roles override data-driven inference")
    ap.add_argument("--case", default="",
                    help="case.json path (default: /input/case.json then "
                         "<work-dir>/input/case.json); supplies case_id, questions, "
                         "scenario and the output_contract")
    ap.add_argument("--work-dir", default=".")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    if args.plan:
        pipeline = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    elif args.data:
        ext = Path(args.data).suffix.lower()
        kind = "sqlite" if ext in (".db", ".sqlite", ".sqlite3") else "csv"
        pipeline = {"schema_version": "1.0", "case_id": "",
                    "raw": {"kind": kind, "path": args.data}}
    else:
        ap.error("either --plan or --data is required")
    if args.dictionary:
        pipeline["dictionary"] = args.dictionary
    work_dir = Path(args.work_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # case.json supplies case_id, questions, scenario and the output_contract
    case = {}
    case_path = (Path(args.case) if args.case else
                 next((p for p in [Path("/input/case.json"), work_dir / "input" / "case.json"]
                       if p.exists()), None))
    if case_path and Path(case_path).exists():
        try:
            case = json.loads(Path(case_path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            case = {}
    if case.get("case_id") and not pipeline.get("case_id"):
        pipeline["case_id"] = case["case_id"]
    if case:
        pipeline["__contract__"] = case.get("output_contract") or {}

    case_id = pipeline.get("case_id", "")
    table_id = pipeline.get("table_id", "data")
    steps = []
    log_lines = []

    def checkpoint(stage, status, extra=None, error=None, elapsed_s=None):
        rec = {"stage": stage, "status": status, "case_id": case_id,
               "at": now_iso(), "elapsed_s": elapsed_s}
        if extra:
            rec.update(extra)
        if error:
            rec["error"] = str(error)
        steps.append(rec)
        log_lines.append(json.dumps(rec, ensure_ascii=False))

    # stage 1: import
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        imp = import_stage(pipeline.get("raw") or {}, table_id, work_dir)
        checkpoint("import", "success", extra=imp,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("import", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
        return _finalize(pipeline, out_dir, steps, log_lines, fatal=e)

    # stage 1.5: infer missing analysis/visualization sections from the data.
    # The dictionary (if any) wins; an explicit plan section wins over inference;
    # every inferred choice is recorded in the resolved plan.
    try:
        a_cfg = pipeline.get("analysis") or {}
        v_cfg = pipeline.get("visualization") or {}
        a_missing = not (a_cfg.get("group_col") or a_cfg.get("target_col")
                         or a_cfg.get("numeric_cols"))
        need_infer = a_missing or not v_cfg.get("figures")
        if need_infer:
            dictionary = None
            if pipeline.get("dictionary"):
                dpath = Path(pipeline["dictionary"])
                if not dpath.is_absolute():
                    dpath = work_dir / dpath
                if dpath.exists():
                    dictionary = json.loads(dpath.read_text(encoding="utf-8"))
            inf = infer_pipeline_config(imp, work_dir, dictionary)
            pipeline.setdefault("analysis", {})
            pipeline.setdefault("visualization", {})
            for k, v in inf["analysis"].items():
                if k != "mode":
                    pipeline["analysis"].setdefault(k, v)
            if not pipeline["visualization"].get("figures"):
                pipeline["visualization"]["figures"] = inf["figures"]
            (work_dir / "pipeline_plan.resolved.json").write_text(
                json.dumps(pipeline, ensure_ascii=False, indent=2), encoding="utf-8")
            pipeline["__design_origin__"] = "auto" if a_missing else "explicit"
            checkpoint("infer", "success", extra=inf["inference"])
        else:
            pipeline["__design_origin__"] = "explicit"
            checkpoint("infer", "skipped",
                       extra={"reason": "analysis and figures declared in plan"})
    except Exception as e:  # noqa: BLE001
        checkpoint("infer", "failed", error=e)
        # inference failure must not kill the chain: stages validate their own config

    # stage 2: clean
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        clean_plan = build_clean_plan(pipeline, table_id, imp)
        (work_dir / "cleaning_plan.json").write_text(
            json.dumps(clean_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        r = run_script("clean_data.py",
                       ["--plan", str(work_dir / "cleaning_plan.json"),
                        "--work-dir", str(work_dir), "--out", str(out_dir)], work_dir)
        ok = r["returncode"] == 0
        checkpoint("clean", "success" if ok else "failed",
                   extra={"returncode": r["returncode"]},
                   error=None if ok else r["stderr"],
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("clean", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    # stage 3: analyze (only if cleaned table exists)
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        cleaned = out_dir / "cleaned" / f"{table_id}.csv"
        if not cleaned.exists():
            raise FileNotFoundError(f"cleaned table missing: {cleaned}")
        # validate referenced columns against the imported schema
        a_cfg = pipeline.get("analysis") or {}
        cols_set = set(imp["columns"])
        missing_refs = []
        if a_cfg.get("group_col") and a_cfg["group_col"] not in cols_set:
            missing_refs.append(f"group_col={a_cfg['group_col']}")
        if a_cfg.get("target_col") and a_cfg["target_col"] not in cols_set:
            missing_refs.append(f"target_col={a_cfg['target_col']}")
        for p in a_cfg.get("predictors") or []:
            if p not in cols_set:
                missing_refs.append(f"predictor={p}")
        if missing_refs:
            raise ValueError("referenced column(s) not in imported data: " + ", ".join(missing_refs))
        # sanity: a declared group column should be low-cardinality categorical
        group_warn = None
        try:
            if a_cfg.get("group_col") and a_cfg["group_col"] in cols_set:
                gc = a_cfg["group_col"]
                col_idx = imp["columns"].index(gc)
                distinct = set()
                raw_csv = work_dir / imp["standardized_csv"]
                if raw_csv.exists():
                    with open(raw_csv, newline="", encoding="utf-8", errors="replace") as fh:
                        for row in csv.reader(fh):
                            if len(row) > col_idx:
                                distinct.add(row[col_idx])
                if len(distinct) > 20:
                    group_warn = (f"group_col '{gc}' has {len(distinct)} distinct values; "
                                  "confirm it is a categorical factor, not a measurement")
        except Exception:  # noqa: BLE001
            group_warn = None
        aplan = build_analysis_plan(pipeline, table_id)
        (work_dir / "analysis_plan.json").write_text(
            json.dumps(aplan, ensure_ascii=False, indent=2), encoding="utf-8")
        r = run_script("analyze.py",
                       ["--plan", str(work_dir / "analysis_plan.json"),
                        "--work-dir", str(out_dir), "--out", str(out_dir / "analysis")], work_dir)
        ok = r["returncode"] == 0
        checkpoint("analyze", "success" if ok else "failed",
                   extra={"returncode": r["returncode"],
                          "group_cardinality_warning": group_warn},
                   error=None if ok else r["stderr"],
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("analyze", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    # stage 3.5: answer the case's questions/scenario from computed artifacts
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        if case and (case.get("questions") or case.get("scenario")
                     or (case.get("task") or {}).get("questions")
                     or (case.get("task") or {}).get("scenario")):
            alpha = float((pipeline.get("analysis") or {}).get("alpha", 0.05))
            answers, scenario_ans = answer_questions(case, out_dir, table_id, alpha)
            n_sup = sum(1 for a in answers if a.get("status") == "supported")
            qa = {"case_id": case_id, "alpha": alpha,
                  "n_questions": len(answers), "n_supported": n_sup,
                  "answers": answers, "scenario": scenario_ans}
            (out_dir / "answers.json").write_text(
                json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
            checkpoint("qa", "success",
                       extra={"n_questions": len(answers), "n_supported": n_sup},
                       elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
        else:
            checkpoint("qa", "skipped",
                       extra={"reason": "case carries no questions/scenario"},
                       elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("qa", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    # stage 4: visualize
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        vplan = build_viz_plan(pipeline, table_id)
        if vplan["figures"]:
            (work_dir / "visualization_plan.json").write_text(
                json.dumps(vplan, ensure_ascii=False, indent=2), encoding="utf-8")
            r = run_script("visualize.py",
                           ["--plan", str(work_dir / "visualization_plan.json"),
                            "--work-dir", str(out_dir), "--out", str(out_dir / "viz")], work_dir)
            ok = r["returncode"] == 0
            checkpoint("visualize", "success" if ok else "failed",
                       extra={"returncode": r["returncode"]},
                       error=None if ok else r["stderr"],
                       elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
        else:
            checkpoint("visualize", "skipped", extra={"reason": "no figures in plan"},
                       elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("visualize", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    # stage 5: report
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        report_md = build_report(pipeline, out_dir, steps)
        (out_dir / "report.md").write_text(report_md, encoding="utf-8")
        checkpoint("report", "success", extra={"output": "report.md"},
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("report", "failed", error=e,
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    # No separate audit stage runs: each stage already writes its own evidence
    # (change log, quality report, analysis JSON, hashes, run.log). A redundant
    # cross-check script adds a failure point without new evidence.
    return _finalize(pipeline, out_dir, steps, log_lines)


def _contract_fields(contract):
    """Required result.json field names from the case's output_contract."""
    if not isinstance(contract, dict):
        return []
    for key in ("result_json_fields", "required_fields", "fields"):
        v = contract.get(key)
        if isinstance(v, list):
            return [str(x.get("name", x)) if isinstance(x, dict) else str(x) for x in v]
        if isinstance(v, dict):
            return [str(k) for k in v]
    return []


def _known_outputs(out_dir: Path, table_id):
    """Keyword -> actual artifact value produced this run."""
    figures = []
    vdir = out_dir / "viz" / "figures"
    if vdir.exists():
        figures = sorted(f"viz/figures/{p.name}" for p in vdir.iterdir() if p.suffix == ".png")
    return {
        "status": None,  # filled from result
        "case": None,
        "report": "report.md" if (out_dir / "report.md").exists() else None,
        "figure": figures or None,
        "plot": figures or None,
        "clean": f"cleaned/{table_id}.csv" if (out_dir / "cleaned" / f"{table_id}.csv").exists() else None,
        "statistic": "analysis/analysis.json" if (out_dir / "analysis" / "analysis.json").exists() else None,
        "analysis": "analysis/analysis.json" if (out_dir / "analysis" / "analysis.json").exists() else None,
        "quality": "quality_report.json" if (out_dir / "quality_report.json").exists() else None,
        "answer": "answers.json" if (out_dir / "answers.json").exists() else None,
        "log": "run.log",
        "steps": "__steps__",
        "uncertainty": "__uncertainty__",
        "exception": "__exceptions__",
    }


def _finalize(pipeline, out_dir, steps, log_lines, fatal=None):
    case_id = pipeline.get("case_id", "")
    (out_dir / "run.log").write_text("\n".join(log_lines), encoding="utf-8")
    # Overall status is decided by the core stages only; qa/infer are auxiliary.
    core = [s for s in steps if s["stage"] in ("import", "clean", "analyze", "visualize", "report")]
    status = "failed" if fatal else ("success" if all(
        s["status"] in ("success", "skipped") for s in core) else "partial")
    qa = load_json(out_dir / "answers.json")
    result = {
        "case_id": case_id,
        "status": status,
        "design_origin": pipeline.get("__design_origin__", "explicit"),
        "steps": steps,
        "pipeline": {
            "script_version": SCRIPT_VERSION,
            "plan": pipeline.get("__plan__", ""),
            "command": " ".join(sys.argv),
            "python": sys.version.split()[0],
        },
        "uncertainty": [s for s in core if s["status"] == "failed"],
        "exceptions": [s.get("error") for s in steps if s.get("error")],
    }
    if qa:
        result["questions"] = qa.get("answers", [])
        if qa.get("scenario") is not None:
            result["scenario"] = qa["scenario"]
    # output_contract compliance: fill every required field with a REAL value
    # from this run; list whatever could not be filled instead of inventing one.
    contract = pipeline.get("__contract__") or {}
    fields = _contract_fields(contract)
    if fields:
        known = _known_outputs(out_dir, pipeline.get("table_id", "data"))
        unfilled = []
        for f in fields:
            if f in result and result[f] not in (None, "", [], {}):
                continue
            norm = re.sub(r"[^a-z0-9]", "", f.lower())
            value = None
            for kw, v in known.items():
                if kw in norm and v is not None:
                    value = result.get("steps") if v == "__steps__" else \
                            result.get("uncertainty") if v == "__uncertainty__" else \
                            result.get("exceptions") if v == "__exceptions__" else \
                            (status if kw == "status" else case_id if kw == "case" else v)
                    break
            if value is not None:
                result[f] = value
            else:
                unfilled.append(f)
        result["contract_compliance"] = {
            "required_fields": fields,
            "required_fields_unpopulated": unfilled,
            "note": "unpopulated fields are listed, never fabricated",
        }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()
