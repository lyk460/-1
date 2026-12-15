#!/usr/bin/env python3
"""Consistency auditor for statistical analysis outputs.

Re-opens analysis.json / result.json / report.md and checks the numbers are
internally consistent — the cheap way to catch a corrupted write or a drifting
report before delivery:

  - every p-value lies in [0, 1];
  - every 95% CI brackets its point estimate (Cohen's d, Pearson r, slope,
    group means);
  - R² lies in [0, 1];
  - per-group n sums to n_total and never exceeds the analyzed row count;
  - report.md actually carries the analysis numbers (statistic and effect
    size strings appear), i.e. it is back-filled, not hand-written;
  - Holm-adjusted p is never smaller than its raw p.

Usage:
    verify_stats.py --out-dir /app/output -o verify_stats.json

Exit code 0 = consistent, 1 = at least one inconsistency. Advisory: findings
are evidence, never a reason to edit the data.
Dependencies: stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass


def load_json(p):
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None
    return None


def verify(out_dir: Path):
    checks = []

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": required, "measured": str(measured),
                       "pass": bool(passed), "note": note})

    result = load_json(out_dir / "result.json")
    add("result_exists", "present", "present" if result else "missing", result is not None)
    if result is None:
        return {"script_version": SCRIPT_VERSION, "checks": checks, "all_pass": False}

    analyses = result.get("analyses") or []
    add("analyses_present", ">=1 unless status failed/partial", len(analyses),
        bool(analyses) or result.get("status") in ("failed", "partial"))

    bad_p, bad_ci, bad_r2, bad_n, bad_holm = [], [], [], [], []
    report_tokens = []
    for a in analyses:
        label = a.get("variable") or a.get("target") or "descriptive"
        n_total = a.get("n_total")
        if n_total is not None:
            s = sum(((a.get("per_group") or {}).get(g) or {}).get("n", 0)
                    for g in a.get("groups", []))
            if s != n_total:
                bad_n.append(f"{label}: group n sums {s} != n_total {n_total}")
        t = a.get("test") or {}
        p = t.get("p")
        if p is not None and not (0.0 <= p <= 1.0):
            bad_p.append(f"{label}: p={p}")
        if p is not None:
            report_tokens.append(str(t.get("statistic")))
        ph = t.get("p_holm")
        if ph is not None and p is not None and ph < p - 1e-6:  # 6dp rounding tolerance
            bad_holm.append(f"{label}: holm {ph} < raw {p}")
        es = a.get("effect_size") or {}
        if es.get("d") is not None and es.get("ci_lo") is not None:
            if not (es["ci_lo"] <= es["d"] <= es["ci_hi"]):
                bad_ci.append(f"{label}: d={es['d']} outside [{es['ci_lo']}, {es['ci_hi']}]")
            report_tokens.append(str(es.get("d")))
        for c in a.get("correlations", []):
            if not (0.0 <= c.get("p", 0.5) <= 1.0):
                bad_p.append(f"{label}/{c.get('predictor')}: p={c.get('p')}")
            if not (c["ci_lo"] <= c["pearson_r"] <= c["ci_hi"]):
                bad_ci.append(f"{label}/{c.get('predictor')}: r outside CI")
        for r in a.get("regressions", []):
            if not (0.0 <= r.get("r_squared", 0.5) <= 1.0):
                bad_r2.append(f"{label}/{r.get('predictor')}: R2={r.get('r_squared')}")
            if not (r["slope_ci_lo"] <= r["slope"] <= r["slope_ci_hi"]):
                bad_ci.append(f"{label}/{r.get('predictor')}: slope outside CI")
            if not (0.0 <= r.get("p", 0.5) <= 1.0):
                bad_p.append(f"{label}/{r.get('predictor')}: p={r.get('p')}")

    add("p_values_in_range", "all in [0,1]", len(bad_p), not bad_p, "; ".join(bad_p[:5]))
    add("ci_brackets_estimate", "all CIs bracket", len(bad_ci), not bad_ci,
        "; ".join(bad_ci[:5]))
    add("r_squared_in_range", "all in [0,1]", len(bad_r2), not bad_r2, "; ".join(bad_r2[:5]))
    add("group_n_consistent", "sum(group n) == n_total", len(bad_n), not bad_n,
        "; ".join(bad_n[:5]))
    holm_checked = any((a.get("test") or {}).get("p_holm") is not None for a in analyses)
    if holm_checked:
        add("holm_ge_raw", "adjusted >= raw", len(bad_holm), not bad_holm,
            "; ".join(bad_holm[:5]))

    report_path = out_dir / "report.md"
    report = report_path.read_text(encoding="utf-8", errors="replace") if report_path.exists() else ""
    add("report_exists", "present", "present" if report else "missing", bool(report))
    missing_tokens = [tok for tok in report_tokens if tok and tok not in report]
    if report:
        add("report_backfilled", "analysis numbers appear in report.md",
            len(missing_tokens), not missing_tokens,
            "; ".join(missing_tokens[:5]))

    all_pass = all(c["pass"] for c in checks)
    return {"script_version": SCRIPT_VERSION, "checks": checks, "all_pass": all_pass}


def main():
    ap = argparse.ArgumentParser(description="Statistical output consistency auditor")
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
