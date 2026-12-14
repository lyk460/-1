#!/usr/bin/env python3
"""Chain auditor for the multi-step analysis pipeline.

Re-opens the finished outputs and verifies the hand-offs that make the chain
reproducible and its numbers trustworthy, without re-running any analysis:

  - the cleaned table exists and its row count equals the quality report;
  - the analysis JSON exists and its post-dedup row count matches the cleaned
    table (clean -> analyze hand-off);
  - every figure file declared in viz/result.json exists on disk;
  - report.md exists, carries the case_id, and is back-filled from the analysis
    (group names + test method / regression slope + R2 present);
  - result.json exists with case_id and a status.

Usage:
    verify_chain.py --out-dir /app/output -o /app/output/verify.json

Exit code 0 = all checks pass, 1 = at least one check fails.
Dependencies: stdlib only.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


def load_json(p):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def csv_rows(p):
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8", errors="replace") as f:
        rows = list(csv.reader(f))
    return max(0, len(rows) - 1) if rows else 0


def verify(out_dir: Path):
    checks = []

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": required, "measured": str(measured),
                       "pass": bool(passed), "note": note})

    q = load_json(out_dir / "quality_report.json")
    add("quality_report_exists", "present", "present" if q else "missing", q is not None)

    a = load_json(out_dir / "analysis" / "analysis.json")
    add("analysis_exists", "present", "present" if a else "missing", a is not None)

    # find the cleaned table (first table id in quality report, else scan)
    cleaned_rows = None
    cleaned_path = None
    tables = (q or {}).get("tables") or []
    try:
        if tables and tables[0].get("table"):
            cleaned_path = out_dir / "cleaned" / f"{tables[0]['table']}.csv"
            cleaned_rows = csv_rows(cleaned_path)
    except Exception:  # noqa: BLE001
        cleaned_rows = None
    add("cleaned_table_exists", "present", "present" if cleaned_rows is not None else "missing",
        cleaned_rows is not None)

    if tables and cleaned_rows is not None:
        expected = tables[0].get("rows_after")
        add("cleaned_rows_match_quality", str(expected), cleaned_rows,
            expected == cleaned_rows)

    dq = (a or {}).get("data_quality") or {}
    if cleaned_rows is not None and dq.get("n_rows_after_dedup") is not None:
        add("cleaned_rows_match_analysis", str(dq["n_rows_after_dedup"]), cleaned_rows,
            cleaned_rows == dq["n_rows_after_dedup"])

    add("analyses_non_empty", ">=1", len((a or {}).get("analyses", [])),
        bool(a) and len(a.get("analyses", [])) >= 1)

    v = load_json(out_dir / "viz" / "result.json")
    figs = (v or {}).get("figures", [])
    missing_files = []
    for f in figs:
        for rel in f.get("files", {}).values():
            if rel and not (out_dir / "viz" / rel).exists():
                missing_files.append(rel)
    add("figure_files_exist", "all present", len(missing_files), not missing_files,
        ", ".join(missing_files) if missing_files else f"{len(figs)} figure(s) checked")

    report_path = out_dir / "report.md"
    report = report_path.read_text(encoding="utf-8", errors="replace") if report_path.exists() else ""
    case_id = (a or {}).get("case_id", "")
    add("report_exists", "present", "present" if report else "missing", bool(report))
    add("report_has_case_id", case_id, "present" if case_id and case_id in report else "missing",
        bool(case_id and case_id in report))

    # report back-fill: expect the analysis identifiers/numbers to appear
    expected_tokens = []
    for an in (a or {}).get("analyses", []):
        if "variable" in an and "group" in an:
            expected_tokens += [str(g) for g in an.get("groups", [])]
            expected_tokens.append(str((an.get("test") or {}).get("method", "")))
        elif "target" in an and "predictors" in an:
            expected_tokens.append("slope=")
            expected_tokens.append("R2=")
            expected_tokens += [str(p) for p in an.get("predictors", [])]
    missing_tokens = [t for t in expected_tokens if t and t not in report]
    add("report_backfilled", "expected tokens present", len(missing_tokens),
        not missing_tokens, ", ".join(missing_tokens) if missing_tokens else "")

    res = load_json(out_dir / "result.json")
    add("result_exists", "present", "present" if res else "missing", res is not None)
    add("result_has_case_id_status", "case_id + status",
        f"{res.get('case_id')}/{res.get('status')}" if res else "missing",
        bool(res and res.get("case_id") and res.get("status")))

    all_pass = all(c["pass"] for c in checks)
    return {"script_version": SCRIPT_VERSION, "out_dir": str(out_dir),
            "checks": checks, "all_pass": all_pass}


def main():
    ap = argparse.ArgumentParser(description="Chain auditor")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("-o", "--out", default="verify.json")
    args = ap.parse_args()
    try:
        rep = verify(Path(args.out_dir))
    except Exception as e:  # noqa: BLE001
        rep = {"script_version": SCRIPT_VERSION, "out_dir": str(args.out_dir),
               "checks": [{"name": "audit_crashed", "required": "no crash",
                           "measured": str(e)[:300], "pass": False, "note": ""}],
               "all_pass": False}
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["all_pass"] else 1)


if __name__ == "__main__":
    main()
