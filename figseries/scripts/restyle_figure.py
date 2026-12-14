#!/usr/bin/env python3
"""Deterministic in-place SVG restyler for a figure series.

Instead of asking the image model to redraw (which risks changing counts,
positions or orientation), this tool edits the EXISTING SVG in place:

  - recolors fill/stroke attributes via an explicit old->new color map;
  - normalizes font-family and font-size to the style config;
  - normalizes stroke-width to the nearest allowed width;
  - leaves every element, its position, count and text unchanged (byte-level
    structure preservation is the point).

The color map is authored from the case's style rules (the agent reads the case
and decides which old color becomes which new color); the tool applies it
mechanically and verifiably.

Usage:
    restyle_figure.py --restyle in.svg --color-map cmap.json \
        --style-config cfg.json -o out.svg --report rep.json

Dependencies: stdlib only. Deterministic.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_ATTR_RE = re.compile(r'\b(fill|stroke)\s*=\s*"([^"]*)"')
_STYLE_RE = re.compile(r'\b(fill|stroke)\s*:\s*([^;"]+)')
_FONT_FAMILY_RE = re.compile(r'\bfont-family\s*=\s*"([^"]*)"')
_FONT_SIZE_RE = re.compile(r'\bfont-size\s*=\s*"([^"]*)"')
_SW_RE = re.compile(r'\bstroke-width\s*=\s*"([^"]*)"')
_NODE_RE = re.compile(r'<[a-zA-Z][^>]*>')
_HEX = re.compile(r'#?[0-9a-fA-F]{3,8}')


def normalize_color(c):
    if c is None:
        return None
    c = c.strip()
    if not c or c.lower() in ("none", "transparent"):
        return None
    if c.startswith("url("):  # paint server reference, not a color
        return None
    c = c.lower()
    if c.startswith("rgb"):
        return c
    if not c.startswith("#"):
        return c
    if len(c) == 4:
        return "#" + "".join(ch * 2 for ch in c[1:])
    if len(c) in (7, 9):
        return c
    return c


def num(v):
    m = re.match(r"([0-9]*\.?[0-9]+)", str(v).strip())
    return float(m.group(1)) if m else None


def nearest(value, allowed):
    if not allowed:
        return None
    try:
        return min(allowed, key=lambda a: abs(float(a) - float(value)))
    except (TypeError, ValueError):
        return None


def restyle(in_path, color_map, style_config, out_path):
    src = Path(in_path).read_text(encoding="utf-8")
    nodes_before = len(_NODE_RE.findall(src))

    cmap = {normalize_color(k): normalize_color(v) for k, v in color_map.items()
            if normalize_color(k) and normalize_color(v)}

    def map_color(c):
        n = normalize_color(c)
        return cmap.get(n, n)  # keep original if not mapped

    recolored = 0
    unmapped = set()

    def repl_attr(m):
        nonlocal recolored, unmapped
        attr, val = m.group(1), m.group(2)
        n = normalize_color(val)
        if n is None:
            return m.group(0)
        if n in cmap:
            recolored += 1
            return f'{attr}="{cmap[n]}"'
        unmapped.add(val)
        return m.group(0)

    def repl_style(m):
        nonlocal recolored, unmapped
        prop, val = m.group(1), m.group(2)
        n = normalize_color(val)
        if n is None:
            return m.group(0)
        if n in cmap:
            recolored += 1
            return f"{prop}:{cmap[n]}"
        unmapped.add(val)
        return m.group(0)

    out = _ATTR_RE.sub(repl_attr, src)
    out = _STYLE_RE.sub(repl_style, out)

    # font normalization
    fonts = [f for f in style_config.get("fonts", []) if not str(f).startswith("font-size:")]
    sizes = [num(f.split(":", 1)[1]) for f in style_config.get("fonts", [])
             if str(f).startswith("font-size:")]
    sizes = [s for s in sizes if s is not None]
    widths = [w for w in style_config.get("stroke_widths", [])]
    fonts_norm = 0
    sizes_norm = 0
    widths_norm = 0

    if fonts:
        target_font = fonts[0]
        def repl_ff(m):
            nonlocal fonts_norm
            fonts_norm += 1
            return f'font-family="{target_font}"'
        out = _FONT_FAMILY_RE.sub(repl_ff, out)
    if sizes:
        def repl_fs(m):
            nonlocal sizes_norm
            v = num(m.group(1))
            if v is None:
                return m.group(0)
            nv = nearest(v, sizes)
            sizes_norm += 1
            return f'font-size="{nv:g}"'
        out = _FONT_SIZE_RE.sub(repl_fs, out)
    if widths:
        def repl_sw(m):
            nonlocal widths_norm
            v = num(m.group(1))
            if v is None:
                return m.group(0)
            nv = nearest(v, widths)
            widths_norm += 1
            return f'stroke-width="{nv:g}"'
        out = _SW_RE.sub(repl_sw, out)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(out, encoding="utf-8")

    nodes_after = len(_NODE_RE.findall(out))
    report = {
        "script_version": SCRIPT_VERSION,
        "input": str(in_path), "output": str(out_path),
        "nodes_before": nodes_before, "nodes_after": nodes_after,
        "structure_preserved": nodes_before == nodes_after,
        "recolored_attributes": recolored,
        "font_family_normalized": fonts_norm,
        "font_size_normalized": sizes_norm,
        "stroke_width_normalized": widths_norm,
        "unmapped_colors": sorted(unmapped),
    }
    return report


def main():
    ap = argparse.ArgumentParser(description="Deterministic in-place SVG restyler")
    ap.add_argument("--restyle", required=True)
    ap.add_argument("--color-map", required=True)
    ap.add_argument("--style-config", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--report", default="")
    args = ap.parse_args()

    cmap = json.loads(Path(args.color_map).read_text(encoding="utf-8"))
    cfg = json.loads(Path(args.style_config).read_text(encoding="utf-8"))
    rep = restyle(args.restyle, cmap, cfg, args.out)
    rp = args.report or str(Path(args.out).with_suffix(".restyle_report.json"))
    Path(rp).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
