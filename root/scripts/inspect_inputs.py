#!/usr/bin/env python3
"""Input inspector for the cleaning Skill: detect storage/encoding faults.

The fixed cases are published table transcriptions with INJECTED storage and
encoding faults. Guessing the encoding or delimiter wastes budget and corrupts
cells. This tool inspects each input file and reports, per file:

  - encoding: utf-8 (strict decode ok) / gbk / latin-1 fallback, BOM presence;
  - mojibake_suspect: text decodes as UTF-8 but looks like UTF-8-bytes-misread-
    as-latin-1/gbk (classic double-encoding), with a repaired preview;
  - delimiter and header shape: comma/tab/semicolon sniffing, column count,
    whether the first row looks like a header;
  - content profile: row count, empty-cell count, date-like and numeric column
    hints for the cleaning plan.

Usage:
    inspect_inputs.py <file> [<file> ...] [-o inspect_report.json]

Advisory: it never modifies inputs. Stdlib only.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

try:  # Windows consoles default to GBK; never crash on CJK output
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

_DATE_RE = re.compile(r"^\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?$|^\d{1,2}/\d{1,2}/\d{4}$")
_NUM_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_with_fallback(raw: bytes):
    """Return (encoding, text). Try utf-8 strict, then gbk, then latin-1."""
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return enc, raw.decode(enc, errors="strict")
        except (UnicodeDecodeError, UnicodeEncodeError):
            continue
    return "utf-8(replace)", raw.decode("utf-8", errors="replace")


def mojibake_check(text: str):
    """Detect UTF-8 bytes misread as latin-1/gbk: the re-encode→decode round
    trip yields CJK characters where the original had none."""
    cjk_now = sum(1 for ch in text if "一" <= ch <= "鿿")
    for wrong in ("latin-1", "gbk"):
        try:
            repaired = text.encode(wrong, errors="strict").decode("utf-8", errors="strict")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        cjk_repaired = sum(1 for ch in repaired if "一" <= ch <= "鿿")
        if cjk_repaired > cjk_now:
            return {"suspect": True, "wrong_decoding": wrong,
                    "preview": repaired[:120]}
    return {"suspect": False}


def sniff_delimiter(sample: str):
    counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def inspect(path: Path):
    raw = path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    encoding, text = decode_with_fallback(raw)
    if bom:
        text = text.lstrip("﻿")
    text_n = text.replace("\r\n", "\n").replace("\r", "\n")
    moj = mojibake_check(text_n)

    delim = sniff_delimiter(text_n[:4096])
    reader = csv.reader(io.StringIO(text_n), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    n_cols = max((len(r) for r in rows), default=0)
    header_like = False
    if rows:
        first = rows[0]
        numeric_first = sum(1 for c in first if _NUM_RE.match(c.strip() or " "))
        header_like = n_cols > 0 and numeric_first == 0

    empty_cells = 0
    col_hints = {}
    if rows and n_cols:
        body = rows[1:] if header_like else rows
        for ci in range(n_cols):
            vals = [(r[ci].strip() if ci < len(r) else "") for r in body]
            non_empty = [v for v in vals if v]
            empty_cells += sum(1 for v in vals if not v)
            n_num = sum(1 for v in non_empty if _NUM_RE.match(v))
            n_date = sum(1 for v in non_empty if _DATE_RE.match(v))
            if non_empty:
                hint = []
                if n_num / len(non_empty) > 0.8:
                    hint.append("numeric")
                if n_date / len(non_empty) > 0.8:
                    hint.append("date-like")
                if hint and header_like:
                    col_hints[rows[0][ci] if ci < len(rows[0]) else f"col{ci}"] = hint

    return {"file": str(path), "size_bytes": len(raw), "sha256": sha256_file(path),
            "encoding": encoding, "bom": bom, "mojibake": moj,
            "delimiter": {"value": delim, "repr": repr(delim)},
            "rows": max(len(rows) - (1 if header_like else 0), 0),
            "columns": n_cols, "header_like": header_like,
            "empty_cells": empty_cells, "column_hints": col_hints}


def main():
    ap = argparse.ArgumentParser(description="Inspect table inputs for storage/encoding faults")
    ap.add_argument("files", nargs="+")
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    report = {"script_version": SCRIPT_VERSION, "files": []}
    for f in args.files:
        p = Path(f)
        if not p.exists():
            report["files"].append({"file": f, "error": "file not found"})
            continue
        try:
            report["files"].append(inspect(p))
        except Exception as e:  # noqa: BLE001
            report["files"].append({"file": f, "error": f"{type(e).__name__}: {e}"})
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
