#!/usr/bin/env python3
"""Redraw a chart from the source data for a slide figure.

`mode: redraw` in the outline means: the underlying numbers are available and
the figure is re-rendered to match the deck (font, size, dpi) instead of
pasting a bitmap. Never redraw without the data — set `mode: cite` and insert
the original image instead.

Usage:
    redraw_figure.py --data series.csv --chart bar --x group --y value \
        --title "Accuracy by group" --ylabel "value" --out fig.png \
        [--font "DejaVu Sans"] [--width 6.5] [--height 3.6] [--dpi 300]

`--y` accepts a comma-separated list for grouped bars / multiple lines.
Prints a JSON summary; exit 1 with a named error when the data or columns are
unusable. Dependencies: matplotlib (+ its numpy).
"""
import argparse
import csv
import json
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"


def fail(msg):
    print(json.dumps({"script_version": SCRIPT_VERSION, "status": "failed",
                      "error": msg}, ensure_ascii=False))
    sys.exit(1)


def load_columns(path):
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        fail(f"data file not found: {path}")
    if not rows:
        fail(f"data file is empty: {path}")
    return rows


def numeric(rows, col):
    vals = []
    for r in rows:
        raw = (r.get(col) or "").strip()
        try:
            vals.append(float(raw))
        except ValueError:
            fail(f"column '{col}' has a non-numeric value: {raw!r} "
                 "(use a numeric column for --y, or fix the data)")
    return vals


def main():
    ap = argparse.ArgumentParser(description="Redraw a chart from source data")
    ap.add_argument("--data", required=True)
    ap.add_argument("--chart", choices=["bar", "line"], required=True)
    ap.add_argument("--x", required=True)
    ap.add_argument("--y", required=True, help="comma-separated numeric columns")
    ap.add_argument("--title", default="")
    ap.add_argument("--xlabel", default="")
    ap.add_argument("--ylabel", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--font", default=None)
    ap.add_argument("--width", type=float, default=6.5)
    ap.add_argument("--height", type=float, default=3.6)
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        fail("matplotlib is not installed: pip install matplotlib")

    rows = load_columns(args.data)
    cols = set(rows[0].keys())
    if args.x not in cols:
        fail(f"--x column '{args.x}' not in data columns: {sorted(cols)}")
    ys = [c.strip() for c in args.y.split(",") if c.strip()]
    for c in ys:
        if c not in cols:
            fail(f"--y column '{c}' not in data columns: {sorted(cols)}")

    if args.font:
        matplotlib.rcParams["font.family"] = args.font
    matplotlib.rcParams["pdf.fonttype"] = 42

    x_raw = [ (r.get(args.x) or "").strip() for r in rows ]
    try:
        x_num = [float(v) for v in x_raw]
        x_is_num = True
    except ValueError:
        x_is_num = False

    fig, ax = plt.subplots(figsize=(args.width, args.height))
    if args.chart == "bar":
        import numpy as np
        cats = x_raw if not x_is_num else x_num
        pos = np.arange(len(rows))
        n = len(ys)
        w = 0.8 / max(n, 1)
        for i, c in enumerate(ys):
            ax.bar(pos + (i - (n - 1) / 2) * w, numeric(rows, c), width=w, label=c)
        ax.set_xticks(pos)
        ax.set_xticklabels([str(c) for c in cats],
                           rotation=30 if len(set(x_raw)) > 8 else 0,
                           ha="right" if len(set(x_raw)) > 8 else "center")
        if n > 1:
            ax.legend(fontsize="small")
    else:
        x_vals = x_num if x_is_num else list(range(len(rows)))
        for c in ys:
            ax.plot(x_vals, numeric(rows, c), marker="o", label=c if len(ys) > 1 else None)
        if not x_is_num:
            ax.set_xticks(x_vals)
            ax.set_xticklabels(x_raw, rotation=30 if len(set(x_raw)) > 8 else 0,
                               ha="right" if len(set(x_raw)) > 8 else "center")
        if len(ys) > 1:
            ax.legend(fontsize="small")

    if args.title:
        ax.set_title(args.title)
    if args.xlabel:
        ax.set_xlabel(args.xlabel)
    if args.ylabel:
        ax.set_ylabel(args.ylabel)
    ax.grid(alpha=0.3, linewidth=0.5)
    fig.tight_layout()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=args.dpi)
    print(json.dumps({"script_version": SCRIPT_VERSION, "status": "success",
                      "file": str(out), "chart": args.chart, "x": args.x,
                      "y": ys, "n_rows": len(rows), "dpi": args.dpi,
                      "size_in": [args.width, args.height],
                      "font": args.font or "default"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
