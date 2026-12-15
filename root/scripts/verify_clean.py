#!/usr/bin/env python3
"""Verify that the quality report's numbers match the cleaned tables.

The rubric's core consistency requirement: 报告数字与结果表一致. This tool
re-opens the delivered artifacts and independently recomputes:

  - cleaned row counts vs quality_report.tables[].rows_after;
  - per-field issue counts vs the delivered flags.csv;
  - unit-convert counts vs change_log.jsonl;
  - every cleaned table listed in result.json exists on disk.

Usage:
    verify_clean.py --out-dir /app/output -o verify.json

Exit code 0 = consistent, 1 = at least one mismatch. Advisory: findings are
evidence, never a reason to edit the cleaned tables.
Dependencies: stdlib only.
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

try:  # Windows consoles default to GBK; never crash on CJK output
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

_FLAG_TYPES = {"missing", "not_detected", "below_lod", "true_zero", "invalid", "outlier"}


def load_json(p):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def csv_data_rows(p: Path):
    if not p.exists():
        return None
    with open(p, newline="", encoding="utf-8", errors="replace") as f:
        rows = list(csv.reader(f))
    return max(0, len(rows) - 1) if rows else 0


def verify(out_dir: Path):
    checks = []

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": str(required), "measured": str(measured),
                       "pass": bool(passed), "note": note})

    result = load_json(out_dir / "result.json")
    add("result_exists", "present", "present" if result else "missing", result is not None)
    if result is None:
        return {"script_version": SCRIPT_VERSION, "checks": checks, "all_pass": False}

    report = load_json(out_dir / "quality_report.json")
    add("quality_report_exists", "present", "present" if report else "missing",
        report is not None)

    # cleaned tables listed in result.json all exist
    missing_files = [rel for rel in (result.get("cleaned_tables") or [])
                     if not (out_dir / rel).exists()]
    add("cleaned_tables_exist", "all present", len(missing_files), not missing_files,
        ", ".join(missing_files))

    if report:
        # row counts: report vs the actual CSV
        for t in report.get("tables", []):
            tid = t.get("table")
            actual = csv_data_rows(out_dir / "cleaned" / f"{tid}.csv")
            if actual is None:
                add(f"{tid}_csv_exists", "present", "missing", False)
                continue
            add(f"{tid}_rows_match", t.get("rows_after"), actual,
                actual == t.get("rows_after"))

            # per-field issue counts: report vs flags.csv
            flags_path = out_dir / "cleaned" / f"{tid}.flags.csv"
            recomputed = Counter()
            if flags_path.exists():
                with open(flags_path, newline="", encoding="utf-8", errors="replace") as f:
                    for row in csv.DictReader(f):
                        it = (row.get("issue_type") or "").strip()
                        if it in _FLAG_TYPES:
                            recomputed[(row.get("field"), it)] += 1
            mismatches = []
            for field, issues in (t.get("field_issues") or {}).items():
                for issue, n in issues.items():
                    if issue in ("converted", "missing_rate"):
                        continue
                    got = recomputed.get((field, issue), 0)
                    if got != n:
                        mismatches.append(f"{field}/{issue}: report={n} flags={got}")
            add(f"{tid}_issue_counts_match", "report == flags.csv recount",
                len(mismatches), not mismatches, "; ".join(mismatches[:10]))

    # change_log parses and unit-convert count matches report (post-dedup)
    cl_path = out_dir / "change_log.jsonl"
    bad_lines = 0
    convert_entries = []  # (table, row_id, field)
    if cl_path.exists():
        with open(cl_path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("rule_id") == "unit-convert":
                        convert_entries.append((rec.get("table"), rec.get("row_id"),
                                                rec.get("field")))
                except json.JSONDecodeError:
                    bad_lines += 1
    add("change_log_parses", "0 bad lines", bad_lines, bad_lines == 0)
    if report:
        # the report counts conversions on kept rows only; drop log entries
        # belonging to removed duplicates before comparing
        removed_ids = set()
        for t in report.get("tables", []):
            for r in t.get("removed_duplicates") or []:
                removed_ids.add((t.get("table"), r.get("row_id")))
        convert_counts = Counter()
        for tbl, rid, field in convert_entries:
            if (tbl, rid) not in removed_ids:
                convert_counts[field] += 1
        conv_mismatch = []
        for t in report.get("tables", []):
            for field, issues in (t.get("field_issues") or {}).items():
                if "converted" in issues and convert_counts.get(field, 0) != issues["converted"]:
                    conv_mismatch.append(
                        f"{field}: report={issues['converted']} log={convert_counts.get(field, 0)}")
        add("convert_counts_match", "report == change_log recount (kept rows)",
            len(conv_mismatch), not conv_mismatch, "; ".join(conv_mismatch[:10]))

    all_pass = all(c["pass"] for c in checks)
    return {"script_version": SCRIPT_VERSION, "checks": checks, "all_pass": all_pass}


def main():
    ap = argparse.ArgumentParser(description="Verify report-table consistency")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    try:
        rep = verify(Path(args.out_dir))
    except Exception as e:  # noqa: BLE001
        rep = {"script_version": SCRIPT_VERSION,
               "checks": [{"name": "verify_crashed", "required": "no crash",
                           "measured": str(e)[:300], "pass": False, "note": ""}],
               "all_pass": False}
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["all_pass"] else 1)


if __name__ == "__main__":
    main()
