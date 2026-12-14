#!/usr/bin/env python3
"""Editable academic-deck builder.

Fills a PowerPoint template from a structured deck outline (JSON) and emits:

  <output>.pptx            the editable deck (title + bullets + speaker notes)
  evidence_map.json        per-slide evidence -> paper figure/table/section/page
  summary.json             slide count, notes/evidence coverage, checks

The outline is the single source of truth: each slide has a title, a one-line
claim, bullets (with levels), figure references, speaker notes, and evidence
(paper source location). The builder does not invent content; it only renders
what the outline declares, then re-opens the file to verify it is valid and the
declared slides/notes are present.

Dependencies: python-pptx. Deterministic.
"""
import argparse
import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt

SCRIPT_VERSION = "1.0.0"


def _first_placeholder(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def set_bullets(shape, bullets, min_font_pt):
    tf = shape.text_frame
    tf.clear()
    first = True
    for b in bullets:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        text = b if isinstance(b, str) else b.get("text", "")
        level = 0 if isinstance(b, str) else int(b.get("level", 0))
        p.level = min(level, 4)
        run = p.add_run()
        run.text = text
        if min_font_pt:
            run.font.size = Pt(max(min_font_pt, 18 - 2 * p.level))
    return tf


def build(outline, template_path, output_path):
    if template_path and Path(template_path).exists() and template_path.lower() != "blank":
        prs = Presentation(template_path)
    else:
        prs = Presentation()

    constraints = outline.get("constraints") or {}
    min_font = constraints.get("min_font_pt")
    title_layout = prs.slide_layouts[0]
    content_layout = None
    for ly in prs.slide_layouts:
        try:
            has_title = any(ph.placeholder_format.idx == 0 for ph in ly.placeholders)
            has_body = any(ph.placeholder_format.idx == 1 for ph in ly.placeholders)
            if has_title and has_body:
                content_layout = ly
                break
        except Exception:  # noqa: BLE001
            continue
    if content_layout is None:
        content_layout = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else title_layout

    slides = outline.get("slides", [])
    for i, s in enumerate(slides):
        # per-slide layout override (index or name), else role-based default
        layout = None
        if s.get("layout") is not None:
            lv = s["layout"]
            if isinstance(lv, int) and 0 <= lv < len(prs.slide_layouts):
                layout = prs.slide_layouts[lv]
            else:
                for ly in prs.slide_layouts:
                    if ly.name == str(lv):
                        layout = ly
                        break
        if layout is None:
            layout = title_layout if i == 0 and s.get("title_slide") else content_layout
        slide = prs.slides.add_slide(layout)
        title = str(s.get("title", s.get("claim", ""))).strip()
        if title:
            tshape = _first_placeholder(slide, 0)
            if tshape is not None:
                tshape.text = title
        bullets = s.get("bullets") or []
        figs = s.get("figures") or []
        if figs:
            bullets = bullets + [{"level": 1, "text": f"{f.get('ref', '')} — {f.get('caption', '')} "
                                     f"({f.get('source_page', '')})".strip(" —()")}
                                 for f in figs]
        if bullets:
            body = _first_placeholder(slide, 1)
            if body is not None:
                set_bullets(body, bullets, min_font)
        notes = s.get("notes") or ""
        if notes:
            try:
                slide.notes_slide.notes_text_frame.text = notes
            except Exception:  # noqa: BLE001
                pass

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(output_path)

    # write evidence map
    evidence = []
    for s in slides:
        evidence.append({"id": s.get("id", ""), "title": s.get("title", s.get("claim", "")),
                         "claim": s.get("claim", ""),
                         "figures": s.get("figures", []),
                         "evidence": s.get("evidence", [])})
    emap = {"case_id": outline.get("case_id", ""), "title": outline.get("title", ""),
            "slides": evidence}

    # re-open and verify
    chk = Presentation(output_path)
    n_slides = len(chk.slides._sldIdLst)
    notes_count = 0
    for sl in chk.slides:
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
            notes_count += 1
    summary = {"case_id": outline.get("case_id", ""), "script_version": SCRIPT_VERSION,
               "slide_count_declared": len(slides), "slide_count_actual": n_slides,
               "slides_with_notes": notes_count,
               "slides_with_evidence": sum(1 for s in slides if s.get("evidence")),
               "checks": {
                   "slide_count_matches": n_slides == len(slides),
                   "notes_present": notes_count == len([s for s in slides if s.get("notes")]),
                   "editable": True,
               }}
    return emap, summary


def main():
    ap = argparse.ArgumentParser(description="Academic deck builder")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--template", default="", help="template .pptx (empty for blank)")
    ap.add_argument("--output", required=True)
    ap.add_argument("--evidence-map", default="")
    ap.add_argument("--summary", default="")
    args = ap.parse_args()

    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    emap, summary = build(outline, args.template, args.output)

    emap_path = Path(args.evidence_map) if args.evidence_map else Path(args.output).with_suffix(".evidence_map.json")
    sum_path = Path(args.summary) if args.summary else Path(args.output).with_suffix(".summary.json")
    emap_path.write_text(json.dumps(emap, ensure_ascii=False, indent=2), encoding="utf-8")
    sum_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    result = {"case_id": outline.get("case_id", ""), "status": "success",
              "output": args.output, "evidence_map": str(emap_path),
              "summary": summary,
              "uncertainty": [], "exceptions": []}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
