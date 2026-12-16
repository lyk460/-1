#!/usr/bin/env python3
"""Export-consistency checker: pptx vs exported PDF.

Verifies, without needing PowerPoint, that an exported PDF faithfully renders
the source deck:

  - page count equals the slide count;
  - PDF MediaBox aspect ratio matches the slide aspect ratio (no distortion);
  - fonts are embedded (FontFile2/FontFile3 present — flags font substitution
    risk when they are absent);
  - the PDF contains at least as many image XObjects as the deck has pictures
    (flags lost images);
  - pages whose deck slide carries text are not rendered blank (text
    extraction via pypdf -> pdftotext -> raw-stream fallback; heuristic,
    labelled as such).

Usage:
    check_export.py --deck deck.pptx --pdf deck.pdf -o export_check.json

Dependencies: python-pptx; PDF inspection is stdlib-only (re, zlib).
Exit code 0 = all checks pass, 1 = at least one fails.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

from pptx import Presentation

SCRIPT_VERSION = "1.0.0"

_PAGE_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z])")
_MEDIABOX_RE = re.compile(rb"/MediaBox\s*\[\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\]")
_IMAGE_RE = re.compile(rb"/Subtype\s*/Image(?![a-zA-Z])")
_FONTFILE_RE = re.compile(rb"/FontFile[23]?\b")
_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
_TEXTOP_RE = re.compile(rb"\((.*?)\)\s*Tj|\[(.*?)\]\s*TJ", re.S)


def slide_count(pptx_path):
    return len(Presentation(str(pptx_path)) .slides._sldIdLst)


def deck_text_slides(pptx_path):
    """1-based indices of slides that contain any text."""
    prs = Presentation(str(pptx_path))
    out = []
    for i, s in enumerate(prs.slides):
        has = False
        for sh in s.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                has = True
                break
        if has:
            out.append(i + 1)
    return out


def deck_picture_count(pptx_path):
    prs = Presentation(str(pptx_path))
    n = 0
    for s in prs.slides:
        for sh in s.shapes:
            if sh.shape_type == 13:  # PICTURE
                n += 1
    return n


def deck_aspect(pptx_path):
    prs = Presentation(str(pptx_path))
    return prs.slide_width / prs.slide_height


def pdf_page_texts(pdf_bytes):
    """Best-effort per-page text. Returns (pages_text_list, method)."""
    try:
        from pypdf import PdfReader
        import io
        reader = PdfReader(io.BytesIO(pdf_bytes))
        return [p.extract_text() or "" for p in reader.pages], "pypdf"
    except Exception:  # noqa: BLE001
        pass
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(["pdftotext", "-", "-"], input=pdf_bytes,
                                  capture_output=True, timeout=60)
            if proc.returncode == 0:
                pages = proc.stdout.decode("utf-8", errors="replace").split("\f")
                if pages and pages[-1].strip() == "":
                    pages = pages[:-1]
                return pages, "pdftotext"
        except Exception:  # noqa: BLE001
            pass
    # fallback: decompress FlateDecode streams and scrape Tj/TJ operators
    texts = []
    for m in _STREAM_RE.finditer(pdf_bytes):
        raw = m.group(1)
        try:
            data = zlib.decompress(raw)
        except Exception:  # noqa: BLE001
            continue
        parts = []
        for tm in _TEXTOP_RE.finditer(data):
            seg = tm.group(1) or tm.group(2) or b""
            seg = re.sub(rb"\\[()\\]|[^\x20-\x7e]", b" ", seg)
            parts.append(seg.decode("latin-1", errors="replace"))
        if parts:
            texts.append(" ".join(parts))
    return texts, "raw-stream-heuristic"


def _unreadable_report(deck, pdf, reason):
    n_slides = None
    try:
        n_slides = slide_count(Path(deck))
    except Exception:  # noqa: BLE001
        pass
    return {"script_version": SCRIPT_VERSION, "deck": str(deck), "pdf": str(pdf),
            "slides": n_slides, "pdf_pages": None, "deck_pictures": None,
            "pdf_images": None, "text_extractor": "none",
            "checks": [{"name": "pdf_readable",
                        "required": "PDF file exists and is readable",
                        "measured": reason, "pass": False,
                        "note": "keep the editable deck and re-render the preview when possible"}],
            "all_pass": False}


def check(deck, pdf):
    pptx_path, pdf_path = Path(deck), Path(pdf)
    if not pdf_path.exists():
        return _unreadable_report(deck, pdf, f"missing: {pdf_path}")
    try:
        pdf_bytes = pdf_path.read_bytes()
    except Exception as e:  # noqa: BLE001
        return _unreadable_report(deck, pdf, f"unreadable: {e}")
    checks = []

    def add(name, required, measured, passed, note=""):
        checks.append({"name": name, "required": str(required), "measured": str(measured),
                       "pass": bool(passed), "note": note})

    n_slides = slide_count(pptx_path)
    n_pages = len(_PAGE_RE.findall(pdf_bytes))
    add("page_count_matches", n_slides, n_pages, n_pages == n_slides)

    boxes = _MEDIABOX_RE.findall(pdf_bytes)
    aspect_pdf = None
    if boxes:
        x0, y0, x1, y1 = (float(v) for v in boxes[0])
        if x1 - x0 and y1 - y0:
            aspect_pdf = (x1 - x0) / (y1 - y0)
    aspect_deck = deck_aspect(pptx_path)
    add("aspect_matches", f"{aspect_deck:.3f}", f"{aspect_pdf:.3f}" if aspect_pdf else "n/a",
        aspect_pdf is not None and abs(aspect_pdf - aspect_deck) / aspect_deck < 0.02)

    n_fontfiles = len(_FONTFILE_RE.findall(pdf_bytes))
    add("fonts_embedded", ">=1 embedded font program", n_fontfiles, n_fontfiles >= 1,
        "absence suggests font substitution risk on other machines")

    n_pics = deck_picture_count(pptx_path)
    n_pdf_imgs = len(_IMAGE_RE.findall(pdf_bytes))
    add("images_not_lost", f">={n_pics}", n_pdf_imgs, n_pdf_imgs >= n_pics)

    pages_text, method = pdf_page_texts(pdf_bytes)
    text_slides = deck_text_slides(pptx_path)
    blank = [i for i in text_slides
             if i - 1 < len(pages_text) and not pages_text[i - 1].strip()]
    add("text_pages_not_blank", "0 blank text pages", len(blank), not blank,
        f"extractor: {method}; heuristic" + (f"; blank pages: {blank}" if blank else ""))

    all_pass = all(c["pass"] for c in checks)
    return {"script_version": SCRIPT_VERSION, "deck": str(deck), "pdf": str(pdf),
            "slides": n_slides, "pdf_pages": n_pages, "deck_pictures": n_pics,
            "pdf_images": n_pdf_imgs, "text_extractor": method,
            "checks": checks, "all_pass": all_pass}


def main():
    ap = argparse.ArgumentParser(description="pptx vs PDF export-consistency checker")
    ap.add_argument("--deck", required=True)
    ap.add_argument("--pdf", required=True)
    ap.add_argument("-o", "--out", default="export_check.json")
    args = ap.parse_args()
    rep = check(args.deck, args.pdf)
    Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    sys.exit(0 if rep["all_pass"] else 1)


if __name__ == "__main__":
    main()
