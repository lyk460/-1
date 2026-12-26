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

SCRIPT_VERSION = "2.0.0"
_SVG_NS = "{http://www.w3.org/2000/svg}"
_HEX = re.compile(r"#?[0-9a-fA-F]{3,8}")


def normalize_color(c):
    if c is None:
        return None
    c = c.strip()
    if not c or c.lower() == "none" or c.lower() == "transparent":
        return None
    if c.startswith("url("):  # paint server reference, not a color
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


def check_content(asset_mapping, figure_paths):
    """Verify each figure still contains the expected object counts.

    asset_mapping.figures[fig_id].objects[obj_type] may carry "count" and an
    optional "selector" (a substring that identifies that object in the SVG,
    e.g. 'class="node"' or 'id="arrow"'). Counts without a selector are reported
    as not_checked rather than guessed.
    """
    figures = asset_mapping.get("figures", {})
    reports = []
    ok = True
    for fig_id, spec in figures.items():
        path = None
        spec_stem = Path(spec.get("file", "")).stem
        for p in figure_paths:
            stem = Path(p).stem
            if stem == fig_id or fig_id in stem or (spec_stem and stem == spec_stem):
                path = p
                break
        if path is None and len(figure_paths) == 1 and len(figures) == 1:
            path = figure_paths[0]
        if path is None:
            reports.append({"figure": fig_id, "error": "figure file not found"})
            ok = False
            continue
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        obj_checks = []
        for obj_type, o in spec.get("objects", {}).items():
            expected = o.get("count")
            selector = o.get("selector")
            if expected is None or selector is None:
                obj_checks.append({"object": obj_type, "status": "not_checked",
                                   "reason": "missing count or selector"})
                continue
            matched = len(re.findall(re.escape(selector), text))
            passed = matched == int(expected)
            ok = ok and passed
            obj_checks.append({"object": obj_type, "expected": int(expected),
                               "matched": matched, "pass": passed})
        reports.append({"figure": fig_id, "file": path, "orientation": spec.get("orientation"),
                        "objects": obj_checks})
    return {"reports": reports, "content_preserved": ok}


def _canvas(path: Path):
    try:
        root = ET.parse(str(path)).getroot()
    except ET.ParseError:
        return None
    return root.get("viewBox") or f"{root.get('width')}x{root.get('height')}"


def build_verification(style_config, figure_paths, preserve_values=None,
                       asset_mapping=None):
    """Measured-value verification report (the case's `verification` field):
    cross-figure style-set EQUALITY (not just palette membership), verbatim
    preserve values, canvas equality, and object counts when a mapping with
    selectors is given. Every check carries the measured values."""
    per_fig = []
    for p in figure_paths:
        info = parse_svg(Path(p))
        info["canvas"] = _canvas(Path(p))
        per_fig.append(info)
    errors = [f for f in per_fig if "error" in f]

    checks = []
    def _set_eq(key, label):
        sets = {f["path"]: set(f.get(key, [])) for f in per_fig if "error" not in f}
        distinct = {tuple(sorted(s)) for s in sets.values()}
        checks.append({
            "check": label,
            "status": "pass" if len(distinct) <= 1 and not errors else "fail",
            "measured": {Path(k).name: sorted(v) for k, v in sets.items()},
        })
    _set_eq("fills", "fill_set_equal_across_figures")
    _set_eq("strokes", "stroke_set_equal_across_figures")
    _set_eq("fonts", "font_set_equal_across_figures")
    _set_eq("stroke_widths", "stroke_width_set_equal_across_figures")
    canv = {f["path"]: f.get("canvas") for f in per_fig if "error" not in f}
    checks.append({"check": "canvas_equal_across_figures",
                   "status": "pass" if len(set(canv.values())) <= 1 and not errors else "fail",
                   "measured": {Path(k).name: v for k, v in canv.items()}})

    if style_config:
        res = check(style_config, figure_paths)
        checks.append({"check": "all_styles_within_declared_config",
                       "status": "pass" if res["consistent"] else "fail",
                       "measured": res["violations"]})

    if preserve_values:
        # series-level: each declared value must survive in at least one figure
        all_text = ""
        for p in figure_paths:
            all_text += Path(p).read_text(encoding="utf-8", errors="replace")
        missing = [v for v in preserve_values if v not in all_text]
        checks.append({"check": "preserve_values_verbatim",
                       "status": "pass" if not missing else "fail",
                       "measured": {"declared": preserve_values,
                                    "missing_from_series": missing}})

    if asset_mapping:
        res = check_content(asset_mapping, figure_paths)
        checks.append({"check": "object_counts_match_mapping",
                       "status": "pass" if res["content_preserved"] else "fail",
                       "measured": res["reports"]})

    n_fail = sum(1 for c in checks if c["status"] == "fail")
    return {"script_version": SCRIPT_VERSION,
            "status": "ok" if n_fail == 0 else "failed",
            "n_checks": len(checks), "n_fail": n_fail, "checks": checks}


def main():
    ap = argparse.ArgumentParser(description="SVG style-consistency checker")
    ap.add_argument("--extract", help="reference SVG to build a style config from")
    ap.add_argument("--style-config", help="style config JSON")
    ap.add_argument("--figures", nargs="+", help="SVG figures to check")
    ap.add_argument("--asset-mapping", help="asset mapping JSON for --check-content")
    ap.add_argument("--check-content", action="store_true",
                    help="verify object counts/layout against the asset mapping")
    ap.add_argument("--verification", action="store_true",
                    help="emit a measured-value verification report: cross-figure "
                         "style-set equality, preserve values, canvas, counts")
    ap.add_argument("--preserve", default="",
                    help="JSON list of strings that must survive verbatim")
    ap.add_argument("-o", "--out", help="output file for --extract/--verification")
    args = ap.parse_args()

    if args.extract:
        cfg = extract(Path(args.extract))
        if args.out:
            Path(args.out).write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return

    if args.check_content and args.asset_mapping and args.figures:
        am = json.loads(Path(args.asset_mapping).read_text(encoding="utf-8"))
        res = check_content(am, args.figures)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["content_preserved"] else 1)

    if args.verification and args.figures:
        cfg = json.loads(Path(args.style_config).read_text(encoding="utf-8")) \
            if args.style_config else None
        preserve = []
        if args.preserve:
            preserve = json.loads(Path(args.preserve).read_text(encoding="utf-8")) \
                if Path(args.preserve).exists() else json.loads(args.preserve)
            if isinstance(preserve, list):
                preserve = [str(v.get("value", v)) if isinstance(v, dict) else str(v)
                            for v in preserve]
        am = json.loads(Path(args.asset_mapping).read_text(encoding="utf-8")) \
            if args.asset_mapping else None
        res = build_verification(cfg, args.figures, preserve, am)
        if args.out:
            Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["status"] == "ok" else 1)

    if args.style_config and args.figures:
        cfg = json.loads(Path(args.style_config).read_text(encoding="utf-8"))
        res = check(cfg, args.figures)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["consistent"] else 1)


if __name__ == "__main__":
    main()
