#!/usr/bin/env python3
"""Before/after deck comparison (template adaptation audit).

Compares a starting deck (or an empty template's first build) with the adapted
deck and produces the "original vs new" evidence record: slide count delta,
per-slide title/layout changes, placeholder geometry changes, picture count
delta, and the font inventory of both decks. This is the verifiable record for
"what did the adaptation change".

Usage:
    diff_decks.py --before old.pptx --after new.pptx -o deck_diff.json

Exit code 0 always: a diff is a report, not a gate.
Dependencies: python-pptx.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

try:
    from pptx import Presentation
    from pptx.util import Emu
except ImportError:
    print(json.dumps({"error": "python-pptx is not installed: pip install python-pptx",
                      "status": "failed"}))
    sys.exit(1)

SCRIPT_VERSION = "1.0.0"


def _inch(v):
    return round(Emu(v).inches, 2) if v is not None else None


def _deck_info(path):
    prs = Presentation(path)
    fonts = Counter()
    slides = []
    for slide in prs.slides:
        rec = {"layout": slide.slide_layout.name, "title": None,
               "pictures": 0, "text": "", "notes": "", "placeholders": []}
        texts = []
        for sh in slide.shapes:
            if sh.shape_type == 13:
                rec["pictures"] += 1
            if sh.is_placeholder:
                ph = {"idx": sh.placeholder_format.idx, "name": sh.name,
                      "left": _inch(sh.left), "top": _inch(sh.top),
                      "width": _inch(sh.width), "height": _inch(sh.height)}
                rec["placeholders"].append(ph)
            if sh.has_text_frame:
                if sh == slide.shapes.title:
                    rec["title"] = sh.text_frame.text.strip()
                else:
                    texts.append(sh.text_frame.text.strip())
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            fonts[r.font.name] += 1
        rec["text"] = " | ".join(t for t in texts if t)
        if slide.has_notes_slide:
            rec["notes"] = slide.notes_slide.notes_text_frame.text.strip()
        slides.append(rec)
    return {"slide_count": len(prs.slides._sldIdLst), "slides": slides,
            "fonts": dict(fonts)}


def diff(before_path, after_path):
    b = _deck_info(before_path)
    a = _deck_info(after_path)
    n = min(len(b["slides"]), len(a["slides"]))
    changed = []
    for i in range(n):
        sb, sa = b["slides"][i], a["slides"][i]
        ch = {"slide": i + 1, "changes": {}}
        if sb["layout"] != sa["layout"]:
            ch["changes"]["layout"] = {"before": sb["layout"], "after": sa["layout"]}
        if sb["title"] != sa["title"]:
            ch["changes"]["title"] = {"before": sb["title"], "after": sa["title"]}
        if sb["pictures"] != sa["pictures"]:
            ch["changes"]["pictures"] = {"before": sb["pictures"], "after": sa["pictures"]}
        if sb["text"] != sa["text"]:
            ch["changes"]["text"] = {"before": sb["text"][:200], "after": sa["text"][:200]}
        if sb["notes"] != sa["notes"]:
            ch["changes"]["notes"] = {"before": sb["notes"][:200], "after": sa["notes"][:200]}
        geo_b = {p["idx"]: p for p in sb["placeholders"]}
        geo_a = {p["idx"]: p for p in sa["placeholders"]}
        for idx in sorted(set(geo_b) & set(geo_a)):
            gb, ga = geo_b[idx], geo_a[idx]
            if any(gb[k] != ga[k] for k in ("left", "top", "width", "height")):
                ch["changes"].setdefault("geometry", []).append(
                    {"idx": idx, "before": {k: gb[k] for k in ("left", "top", "width", "height")},
                     "after": {k: ga[k] for k in ("left", "top", "width", "height")}})
        if ch["changes"]:
            changed.append(ch)
    return {"script_version": SCRIPT_VERSION,
            "before": {"deck": str(before_path), "slide_count": b["slide_count"],
                       "fonts": b["fonts"]},
            "after": {"deck": str(after_path), "slide_count": a["slide_count"],
                      "fonts": a["fonts"]},
            "slide_count_delta": a["slide_count"] - b["slide_count"],
            "added_slides": a["slide_count"] - n if a["slide_count"] > n else 0,
            "removed_slides": n - a["slide_count"] if n > a["slide_count"] else 0,
            "changed_slides": changed,
            "fonts_added": sorted(set(a["fonts"]) - set(b["fonts"])),
            "fonts_removed": sorted(set(b["fonts"]) - set(a["fonts"]))}


def main():
    ap = argparse.ArgumentParser(description="Before/after deck comparison")
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("-o", "--out", default=None)
    args = ap.parse_args()
    rep = diff(Path(args.before), Path(args.after))
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
