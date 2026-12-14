#!/usr/bin/env python3
"""SVG style-consistency checker for figure series.

Two modes:

  --extract ref.svg -o style_config.json
      Build a style_config skeleton from a reference SVG: the distinct fill /
      stroke colors, the font families, and the stroke widths actually used.

  --check --style-config style_config.json --figures a.svg b.svg ...
      For each figure, extract the used colors / fonts / stroke widths and
      report (a) a per-figure inventory and (b) every element whose color or
      font is NOT in the declared style config. Exit code 0 = all consistent,
      1 = violations found.

This is the machine check behind "series figures share one palette and one
font set"; it is deterministic and uses only the stdlib.
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT_VERSION = "1.0.0"
_SVG_NS = "{http://www.w3.org/2000/svg}"
_HEX = re.compile(r"#?[0-9a-fA-F]{3,8}")


def normalize_color(c):
    if c is None:
        return None
    c = c.strip()
    if not c or c.lower() == "none" or c.lower() == "transparent":
        return None
    c = c.lower()
    if c.startswith("rgb"):
        return c
    if not c.startswith("#"):
        # named colors: keep as-is but lowercase
        return c
    if len(c) == 4:  # #RGB -> #RRGGBB
        return "#" + "".join(ch * 2 for ch in c[1:])
    if len(c) in (7, 9):
        return c
    return c


def _style_attrs(elem):
    out = {}
    s = elem.get("style")
    if s:
        for part in s.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                out[k.strip()] = v.strip()
    return out


def parse_svg(path: Path):
    try:
        tree = ET.parse(str(path))
    except ET.ParseError as e:
        return {"path": str(path), "error": f"parse error: {e}"}
    root = tree.getroot()
    fills, strokes, fonts, widths = set(), set(), set(), set()
    for elem in root.iter():
        tag = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
        st = _style_attrs(elem)
        fill = normalize_color(elem.get("fill", st.get("fill")))
        stroke = normalize_color(elem.get("stroke", st.get("stroke")))
        if fill:
            fills.add(fill)
        if stroke:
            strokes.add(stroke)
        sw = elem.get("stroke-width", st.get("stroke-width"))
        if sw:
            try:
                widths.add(float(sw))
            except ValueError:
                pass
        ff = elem.get("font-family", st.get("font-family"))
        fs = elem.get("font-size", st.get("font-size"))
        if tag == "text":
            if ff:
                fonts.add(ff)
            if fs:
                fonts.add(f"font-size:{fs}")
    return {"path": str(path), "fills": sorted(fills), "strokes": sorted(strokes),
            "fonts": sorted(fonts), "stroke_widths": sorted(widths)}


def extract(ref_path: Path):
    info = parse_svg(ref_path)
    if "error" in info:
        return info
    return {
        "schema_version": "1.0",
        "palette": sorted(set(info["fills"]) | set(info["strokes"])),
        "fonts": info["fonts"],
        "stroke_widths": info["stroke_widths"],
        "source": str(ref_path),
    }


def check(style_config, figure_paths):
    palette = set(normalize_color(c) for c in style_config.get("palette", []))
    palette = {c for c in palette if c}
    allowed_fonts = {f for f in style_config.get("fonts", []) if not f.startswith("font-size:")}
    allowed_fonts = {f for f in allowed_fonts if f}
    allowed_widths = set(style_config.get("stroke_widths", []))
    allowed_widths = {w for w in allowed_widths if w not in (None, "")}

    reports = []
    violations = []
    for p in figure_paths:
        info = parse_svg(Path(p))
        if "error" in info:
            reports.append(info)
            violations.append({"figure": p, "issue": info["error"]})
            continue
        bad_colors = [c for c in (info["fills"] + info["strokes"]) if c and c not in palette]
        bad_fonts = [f for f in info["fonts"] if not f.startswith("font-size:")
                     and f not in allowed_fonts] if allowed_fonts else []
        bad_widths = [w for w in info["stroke_widths"] if w not in allowed_widths] if allowed_widths else []
        for c in bad_colors:
            violations.append({"figure": p, "issue": f"color not in palette: {c}"})
        for f in bad_fonts:
            violations.append({"figure": p, "issue": f"font-family not in config: {f}"})
        for w in bad_widths:
            violations.append({"figure": p, "issue": f"stroke-width not in config: {w}"})
        reports.append({"figure": p, "fills": info["fills"], "strokes": info["strokes"],
                        "fonts": info["fonts"], "stroke_widths": info["stroke_widths"],
                        "violations": len(bad_colors) + len(bad_fonts) + len(bad_widths)})
    return {"reports": reports, "violations": violations,
            "consistent": len(violations) == 0}


def main():
    ap = argparse.ArgumentParser(description="SVG style-consistency checker")
    ap.add_argument("--extract", help="reference SVG to build a style config from")
    ap.add_argument("--style-config", help="style config JSON")
    ap.add_argument("--figures", nargs="+", help="SVG figures to check")
    ap.add_argument("-o", "--out", help="output file for --extract")
    args = ap.parse_args()

    if args.extract:
        cfg = extract(Path(args.extract))
        if args.out:
            Path(args.out).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return

    if args.style_config and args.figures:
        cfg = json.loads(Path(args.style_config).read_text(encoding="utf-8"))
        res = check(cfg, args.figures)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["consistent"] else 1)


if __name__ == "__main__":
    main()
