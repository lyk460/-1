#!/usr/bin/env python3
"""Editable academic-deck builder with template-inheritance evidence.

Fills a PowerPoint template from a structured deck outline (JSON) and emits:

  <output>.pptx            the editable deck (title + bullets + figures + notes)
  evidence_map.json        per-slide evidence -> paper figure/table/section/page
  summary.json             slide count, notes/evidence coverage, checks, exceptions
  layout_map.json          per-slide master/layout/placeholder inheritance record

Figures declared in the outline can carry an "image" path: the picture is then
inserted and scaled proportionally to fit the content area (never stretched).
A missing image becomes a labelled text placeholder and a recorded exception —
never a silent gap.

Dependencies: python-pptx. Deterministic. Stdlib-only image sizing (PNG/JPEG).
"""
import argparse
import json
import struct
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt, Emu

SCRIPT_VERSION = "2.1.0"


def _first_placeholder(slide, idx):
    for ph in slide.placeholders:
        if ph.placeholder_format.idx == idx:
            return ph
    return None


def image_size(path):
    """(width_px, height_px) for PNG/JPEG/GIF/BMP without external deps."""
    data = Path(path).read_bytes()[:65536]
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        return int(w), int(h)
    if data[:2] == b"BM":
        w, h = struct.unpack("<ii", data[18:26])
        return abs(int(w)), abs(int(h))
    if data[:2] == b"\xff\xd8":  # JPEG: scan for SOF0/1/2
        i = 2
        full = Path(path).read_bytes()
        while i < len(full) - 9:
            if full[i] != 0xFF:
                i += 1
                continue
            marker = full[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", full[i + 5:i + 9])
                return int(w), int(h)
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg_len = struct.unpack(">H", full[i + 2:i + 4])[0]
            i += 2 + seg_len
    return None, None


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


def fit_box(img_w, img_h, box_w_emu, box_h_emu):
    """Proportional fit of an image into a box; returns (w, h) in EMU."""
    if not img_w or not img_h:
        return box_w_emu, box_h_emu
    scale = min(box_w_emu / img_w, box_h_emu / img_h)
    return int(img_w * scale), int(img_h * scale)


def insert_figure(slide, prs, image_path, exceptions, label):
    """Insert a picture proportionally into the right half of the slide."""
    sw, sh = prs.slide_width, prs.slide_height
    box_w = int(sw * 0.44)
    box_h = int(sh * 0.62)
    left = int(sw * 0.52)
    top = int(sh * 0.22)
    if not Path(image_path).exists():
        tb = slide.shapes.add_textbox(left, top, box_w, box_h)
        tb.text_frame.text = f"{label} — source image unavailable"
        exceptions.append({"slide_element": label,
                           "error": f"image file missing: {image_path}"})
        return False
    img_w, img_h = image_size(image_path)
    w, h = fit_box(img_w, img_h, box_w, box_h)
    slide.shapes.add_picture(str(image_path),
                             left + (box_w - w) // 2, top + (box_h - h) // 2, w, h)
    return True


def build(outline, template_path, output_path, work_dir="."):
    if template_path and Path(template_path).exists() and template_path.lower() != "blank":
        prs = Presentation(template_path)
    else:
        prs = Presentation()

    constraints = outline.get("constraints") or {}
    min_font = constraints.get("min_font_pt")
    title_layout = prs.slide_layouts[0]
    # content layout: title (idx 0) + a real body placeholder (idx 1, OBJECT/BODY
    # type — not a SUBTITLE). Prefer layouts whose name mentions content/object.
    content_layout = None
    best_score = -99
    for ly in prs.slide_layouts:
        try:
            has_title = any(ph.placeholder_format.idx == 0 for ph in ly.placeholders)
            body = next((ph for ph in ly.placeholders if ph.placeholder_format.idx == 1), None)
            if not (has_title and body is not None):
                continue
            tstr = str(body.placeholder_format.type).upper()
            score = 0
            if "OBJECT" in tstr or "BODY" in tstr:
                score += 2
            elif "SUBTITLE" in tstr:
                score -= 2
            lname = ly.name.lower()
            if "content" in lname or "object" in lname:
                score += 1
            if "title" in lname and "content" not in lname:
                score -= 1
            if score > best_score:
                best_score = score
                content_layout = ly
        except Exception:  # noqa: BLE001
            continue
    if content_layout is None:
        content_layout = prs.slide_layouts[1] if len(prs.slide_layouts) > 1 else title_layout

    layout_index = {id(ly): i for i, ly in enumerate(prs.slide_layouts)}
    exceptions = []
    layout_map = []
    slides = outline.get("slides", [])
    for i, s in enumerate(slides):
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

        filled = []
        title = str(s.get("title", s.get("claim", ""))).strip()
        if title:
            tshape = _first_placeholder(slide, 0)
            if tshape is not None:
                tshape.text = title
                filled.append({"idx": 0, "name": tshape.name, "content": "title"})
        bullets = list(s.get("bullets") or [])
        figs = s.get("figures") or []
        n_pictures = 0
        for f in figs:
            label = f"{f.get('ref', '')} — {f.get('caption', '')} ({f.get('source_page', '')})".strip(" —()")
            img = f.get("image")
            if img:
                img_path = str(Path(work_dir) / img)
                if insert_figure(slide, prs, img_path, exceptions, label):
                    n_pictures += 1
                bullets.append({"level": 1, "text": f"{label} [{f.get('mode', 'cite')}]"})
            else:
                bullets.append({"level": 1, "text": label})
        if bullets:
            body = _first_placeholder(slide, 1)
            if body is not None:
                set_bullets(body, bullets, min_font)
                # when a picture goes on the right half, narrow the body so
                # text wraps on the left instead of overlapping the image
                if any(f.get("image") for f in figs):
                    try:
                        if body.width is None or body.width > int(prs.slide_width * 0.5):
                            body.width = int(prs.slide_width * 0.46)
                    except Exception:  # noqa: BLE001
                        pass
                filled.append({"idx": 1, "name": body.name, "content": "bullets"})
        notes = s.get("notes") or ""
        if notes:
            try:
                slide.notes_slide.notes_text_frame.text = notes
            except Exception:  # noqa: BLE001
                exceptions.append({"slide": s.get("id", ""), "error": "notes could not be written"})

        layout_map.append({
            "slide": i + 1, "id": s.get("id", ""), "title": title,
            "layout_index": layout_index.get(id(layout)),
            "layout_name": layout.name,
            "master_name": layout.slide_master.name if hasattr(layout.slide_master, "name") else None,
            "placeholders_filled": filled, "pictures": n_pictures,
        })

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(output_path)

    evidence = []
    for s in slides:
        evidence.append({"id": s.get("id", ""), "title": s.get("title", s.get("claim", "")),
                         "claim": s.get("claim", ""),
                         "figures": s.get("figures", []),
                         "evidence": s.get("evidence", [])})
    emap = {"case_id": outline.get("case_id", ""), "title": outline.get("title", ""),
            "slides": evidence}

    chk = Presentation(output_path)
    n_slides = len(chk.slides._sldIdLst)
    notes_count = 0
    notes_echo = []
    for idx_s, (sl, s) in enumerate(zip(chk.slides, slides)):
        if sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip():
            notes_count += 1
            notes_txt = sl.notes_slide.notes_text_frame.text.strip()
            bullet_txt = " ".join(
                (b if isinstance(b, str) else b.get("text", "")) for b in (s.get("bullets") or []))
            # speaker notes must not just repeat the slide text
            if bullet_txt and notes_txt.strip(" .") == bullet_txt.strip(" ."):
                notes_echo.append(s.get("id", f"slide{idx_s+1}"))
    summary = {"case_id": outline.get("case_id", ""), "script_version": SCRIPT_VERSION,
               "slide_count_declared": len(slides), "slide_count_actual": n_slides,
               "slides_with_notes": notes_count,
               "slides_with_evidence": sum(1 for s in slides if s.get("evidence")),
               "pictures_inserted": sum(m["pictures"] for m in layout_map),
               "notes_echoing_bullets": notes_echo,
               "checks": {
                   "slide_count_matches": n_slides == len(slides),
                   "notes_present": notes_count == len([s for s in slides if s.get("notes")]),
                   "notes_distinct_from_bullets": not notes_echo,
                   "editable": True,
               },
               "exceptions": exceptions}
    lmap = {"case_id": outline.get("case_id", ""), "template": str(template_path),
            "slides": layout_map}
    return emap, summary, lmap


def normalize_contract(raw):
    """Accept dict / list / JSON-Schema / JSON-string contract; return field list."""
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:  # noqa: BLE001
            return [raw] if raw.strip() else []
    if isinstance(raw, list):
        out = []
        for item in raw:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                out.append(item.get("name") or item.get("field") or "")
        return [f for f in out if f]
    if isinstance(raw, dict):
        if "properties" in raw:
            req = raw.get("required") or []
            return list(req) or list(raw["properties"].keys())
        if "fields" in raw:
            return normalize_contract(raw["fields"])
        return list(raw.keys())
    return []


def fill_contract(fields, ctx):
    """Fill declared contract fields with real values from the build context."""
    providers = {
        "case_id": lambda: ctx.get("case_id"),
        "status": lambda: ctx.get("status"),
        "deck": lambda: ctx.get("output"),
        "output": lambda: ctx.get("output"),
        "presentation": lambda: ctx.get("output"),
        "evidence_map": lambda: ctx.get("evidence_map"),
        "layout_map": lambda: ctx.get("layout_map"),
        "summary": lambda: ctx.get("summary_path"),
        "uncertainty": lambda: ctx.get("uncertainty") or [],
        "exceptions": lambda: ctx.get("exceptions") or [],
        "render": lambda: ctx.get("render"),
        "pdf": lambda: ctx.get("render"),
        "figures": lambda: ctx.get("figures") or [],
        "sources": lambda: ctx.get("sources") or [],
    }
    values, unpopulated = {}, []
    for f in fields:
        if f in providers:
            v = providers[f]()
            if v is not None:
                values[f] = v
            else:
                unpopulated.append(f)
        else:
            unpopulated.append(f)
    return values, unpopulated


def main():
    ap = argparse.ArgumentParser(description="Academic deck builder")
    ap.add_argument("--outline", required=True)
    ap.add_argument("--template", default="", help="template .pptx (empty for blank)")
    ap.add_argument("--output", required=True)
    ap.add_argument("--work-dir", default=".", help="base dir for figure image paths")
    ap.add_argument("--evidence-map", default="")
    ap.add_argument("--summary", default="")
    ap.add_argument("--layout-map", default="")
    ap.add_argument("--case", default="",
                    help="case.json path: output_contract fields are filled at the result root")
    args = ap.parse_args()

    outline = json.loads(Path(args.outline).read_text(encoding="utf-8"))
    emap, summary, lmap = build(outline, args.template, args.output, args.work_dir)

    emap_path = Path(args.evidence_map) if args.evidence_map else Path(args.output).with_suffix(".evidence_map.json")
    sum_path = Path(args.summary) if args.summary else Path(args.output).with_suffix(".summary.json")
    lmap_path = Path(args.layout_map) if args.layout_map else Path(args.output).with_suffix(".layout_map.json")
    emap_path.write_text(json.dumps(emap, ensure_ascii=False, indent=2), encoding="utf-8")
    sum_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    lmap_path.write_text(json.dumps(lmap, ensure_ascii=False, indent=2), encoding="utf-8")

    status = "partial" if summary["exceptions"] else "success"
    result = {"case_id": outline.get("case_id", ""), "status": status,
              "output": args.output, "deck": args.output,
              "evidence_map": str(emap_path),
              "layout_map": str(lmap_path), "summary": summary,
              "uncertainty": [], "exceptions": summary["exceptions"]}

    # fill every field the case's output_contract declares, at the ROOT level
    if args.case:
        try:
            case = json.loads(Path(args.case).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            case = {}
        fields = normalize_contract(case.get("output_contract"))
        if fields:
            ctx = dict(result)
            ctx["summary_path"] = str(sum_path)
            ctx["figures"] = [m.get("image") for m in lmap.get("slides", [])
                              if m.get("image")]
            values, unpopulated = fill_contract(fields, ctx)
            conflicts = []
            for k, v in values.items():
                if k in result and result[k] != v:
                    conflicts.append({"field": k, "kept": "existing root value"})
                    result.setdefault("contract_field_values", {})[k] = v
                else:
                    result[k] = v
            result["contract_fields"] = {"declared": fields,
                                         "populated": sorted(values.keys()),
                                         "unpopulated": unpopulated,
                                         "conflicts": conflicts}
            if unpopulated:
                result["uncertainty"] = result["uncertainty"] + [
                    f"contract field not produced by this run: {f}" for f in unpopulated]
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
