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
import sqlite3
import subprocess
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"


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
    return "\n".join(md)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Multi-step data analysis pipeline")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work-dir", default=".")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    pipeline = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    work_dir = Path(args.work_dir)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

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

    # stage 6: verify (advisory audit — reports only, never gates the pipeline)
    t0 = datetime.datetime.now(datetime.timezone.utc)
    try:
        r = run_script("verify_chain.py", ["--out-dir", str(out_dir),
                                           "-o", str(out_dir / "verify.json")], out_dir)
        v = load_json(out_dir / "verify.json")
        ran = v is not None
        checkpoint("verify", "success" if ran else "skipped",
                   extra={"returncode": r["returncode"], "output": "verify.json",
                          "all_pass": (v or {}).get("all_pass"),
                          "note": "advisory audit; does not affect overall status"},
                   error=None if ran else str((r["stderr"] or r["stdout"])[:1000]),
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())
    except Exception as e:  # noqa: BLE001
        checkpoint("verify", "skipped", error=str(e)[:1000],
                   elapsed_s=(datetime.datetime.now(datetime.timezone.utc) - t0).total_seconds())

    return _finalize(pipeline, out_dir, steps, log_lines)


def _finalize(pipeline, out_dir, steps, log_lines, fatal=None):
    case_id = pipeline.get("case_id", "")
    (out_dir / "run.log").write_text("\n".join(log_lines), encoding="utf-8")
    # Overall status is decided by the five core stages only. The verify stage
    # is an advisory audit: its findings live in verify.json / result["verify"]
    # and never flip the status or pollute exceptions.
    core = [s for s in steps if s["stage"] != "verify"]
    status = "failed" if fatal else ("success" if all(
        s["status"] in ("success", "skipped") for s in core) else "partial")
    verify = load_json(out_dir / "verify.json")
    result = {
        "case_id": case_id,
        "status": status,
        "steps": steps,
        "pipeline": {
            "script_version": SCRIPT_VERSION,
            "plan": pipeline.get("__plan__", ""),
            "command": " ".join(sys.argv),
            "python": sys.version.split()[0],
        },
        "verify": {"all_pass": verify.get("all_pass"),
                   "failed_checks": [c["name"] for c in verify.get("checks", []) if not c["pass"]]
                   } if verify else None,
        "uncertainty": [s for s in core if s["status"] == "failed"],
        "exceptions": [s.get("error") for s in core if s.get("error")],
    }
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()
