#!/usr/bin/env python3
"""PowerPoint template inspector.

Reads a template .pptx and reports the structure that matters for real template
application: slide size, slide masters, layouts and their placeholders (idx,
type, name, position and size in inches), and a best-effort extraction of the
theme major/minor fonts. This is the "母版/版式/占位符继承关系可查" evidence a
filler script needs before writing content.

Usage:
    inspect_template.py <template.pptx> -o template_report.json

Dependencies: python-pptx. Deterministic.
"""
import argparse
import json
import re
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu

SCRIPT_VERSION = "1.0.0"


def inch(v):
    if v is None:
        return None
    return round(Emu(v).inches, 3)


def theme_fonts(prs):
    """Best-effort: pull majorFont/minorFont latin+ea names from the theme XML."""
    fonts = {"major": None, "minor": None}
    try:
        # theme part is related to the slide master part
        master = prs.slide_masters[0]
        theme_part = master.part.part_related_by(
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme")
        xml = theme_part.blob.decode("utf-8", errors="replace")
        m = re.search(r'<a:majorFont>.*?<a:latin typeface="([^"]*)"', xml, re.S)
        if m:
            fonts["major"] = m.group(1)
        m = re.search(r'<a:minorFont>.*?<a:latin typeface="([^"]*)"', xml, re.S)
        if m:
            fonts["minor"] = m.group(1)
    except Exception as e:  # noqa: BLE001
        fonts["error"] = str(e)
    return fonts


def inspect(path):
    prs = Presentation(str(path))
    report = {"file": str(path), "script_version": SCRIPT_VERSION,
              "slide_width_in": inch(prs.slide_width), "slide_height_in": inch(prs.slide_height),
              "slide_masters": []}
    for mi, master in enumerate(prs.slide_masters):
        layouts = []
        for li, layout in enumerate(master.slide_layouts):
            phs = []
            for ph in layout.placeholders:
                try:
                    ptype = str(ph.placeholder_format.type)
                    pidx = ph.placeholder_format.idx
                except Exception:  # noqa: BLE001
                    ptype, pidx = "none", None
                phs.append({"idx": pidx, "type": ptype, "name": ph.name,
                            "left_in": inch(ph.left), "top_in": inch(ph.top),
                            "width_in": inch(ph.width), "height_in": inch(ph.height)})
            layouts.append({"index": li, "name": layout.name, "placeholders": phs})
        report["slide_masters"].append({"index": mi, "name": master.name if hasattr(master, "name") else None,
                                        "layouts": layouts})
    report["theme_fonts"] = theme_fonts(prs)
    return report


def main():
    ap = argparse.ArgumentParser(description="PowerPoint template inspector")
    ap.add_argument("template")
    ap.add_argument("-o", "--out", default="template_report.json")
    args = ap.parse_args()
    rep = inspect(args.template)
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
