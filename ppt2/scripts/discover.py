#!/usr/bin/env python3
"""Discover the case's template, starting deck, and paper under /input.

The agent should not guess which file is which. This probe classifies every
candidate by structure, not by filename:

  - template: .pptx/.potx whose slide masters/layouts dominate (few real
    content slides) or whose name/layout usage says so;
  - starting deck: .pptx with real content slides;
  - paper: .pdf (or extracted text) with article structure.

Output: discovery.json with per-category `found` (exactly one, usable
directly), `ambiguous` (several — the agent must pick explicitly), or
`not_found` (with a next_action for honest degradation). Stdlib + zipfile
only; never modifies inputs.

Usage:
    discover.py --root /input --out /app/work/discovery.json
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

SCRIPT_VERSION = "1.0.0"

_LAYOUT_RE = re.compile(r"ppt/slideLayouts/slideLayout\d+\.xml")
_SLIDE_RE = re.compile(r"ppt/slides/slide\d+\.xml")
_TEXT_RE = re.compile(r"<a:t>([^<]{2,})</a:t>")


def classify_pptx(path: Path):
    """Return ('template'|'deck', detail) for a .pptx/.potx."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            n_layouts = len([n for n in names if _LAYOUT_RE.fullmatch(n)])
            slides = [n for n in names if _SLIDE_RE.fullmatch(n)]
            text_chars = 0
            for s in slides[:5]:
                try:
                    xml = z.read(s).decode("utf-8", errors="replace")
                    text_chars += sum(len(t) for t in _TEXT_RE.findall(xml))
                except Exception:  # noqa: BLE001
                    pass
    except Exception as e:  # noqa: BLE001
        return "unreadable", {"error": str(e)[:120]}
    detail = {"layouts": n_layouts, "slides": len(slides),
              "text_chars_first5": text_chars}
    # a real deck has slides with real text; a bare template has no slides
    # (or only empty sample slides)
    if len(slides) >= 1 and text_chars > 20:
        return "deck", detail
    return "template", detail


def discover(root: Path):
    templates, decks, papers, others = [], [], [], []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        rel = str(p.relative_to(root))
        if ext in (".pptx", ".potx"):
            kind, detail = classify_pptx(p)
            detail["path"] = rel
            (templates if kind == "template" else decks if kind == "deck"
             else others).append(detail)
        elif ext == ".pdf":
            papers.append({"path": rel, "bytes": p.stat().st_size})
        elif ext in (".json", ".md", ".txt") and p.name in ("case.json", "task.md"):
            others.append({"path": rel, "kind": "case_doc"})

    def pick(items, not_found_action):
        if len(items) == 1:
            return {"status": "found", "path": items[0]["path"], "detail": items[0]}
        if len(items) > 1:
            return {"status": "ambiguous",
                    "candidates": [i["path"] for i in items],
                    "next_action": "choose explicitly; do not guess"}
        return {"status": "not_found", "next_action": not_found_action}

    return {
        "script_version": SCRIPT_VERSION,
        "root": str(root),
        "template": pick(templates, "fall back to built-in blank layouts; record in exceptions"),
        "starting_deck": pick(decks, "build a new deck from the template; record in exceptions"),
        "paper": pick(papers, "extract text from other provided materials; mark numbers not_checked"),
        "notes": {"classification": "by structure (layout count + slide text), not filename"},
    }


def main():
    ap = argparse.ArgumentParser(description="Discover template/deck/paper under a root")
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    res = discover(Path(args.root))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    statuses = [res["template"]["status"], res["starting_deck"]["status"]]
    sys.exit(0 if all(s == "found" for s in statuses) else 1)


if __name__ == "__main__":
    main()
