#!/usr/bin/env python3
"""Scan a finished deck for residual placeholder text — never deliver a
half-filled deck.

Scans every slide's shape text, table cells and notes for placeholder
patterns (lorem, TODO, TBD, xxx, [insert ...], <placeholder>, {{...}},
待填写/待补充/待替换/此处填写 and the template's own sample phrases supplied
via --patterns). Each hit is named with slide + shape + the offending text
snippet. Exit 1 when any hit exists: replace with real content or delete the
placeholder, then re-run.

Usage:
    scan_placeholders.py --deck /app/output/presentation.pptx \
        --json /app/output/placeholder_scan.json [--patterns extra.json]

Dependencies: python-pptx.
"""
import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

DEFAULT_PATTERNS = [
    r"lorem\s+ipsum", r"\bTODO\b", r"\bTBD\b", r"\bxxx+\b",
    r"\[\s*insert[^\]]*\]", r"<\s*placeholder\s*>", r"\{\{[^}]*\}\}",
    r"待填写", r"待补充", r"待替换", r"待完善", r"此处填写", r"此处输入",
    r"点击此处", r"单击此处", r"placeholder text", r"sample text",
    r"your text here", r"text goes here",
]


def iter_texts(prs):
    """Yield (slide_no, location, text) for every text run in the deck."""
    for i, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if shape.has_text_frame:
                t = shape.text_frame.text.strip()
                if t:
                    yield i, f"shape:{getattr(shape, 'name', '?')}", t
            if getattr(shape, "has_table", False) and shape.has_table:
                for r, row in enumerate(shape.table.rows):
                    for c, cell in enumerate(row.cells):
                        t = cell.text.strip()
                        if t:
                            yield i, f"table[{r}][{c}]", t
        if slide.has_notes_slide:
            t = slide.notes_slide.notes_text_frame.text.strip()
            if t:
                yield i, "notes", t


def scan(deck_path, patterns):
    from pptx import Presentation
    prs = Presentation(str(deck_path))
    regexes = [re.compile(p, re.IGNORECASE) for p in patterns]
    hits = []
    for slide_no, loc, text in iter_texts(prs):
        for rx in regexes:
            m = rx.search(text)
            if m:
                hits.append({"slide": slide_no, "location": loc,
                             "pattern": rx.pattern,
                             "snippet": text[max(0, m.start() - 20):m.end() + 20]})
                break
    return {"script_version": SCRIPT_VERSION, "deck": str(deck_path),
            "n_slides": len(prs.slides._sldIdLst),
            "patterns": patterns, "n_hits": len(hits), "hits": hits,
            "status": "clean" if not hits else "residual_placeholders"}


def main():
    ap = argparse.ArgumentParser(description="Scan deck for residual placeholders")
    ap.add_argument("--deck", required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--patterns", default="",
                    help="optional JSON list of extra regex patterns "
                         "(e.g. the template's sample phrases)")
    args = ap.parse_args()

    patterns = list(DEFAULT_PATTERNS)
    if args.patterns:
        extra = json.loads(Path(args.patterns).read_text(encoding="utf-8"))
        patterns += [str(p) for p in extra]
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    res = scan(Path(args.deck), patterns)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res["status"] == "clean" else 1)


if __name__ == "__main__":
    main()
