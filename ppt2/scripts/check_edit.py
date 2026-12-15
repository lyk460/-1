#!/usr/bin/env python3
"""Edit-fidelity checker: did the content edit keep numbers and units intact?

Compress / expand / change-audience / change-language edits must not alter the
numbers, units, or results quoted from the source. This script compares two
outline versions (e.g. before and after an edit) slide by slide and checks:

  - every number present in the before version still appears in the after
    version of the same slide (multiset containment) — a dropped number is a
    data loss;
  - unit tokens (%, ms, s, GB, MB, kB, Hz, eV, K, kg, m, mm, cm, mol, V, A, W,
    Pa, ppm, h, min, USD, RMB...) that appear next to numbers are preserved;
  - numbers that were ADDED are listed as notes (they must come from the
    source — review them).

Usage:
    check_edit.py --before outline_v1.json --after outline_v2.json -o edit_check.json

Exit code 0 = no number/unit lost, 1 = at least one loss (advisory: review,
fix the outline, and re-commit through deck_workspace so the fix is versioned).
Dependencies: stdlib only.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
_UNIT_RE = re.compile(
    r"(?<![A-Za-z])(%|ms|s|GB|MB|kB|KB|TB|Hz|kHz|MHz|GHz|eV|keV|K|kg|g|mg|mL|L|"
    r"mol|mmol|V|mV|A|mA|W|kW|Pa|kPa|MPa|ppm|ppb|h|min|nm|um|mm|cm|km|m)"
    r"(?![A-Za-z])")


def slide_text(s):
    parts = [s.get("title", ""), s.get("claim", "")]
    for b in s.get("bullets") or []:
        parts.append(b if isinstance(b, str) else b.get("text", ""))
    for f in s.get("figures") or []:
        parts.append(f.get("caption", ""))
        parts.append(f.get("ref", ""))
    return " ".join(p for p in parts if p)


def check_edit(before: dict, after: dict):
    checks = []
    issues = []

    sb = {s.get("id"): s for s in before.get("slides", [])}
    sa = {s.get("id"): s for s in after.get("slides", [])}

    kept = sorted(set(sb) & set(sa))
    removed = sorted(set(sb) - set(sa))
    added = sorted(set(sa) - set(sb))
    checks.append({"name": "slide_id_continuity",
                   "required": "edited slides keep their ids",
                   "measured": f"kept={len(kept)} removed={removed} added={added}",
                   "pass": True,
                   "note": "removal/addition is legitimate for compress/expand; review intent"})

    lost_numbers = []
    added_numbers = []
    lost_units = []
    for sid in kept:
        tb, ta = slide_text(sb[sid]), slide_text(sa[sid])
        nb, na = Counter(_NUM_RE.findall(tb)), Counter(_NUM_RE.findall(ta))
        for num, cnt in (nb - na).items():
            lost_numbers.append(f"{sid}: '{num}' x{cnt}")
        for num, cnt in (na - nb).items():
            added_numbers.append(f"{sid}: '{num}' x{cnt}")
        ub, ua = Counter(_UNIT_RE.findall(tb)), Counter(_UNIT_RE.findall(ta))
        for u, cnt in (ub - ua).items():
            lost_units.append(f"{sid}: '{u}' x{cnt}")

    checks.append({"name": "numbers_preserved",
                   "required": "0 numbers lost", "measured": len(lost_numbers),
                   "pass": not lost_numbers,
                   "note": "; ".join(lost_numbers[:20])})
    checks.append({"name": "units_preserved",
                   "required": "0 units lost", "measured": len(lost_units),
                   "pass": not lost_units,
                   "note": "; ".join(lost_units[:20])})
    if added_numbers:
        issues.append(f"numbers added during the edit (must come from the source): "
                      f"{'; '.join(added_numbers[:20])}")

    return {"script_version": SCRIPT_VERSION, "checks": checks,
            "all_pass": all(c["pass"] for c in checks), "issues": issues}


def main():
    ap = argparse.ArgumentParser(description="Edit-fidelity checker")
    ap.add_argument("--before", required=True, help="outline before the edit")
    ap.add_argument("--after", required=True, help="outline after the edit")
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    try:
        before = json.loads(Path(args.before).read_text(encoding="utf-8"))
        after = json.loads(Path(args.after).read_text(encoding="utf-8"))
        rep = check_edit(before, after)
    except Exception as e:  # noqa: BLE001
        rep = {"script_version": SCRIPT_VERSION, "all_pass": False,
               "checks": [{"name": "check_crashed", "required": "no crash",
                           "measured": str(e)[:300], "pass": False, "note": ""}],
               "issues": []}
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["all_pass"] else 1)


if __name__ == "__main__":
    main()
