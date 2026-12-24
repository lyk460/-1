#!/usr/bin/env python3
"""Deterministic research-data cleaning engine.

Reads a machine-readable cleaning plan (JSON), applies the declared repairs and
transforms to tabular inputs, and emits:

  cleaned/<table>.csv        cleaned values (missing -> empty; converted/rounded)
  cleaned/<table>.flags.csv  per-cell issue flags (kept rows only)
  change_log.jsonl           one JSON object per change (full audit trail)
  quality_report.json        field-level aggregated issue counts (post-dedup)
  quality_report.md          human-readable report
  provenance.json            input hashes + script version
  result.json                default output contract + case_id

Stdlib only. Deterministic (no randomness). Missing/invalid source values are
marked, never imputed. Field-level issue counts are computed on the rows that
survive deduplication, so report numbers always match the cleaned table; the
removed duplicates are listed separately.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "2.0.0"

try:  # Windows consoles default to GBK; never crash on CJK output
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

_DATE_FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
                 "%Y年%m月%d日", "%Y.%m.%d", "%Y%m%d"]


def normalize_date(raw: str, spec: dict):
    """Parse a date cell to ISO yyyy-mm-dd; keep the original in the change log.
    Returns (iso_string, True) or (raw, False) when unparseable."""
    s = raw.strip()
    fmts = spec.get("date_formats") or _DATE_FORMATS
    for f in fmts:
        try:
            return datetime.datetime.strptime(s, f).strftime("%Y-%m-%d"), True
        except ValueError:
            continue
    if spec.get("excel_serial"):
        num = parse_number(s)
        if num is not None and 20000 <= num <= 80000:
            base = datetime.datetime(1899, 12, 30)
            return (base + datetime.timedelta(days=int(num))).strftime("%Y-%m-%d"), True
    return s, False

# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def repair_mojibake(text: str, wrong_encoding: str) -> str:
    """Re-encode text decoded with the wrong encoding and decode as UTF-8."""
    try:
        return text.encode(wrong_encoding, errors="strict").decode("utf-8", errors="strict")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


# Classic signature of UTF-8 bytes misread as latin-1: a lead byte (C2/C3/E2/…)
# rendered as Ã/Â/â/Î/Ï/Ð/Ñ followed by one or more continuation bytes 0x80-0xbf.
_MOJIBAKE_RE = re.compile(r"[ÃÂâÎÏÐÑ][\x80-\xbf]+")


def repair_mojibake_sequences(text: str) -> str:
    """Repair each mojibake run in-place, leaving other characters untouched.

    Works when double-encoded runs are mixed with valid UTF-8 (e.g. Chinese),
    which a whole-text re-encode cannot handle.
    """
    def _fix(m):
        seq = m.group(0)
        try:
            return seq.encode("latin-1", errors="strict").decode("utf-8", errors="strict")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return seq
    return _MOJIBAKE_RE.sub(_fix, text)


def _cjk_stats(text: str):
    """Count CJK ideographs and their density (fraction of all characters)."""
    if not text:
        return 0, 0.0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk, cjk / len(text)


def detect_and_decode(raw_bytes: bytes):
    """Auto-detect storage encoding and repair double-encoded mojibake.

    Returns (text, encoding_used, mojibake_from). Prefers UTF-8; distinguishes
    GBK (Chinese, CJK-dense) from latin-1 (Western high bytes like µ/é/°); and
    repairs UTF-8 bytes that were misread as latin-1.
    """
    # 1. UTF-8 (strict): the common clean case.
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        if text.startswith("\ufeff"):
            text = text[1:]
        if _MOJIBAKE_RE.search(text):
            repaired = repair_mojibake_sequences(text)
            if repaired != text:
                return repaired, "utf-8", "latin-1"
        return text, "utf-8", None
    # 2. GBK only when the decoded text is plausibly Chinese: GBK is a greedy
    # DBCS that "succeeds" on almost any byte pair, so accept it only when the
    # result actually contains a meaningful density of CJK ideographs.
    try:
        gbk_text = raw_bytes.decode("gbk")
    except UnicodeDecodeError:
        gbk_text = None
    if gbk_text is not None:
        cjk, dens = _cjk_stats(gbk_text)
        if cjk >= 2 and dens >= 0.03:
            return gbk_text, "gbk", None
    # 3. latin-1 fallback (never fails), with mojibake repair when the
    # double-encoded signature is present.
    text = raw_bytes.decode("latin-1")
    if _MOJIBAKE_RE.search(text):
        repaired = repair_mojibake_sequences(text)
        if repaired != text:
            return repaired, "latin-1", "latin-1"
    return text, "latin-1", None


def normalize_key(value: str) -> str:
    """Normalize a primary-key value for dedup grouping: case/space-insensitive."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).strip().lower())


def format_number(value: float, precision):
    if precision is None:
        return repr(float(value))  # shortest round-trip representation
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.{precision}f}"


def parse_number(raw: str):
    """Return float(raw), tolerating commas used as thousands separators."""
    s = raw.strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(",", ""))
        except ValueError:
            return None


def sentinel_list(spec, key):
    v = spec.get(key) or []
    if isinstance(v, str):
        v = [v]
    return [str(x).strip().lower() for x in v if str(x).strip() != ""]


# ----------------------------------------------------------------------------
# table reading
# ----------------------------------------------------------------------------

def read_table(path: Path, tspec: dict):
    """Read a table file, returning (columns, rows) where rows are lists of str."""
    fmt = (tspec.get("format") or "csv").lower()
    encoding = tspec.get("encoding")
    mojibake_from = tspec.get("mojibake_from")

    raw_bytes = path.read_bytes()
    if encoding in (None, "auto", "") and not mojibake_from:
        text, encoding, mojibake_from = detect_and_decode(raw_bytes)
    else:
        text = raw_bytes.decode(encoding or "utf-8", errors="replace")
        if text.startswith("\ufeff"):
            text = text[1:]
        if mojibake_from:
            text = repair_mojibake(text, mojibake_from)
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    if fmt == "json":
        data = json.loads(text)
        if isinstance(data, list):
            if not data:
                return [], []
            columns = list(data[0].keys())
            rows = [[str(row.get(c, "")) for c in columns] for row in data]
            return columns, rows
        if isinstance(data, dict) and "columns" in data and "data" in data:
            columns = [str(c) for c in data["columns"]]
            rows = [[str(cell) for cell in r] for r in data["data"]]
            return columns, rows
        raise ValueError(f"unsupported JSON table shape in {path.name}")

    delimiters = {"csv": ",", "tsv": "\t", "tab": "\t", "semicolon": ";"}
    delimiter = delimiters.get(fmt)
    if delimiter is None:
        delimiter = tspec.get("delimiter", ",")

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = [row for row in reader]
    if not raw_rows:
        return [], []

    if tspec.get("header", True):
        columns = [c.strip() for c in raw_rows[0]]
        rows = raw_rows[1:]
    else:
        columns = [f"col{i}" for i in range(len(raw_rows[0]))]
        rows = raw_rows
    return columns, rows


# ----------------------------------------------------------------------------
# cell classification
# ----------------------------------------------------------------------------

def classify(raw: str, spec: dict):
    """Classify a raw cell and return a result dict."""
    s = raw.strip()
    key = s.lower()
    missing = sentinel_list(spec, "missing")
    structural_absence = sentinel_list(spec, "structural_absence") or _DEFAULT_STRUCTURAL_ABSENCE
    not_detected = sentinel_list(spec, "not_detected")
    below_lod = sentinel_list(spec, "below_lod")
    above_lod = sentinel_list(spec, "above_lod") or _DEFAULT_ABOVE_LOD
    true_zero = sentinel_list(spec, "true_zero")
    dtype = (spec.get("dtype") or "text").lower()

    if s == "" or key in missing:
        return {"cleaned": "", "status": "missing", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}
    if key in structural_absence:
        return {"cleaned": "", "status": "structural_absence", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}
    if key in not_detected:
        return {"cleaned": "", "status": "not_detected", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}
    if key in below_lod or s.startswith("<"):
        return {"cleaned": "", "status": "below_lod", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}
    if key in above_lod or s.startswith(">"):
        return {"cleaned": "", "status": "saturation", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}
    if key in true_zero:
        return {"cleaned": "0", "status": "true_zero", "numeric": 0.0,
                "converted": False, "outlier": False, "raw": raw}

    if dtype == "date":
        iso, ok = normalize_date(s, spec)
        if ok:
            # logged via the raw != cleaned path (rule_id "normalize")
            return {"cleaned": iso, "status": "valid", "numeric": None,
                    "converted": False, "outlier": False, "raw": raw}
        return {"cleaned": s, "status": "invalid", "numeric": None,
                "converted": False, "outlier": False, "raw": raw}

    if dtype in ("float", "int", "number", "numeric"):
        num = parse_number(s)
        if num is None:
            return {"cleaned": s, "status": "invalid", "numeric": None,
                    "converted": False, "outlier": False, "raw": raw}
        factor = spec.get("factor", 1.0)
        converted = factor not in (None, 1.0, 1)
        value = num * factor
        precision = spec.get("precision")
        cleaned = format_number(value, precision)
        rng = spec.get("range")
        outlier = False
        if rng and len(rng) == 2:
            lo, hi = rng[0], rng[1]
            if (lo is not None and value < lo) or (hi is not None and value > hi):
                outlier = True
        return {"cleaned": cleaned, "status": "valid", "numeric": value,
                "converted": converted, "outlier": outlier, "raw": raw}

    norm = re.sub(r"\s+", " ", s)
    return {"cleaned": norm, "status": "valid", "numeric": None,
            "converted": False, "outlier": False, "raw": raw}


# ----------------------------------------------------------------------------
# dedup
# ----------------------------------------------------------------------------

def deduplicate(columns, rows, keys, keep_mode):
    """Group rows by normalized primary key; return (kept_rows, kept_ids, removed)."""
    if not keys:
        return rows, list(range(len(rows))), []
    idx = {c: i for i, c in enumerate(columns)}
    key_idx = [idx[k] for k in keys if k in idx]
    if not key_idx:
        return rows, list(range(len(rows))), []

    groups = {}
    order = []
    for rid, row in enumerate(rows):
        key = tuple(normalize_key(row[i]) if i < len(row) else "" for i in key_idx)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(rid)

    kept_ids = []
    removed = []
    for key in order:
        rids = groups[key]
        if len(rids) == 1:
            kept_ids.append(rids[0])
            continue
        if keep_mode == "last":
            chosen = rids[-1]
        elif keep_mode == "most_complete":
            def completeness(r):
                return sum(1 for c in rows[r] if c is not None and str(c).strip() != "")
            chosen = max(rids, key=completeness)
        else:
            chosen = rids[0]
        kept_ids.append(chosen)
        for r in rids:
            if r != chosen:
                removed.append({
                    "row_id": r, "kept_row_id": chosen,
                    "key": [rows[r][i] if i < len(rows[r]) else "" for i in key_idx],
                    "group_size": len(rids),
                })
    kept_ids.sort()
    return [rows[i] for i in kept_ids], kept_ids, removed


# ----------------------------------------------------------------------------
# per-table processing
# ----------------------------------------------------------------------------

_STATUS_RULE = {
    "missing": "missing",
    "structural_absence": "structural-absence",
    "not_detected": "not-detected",
    "below_lod": "below-lod",
    "saturation": "saturation",
    "true_zero": "true-zero",
    "invalid": "invalid-value",
}

_ISSUE_STATUSES = {
    "missing", "structural_absence", "not_detected", "below_lod",
    "saturation", "true_zero", "invalid",
}

# Sensible defaults when the dictionary does not enumerate them explicitly.
_DEFAULT_STRUCTURAL_ABSENCE = ["n/a", "not applicable", "not assessed", "not measured"]
_DEFAULT_ABOVE_LOD = ["saturated", "sat", "above detection limit", "above uloq"]


def process_table(plan, tspec, work_dir: Path):
    table_id = tspec["id"]
    path = work_dir / tspec["path"]
    columns, rows = read_table(path, tspec)
    fields_spec = tspec.get("fields") or []
    field_by_name = {f.get("name"): f for f in fields_spec}

    changes = []        # full audit trail (all rows + dedup)
    row_flags = {}      # rid -> list of flag dicts (cell issues)
    row_converted = {}  # rid -> {field: count}
    out_rows = []

    for rid, row in enumerate(rows):
        out_row = []
        flags = []
        converted = {}
        for ci, raw in enumerate(row):
            colname = columns[ci] if ci < len(columns) else f"col{ci}"
            spec = field_by_name.get(colname)
            if spec is None:
                out_row.append(re.sub(r"\s+", " ", raw.strip()))
                continue
            res = classify(raw, spec)
            out_row.append(res["cleaned"])
            if res["status"] != "valid" or res["raw"].strip() != res["cleaned"]:
                changes.append({
                    "table": table_id, "row_id": rid, "field": colname,
                    "value_before": res["raw"], "value_after": res["cleaned"],
                    "rule_id": _STATUS_RULE.get(res["status"], "normalize"),
                    "reason": f"status={res['status']}",
                })
            if res["status"] in _ISSUE_STATUSES:
                flags.append({"table": table_id, "row_id": rid, "field": colname,
                              "issue_type": res["status"], "value_before": res["raw"]})
            if res["converted"]:
                changes.append({
                    "table": table_id, "row_id": rid, "field": colname,
                    "value_before": res["raw"], "value_after": res["cleaned"],
                    "rule_id": "unit-convert",
                    "reason": f"{spec.get('unit_in','')} -> {spec.get('unit_out','')} x {spec.get('factor',1)}",
                })
                converted[colname] = converted.get(colname, 0) + 1
            if res["outlier"]:
                flags.append({"table": table_id, "row_id": rid, "field": colname,
                              "issue_type": "outlier", "value_before": res["raw"]})
        out_rows.append(out_row)
        row_flags[rid] = flags
        row_converted[rid] = converted

    keep_mode = tspec.get("dedup_keep", "first")
    keys = tspec.get("primary_key") or []
    kept_rows, kept_ids, removed = deduplicate(columns, out_rows, keys, keep_mode)
    kept_set = set(kept_ids)

    # keep only flags/conversions of rows that survive dedup, so report numbers
    # match the cleaned table exactly
    final_flags = [f for rid, fl in row_flags.items() if rid in kept_set for f in fl]
    issue_counts = {}
    for f in final_flags:
        k = (f["field"], f["issue_type"])
        issue_counts[k] = issue_counts.get(k, 0) + 1
    for rid in kept_set:
        for field, n in row_converted.get(rid, {}).items():
            k = (field, "converted")
            issue_counts[k] = issue_counts.get(k, 0) + n

    for r in removed:
        changes.append({
            "table": table_id, "row_id": r["row_id"], "field": None,
            "value_before": str(r["key"]), "value_after": f"removed (kept row {r['kept_row_id']})",
            "rule_id": "dedup",
            "reason": f"duplicate primary key, group_size={r['group_size']}",
        })

    return {
        "id": table_id, "columns": columns, "rows_before": len(rows),
        "rows_after": len(kept_rows), "kept_rows": kept_rows,
        "removed_duplicates": removed,
        "changes": changes, "flags": final_flags, "issue_counts": issue_counts,
        "fields_spec": fields_spec,
    }


# ----------------------------------------------------------------------------
# outputs
# ----------------------------------------------------------------------------

def write_csv(path: Path, columns, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for r in rows:
            w.writerow(r)


def build_quality_report(results):
    tables = []
    for t in results:
        per_field = {}
        for (field, status), n in sorted(t["issue_counts"].items()):
            per_field.setdefault(field, {})
            per_field[field][status] = n
        # non-valid rate per field (rubric asks for rates, not only counts):
        # every status that is not a real measurement counts toward the rate.
        rows_after = max(t["rows_after"], 1)
        for field, issues in per_field.items():
            miss = sum(issues.get(st, 0) for st in _ISSUE_STATUSES
                       if st not in ("true_zero", "invalid"))
            if miss:
                issues["missing_rate"] = round(miss / rows_after, 4)
        tables.append({
            "table": t["id"],
            "rows_before": t["rows_before"],
            "rows_after": t["rows_after"],
            "duplicate_groups_removed": len(t["removed_duplicates"]),
            "removed_duplicates": t["removed_duplicates"],
            "field_issues": per_field,
        })
    return {"generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "tables": tables}


def build_result(plan, results, rel_paths, failures=None):
    failures = failures or []
    case_id = plan.get("case_id", "")
    status = "partial" if failures else "success"
    return {
        "case_id": case_id,
        "status": status,
        "cleaned_tables": rel_paths["cleaned"],
        "quality_report": rel_paths.get("quality_report_json"),
        "change_log": rel_paths.get("change_log"),
        "provenance": rel_paths.get("provenance"),
        "summary": {
            "tables": [
                {"table": t["id"], "rows_before": t["rows_before"],
                 "rows_after": t["rows_after"]} for t in results
            ],
            "failed_tables": [f["table"] for f in failures],
        },
        "uncertainty": failures,
        "exceptions": [f["error"] for f in failures],
    }


def main():
    ap = argparse.ArgumentParser(description="Deterministic research-data cleaning engine")
    ap.add_argument("--plan", required=True, help="path to cleaning_plan.json")
    ap.add_argument("--work-dir", default=".", help="directory containing input files")
    ap.add_argument("--out", required=True, help="output directory")
    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        _run(args, out_dir)
    except Exception as e:  # noqa: BLE001 — result.json must exist even on failure
        result = {"case_id": "", "status": "failed",
                  "exceptions": [f"{type(e).__name__}: {e}"], "uncertainty": []}
        try:
            plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
            result["case_id"] = plan.get("case_id", "")
        except Exception:  # noqa: BLE001
            pass
        (out_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)


def _run(args, out_dir: Path):
    plan_path = Path(args.plan)
    work_dir = Path(args.work_dir)
    cleaned_dir = out_dir / "cleaned"
    cleaned_dir.mkdir(parents=True, exist_ok=True)

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    results = []
    failures = []
    all_changes = []
    cleaned_rel = []

    for tspec in plan.get("tables", []):
        try:
            res = process_table(plan, tspec, work_dir)
        except Exception as e:  # noqa: BLE001 — one bad table must not kill the run
            failures.append({"table": tspec.get("id", tspec.get("path", "?")),
                             "error": f"{type(e).__name__}: {e}"})
            continue
        results.append(res)
        all_changes.extend(res["changes"])
        write_csv(cleaned_dir / f"{tspec['id']}.csv", res["columns"], res["kept_rows"])
        write_csv(cleaned_dir / f"{tspec['id']}.flags.csv",
                  ["table", "row_id", "field", "issue_type", "value_before"],
                  [[f["table"], f["row_id"], f["field"], f["issue_type"], f["value_before"]]
                   for f in res["flags"]])
        cleaned_rel.append(f"cleaned/{tspec['id']}.csv")

    change_log_path = out_dir / "change_log.jsonl"
    with open(change_log_path, "w", encoding="utf-8") as f:
        for c in all_changes:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    report = build_quality_report(results)
    report["change_count"] = len(all_changes)
    report["failed_tables"] = failures
    report_json_path = out_dir / "quality_report.json"
    report_json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = ["# Data Quality Report", ""]
    for t in report["tables"]:
        md_lines += [f"## {t['table']}", "",
                     f"- rows before: {t['rows_before']}",
                     f"- rows after: {t['rows_after']}",
                     f"- duplicate groups removed: {t['duplicate_groups_removed']}", ""]
        if t["field_issues"]:
            md_lines += ["| field | issue | count |", "|-|-|-|"]
            for field, issues in sorted(t["field_issues"].items()):
                for issue, n in sorted(issues.items()):
                    md_lines.append(f"| {field} | {issue} | {n} |")
            md_lines.append("")
    if failures:
        md_lines += ["## Failed tables", ""]
        for f_ in failures:
            md_lines.append(f"- {f_['table']}: {f_['error']}")
        md_lines.append("")
    (out_dir / "quality_report.md").write_text("\n".join(md_lines), encoding="utf-8")

    prov = {"script_version": SCRIPT_VERSION, "plan": args.plan,
            "command": " ".join(sys.argv), "python": sys.version.split()[0],
            "inputs": []}
    for tspec in plan.get("tables", []):
        p = work_dir / tspec["path"]
        prov["inputs"].append({"path": tspec["path"],
                               "sha256": sha256_file(p) if p.exists() else None})
    prov_path = out_dir / "provenance.json"
    prov_path.write_text(json.dumps(prov, ensure_ascii=False, indent=2), encoding="utf-8")

    result = build_result(plan, results, {
        "cleaned": cleaned_rel,
        "quality_report_json": "quality_report.json",
        "change_log": "change_log.jsonl",
        "provenance": "provenance.json",
    }, failures=failures)
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
