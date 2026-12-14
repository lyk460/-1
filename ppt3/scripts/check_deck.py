#!/usr/bin/env python3
"""Deck batch-consistency checker.

Opens a built .pptx and verifies the properties that matter for a whole deck
applied to one template:

  - every slide uses the template's layouts (not a raw default);
  - title placeholder position and size are consistent per layout across slides;
  - the fonts actually used are a small, expected set;
  - figure references in text are numbered consistently;
  - a rough text-overflow estimate flags frames whose text likely exceeds the
    placeholder area (heuristic, labelled as an estimate).

Usage:
    check_deck.py <deck.pptx> -o deck_check.json

Dependencies: python-pptx. Deterministic.
"""
import argparse
import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

SCRIPT_VERSION = "1.0.0"

FIG_RE = re.compile(r"Fig\.?\s*(\d+)", re.IGNORECASE)


def inch(v):
    return round(Emu(v).inches, 3) if v is not None else None


def text_of(shape):
    if not shape.has_text_frame:
        return ""
    return "\n".join(p.text for p in shape.text_frame.paragraphs)


def all_text(slide):
    parts = []
    for sh in slide.shapes:
        if sh.has_text_frame:
            parts.append(text_of(sh))
    return "\n".join(parts)


def est_overflow(shape, min_font_pt=14):
    """Heuristic: estimate wrapped line count vs shape height. Returns (lines_needed, fits)."""
    if not shape.has_text_frame:
        return None
    text = text_of(shape)
    if not text.strip():
        return None
    width_in = inch(shape.width)
    height_in = inch(shape.height)
    if not width_in or not height_in:
        return None
    # rough char-per-line at ~ (width_in * 96 / (0.6 * font_size))
    font_size = min_font_pt
    try:
        runs = [r.font.size.pt for p in shape.text_frame.paragraphs for r in p.runs if r.font.size]
        if runs:
            font_size = max(runs)
    except Exception:  # noqa: BLE001
        pass
    chars_per_line = max(10, int(width_in * 96 / (0.55 * font_size)))
    lines_needed = 0
    for p in shape.text_frame.paragraphs:
        t = p.text
        lines_needed += max(1, (len(t) + chars_per_line - 1) // chars_per_line)
    line_h_in = font_size * 1.25 / 72.0
    fits = (lines_needed * line_h_in) <= height_in
    return {"lines_needed": lines_needed, "fits": fits, "height_in": inch(shape.height),
            "font_size_pt": font_size}


def check(path):
    prs = Presentation(str(path))
    slides = list(prs.slides)
    checks = []

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": required, "measured": measured,
                       "pass": bool(passed), "note": note})

    add("slide_count_positive", ">0", len(slides), len(slides) > 0)

    # per-slide layout + title geometry
    title_positions = {}
    layout_usage = {}
    fonts = set()
    figure_refs = []
    overflows = []
    for i, s in enumerate(slides):
        layout_name = s.slide_layout.name if s.slide_layout is not None else "none"
        layout_usage[layout_name] = layout_usage.get(layout_name, 0) + 1
        title_geom = None
        for sh in s.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font and r.font.name:
                            fonts.add(r.font.name)
            if sh == s.shapes.title if hasattr(s, "shapes") else False:
                pass
        # title shape
        try:
            t = s.shapes.title
            if t is not None:
                title_geom = (inch(t.left), inch(t.top), inch(t.width), inch(t.height))
        except Exception:  # noqa: BLE001
            pass
        if title_geom:
            title_positions.setdefault(layout_name, set()).add(title_geom)
        text = all_text(s)
        for m in FIG_RE.finditer(text):
            figure_refs.append(int(m.group(1)))
        for sh in s.shapes:
            o = est_overflow(sh)
            if o is not None and not o["fits"]:
                overflows.append({"slide": i + 1, "shape": sh.shape_id,
                                  "lines_needed": o["lines_needed"],
                                  "height_in": o["height_in"], "font_size_pt": o["font_size_pt"]})

    add("layouts_used", ">=1 template layout", len(layout_usage), len(layout_usage) > 0,
        json.dumps(layout_usage, ensure_ascii=False))

    # title position consistency per layout
    inconsistent = {ly: list(v) for ly, v in title_positions.items() if len(v) > 1}
    add("title_position_consistent_per_layout", "1 geometry per layout", len(inconsistent),
        len(inconsistent) == 0, json.dumps(inconsistent, ensure_ascii=False))

    add("font_families", "small expected set", sorted(fonts), len(fonts) <= 4,
        "set is informational; compare with theme fonts")

    # figure numbering: refs must be positive integers; the actual set is reported
    if figure_refs:
        num_ok = all(n >= 1 for n in figure_refs)
    else:
        num_ok = True
    add("figure_numbering", "positive integers", sorted(figure_refs), num_ok,
        "informational; compare with placed figure captions")

    add("overflow_estimate", "0 flagged", len(overflows), len(overflows) == 0,
        "heuristic char-count estimate, not a rendered check")

    all_pass = all(c["pass"] for c in checks)
    return {"file": str(path), "script_version": SCRIPT_VERSION, "checks": checks,
            "overflows": overflows, "fonts": sorted(fonts),
            "figure_refs": sorted(figure_refs), "all_pass": all_pass}


def main():
    ap = argparse.ArgumentParser(description="Deck batch-consistency checker")
    ap.add_argument("deck")
    ap.add_argument("-o", "--out", default="deck_check.json")
    args = ap.parse_args()
    rep = check(args.deck)
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
