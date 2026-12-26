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

SCRIPT_VERSION = "2.0.0"

_ATTR_RE = re.compile(r'\b(fill|stroke)\s*=\s*"([^"]*)"')
_STYLE_RE = re.compile(r'\b(fill|stroke)\s*:\s*([^;"]+)')
_FONT_FAMILY_RE = re.compile(r'\bfont-family\s*=\s*"([^"]*)"')
_FONT_SIZE_RE = re.compile(r'\bfont-size\s*=\s*"([^"]*)"')
_SW_RE = re.compile(r'\bstroke-width\s*=\s*"([^"]*)"')
_NODE_RE = re.compile(r'<[a-zA-Z][^>]*>')
_HEX = re.compile(r'#?[0-9a-fA-F]{3,8}')
_TEXT_RE = re.compile(r'<text\b[^>]*>(.*?)</text>', re.S)
_TAG_RE = re.compile(r'<[^>]+>')


def extract_texts(svg_text):
    """All text-element contents, stripped of nested tags, in document order."""
    out = []
    for m in _TEXT_RE.finditer(svg_text):
        t = _TAG_RE.sub("", m.group(1)).strip()
        if t:
            out.append(t)
    return out


def preserve_guard(before_text, after_text, preserve_values):
    """Every text element present BEFORE must survive verbatim AFTER; a
    declared preserve value is this figure's obligation only if it was in
    this figure before (series-level values live in whichever figure has
    them). Restyle only touches style attributes, so any mismatch is a
    defect in the INPUT pipeline, not something to silence."""
    before_items = extract_texts(before_text)
    after_items = extract_texts(after_text)
    missing_texts = [t for t in before_items if t not in after_items]
    missing_values = [v for v in preserve_values
                      if v in before_text and v not in after_text]
    return {
        "text_elements_before": len(before_items),
        "text_elements_after": len(after_items),
        "texts_missing": missing_texts,
        "preserve_values_in_figure": [v for v in preserve_values if v in before_text],
        "preserve_values_missing": missing_values,
        "passed": not missing_texts and not missing_values,
    }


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


def _rgb(c):
    """Parse #rgb/#rrggbb/rgb(r,g,b) to an (r,g,b) tuple, else None."""
    if not c:
        return None
    c = c.strip().lower()
    m = re.match(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", c)
    if m:
        return tuple(int(g) for g in m.groups())
    if c.startswith("#"):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        if len(h) >= 6:
            try:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except ValueError:
                return None
    return None


def suggest_color_map(source_colors, target_palette):
    """Propose old->new color mapping by nearest RGB distance. The agent
    reviews and adjusts semantically (e.g. which role each color plays);
    this only removes the mechanical nearest-match work."""
    def hex6(rgb):
        return "#{:02x}{:02x}{:02x}".format(*rgb)
    suggestions = {}
    for c in source_colors:
        r1 = _rgb(c)
        if r1 is None:
            continue
        best, best_d = None, None
        for t in target_palette:
            r2 = _rgb(t)
            if r2 is None:
                continue
            d = sum((a - b) ** 2 for a, b in zip(r1, r2))
            if best_d is None or d < best_d:
                best, best_d = t, d
        if best is not None:
            suggestions[normalize_color(c)] = normalize_color(best)
    return suggestions


def restyle(in_path, color_map, style_config, out_path, preserve_values=None):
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
    guard = preserve_guard(src, out, preserve_values or [])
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
        "preserve_guard": guard,
    }
    return report


def main():
    ap = argparse.ArgumentParser(description="Deterministic in-place SVG restyler")
    ap.add_argument("--restyle", help="source SVG to restyle")
    ap.add_argument("--color-map", help="old->new color map JSON")
    ap.add_argument("--style-config", required=True, help="style config JSON")
    ap.add_argument("-o", "--out", help="output SVG")
    ap.add_argument("--report", default="")
    ap.add_argument("--preserve", default="",
                    help="JSON list of strings that must survive verbatim "
                         "(e.g. the case's preserve values)")
    ap.add_argument("--suggest-map", action="store_true",
                    help="do not restyle; print a nearest-color mapping "
                         "suggestion from the source SVG to the style palette")
    args = ap.parse_args()

    cfg = json.loads(Path(args.style_config).read_text(encoding="utf-8"))

    if args.suggest_map:
        src = Path(args.restyle).read_text(encoding="utf-8") if args.restyle else ""
        colors = sorted({normalize_color(m.group(2)) for m in _ATTR_RE.finditer(src)}
                        | {normalize_color(m.group(2)) for m in _STYLE_RE.finditer(src)}
                        - {None})
        palette = [normalize_color(c) for c in cfg.get("palette", [])]
        suggestion = suggest_color_map(colors, [p for p in palette if p])
        print(json.dumps({"source_colors": colors, "target_palette": palette,
                          "suggested_color_map": suggestion,
                          "note": "nearest-RGB suggestion; review semantics before use"},
                         ensure_ascii=False, indent=2))
        return

    if not args.restyle or not args.color_map or not args.out:
        ap.error("--restyle, --color-map and -o are required unless --suggest-map")
    cmap = json.loads(Path(args.color_map).read_text(encoding="utf-8"))
    preserve = []
    if args.preserve:
        preserve = json.loads(Path(args.preserve).read_text(encoding="utf-8")) \
            if Path(args.preserve).exists() else json.loads(args.preserve)
        if isinstance(preserve, list):
            preserve = [str(v.get("value", v)) if isinstance(v, dict) else str(v)
                        for v in preserve]
    rep = restyle(args.restyle, cmap, cfg, args.out, preserve)
    rp = args.report or str(Path(args.out).with_suffix(".restyle_report.json"))
    Path(rp).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    if not rep["preserve_guard"]["passed"]:
        sys.exit(2)


if __name__ == "__main__":
    main()
