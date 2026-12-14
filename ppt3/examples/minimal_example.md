# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Inspect the template

```bash
python3 scripts/inspect_template.py template.pptx -o template_report.json
```

Illustrative report: slide size 10 x 7.5 in, 1 master with 11 layouts, theme
fonts Calibri/Calibri, layout "Title and Content" has placeholders idx 0 (title)
and idx 1 (body).

## 2. Map content to layouts and build (figures included)

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template template.pptx --output /app/output/deck.pptx --work-dir /app/work
```

A figure entry with `"image": "figs/fig3.png", "mode": "cite"` is inserted
proportionally into the slide; a missing image becomes a labelled placeholder
plus a recorded exception. The builder also writes `deck.layout_map.json`:

```json
{"slide": 3, "layout_name": "Title and Content", "master_name": "Office Theme",
 "placeholders_filled": [{"idx": 0, "content": "title"}, {"idx": 1, "content": "bullets"}],
 "pictures": 1}
```

— per-slide proof that master/layout/placeholder inheritance actually happened.

## 3. Check batch consistency (against the theme)

```bash
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 -o deck_check.json
```

Checks slide count, layout usage, per-layout title geometry, fonts vs theme
fonts, layouts from the template, font-size floor, figure refs, overflow
estimate.

## 4. Export and verify the export

```bash
python3 scripts/check_export.py --deck /app/output/deck.pptx --pdf /app/output/deck.pdf \
  -o export_check.json
```

Illustrative output:

```json
{"slides": 5, "pdf_pages": 5, "deck_pictures": 1, "pdf_images": 1,
 "checks": [
   {"name": "page_count_matches", "pass": true},
   {"name": "aspect_matches", "pass": true},
   {"name": "fonts_embedded", "pass": true},
   {"name": "images_not_lost", "pass": true},
   {"name": "text_pages_not_blank", "pass": true}],
 "all_pass": true}
```

A 4-page or Type-3-font PDF fails these same checks (page count, font
embedding, image loss are named individually).

## 5. Deliver

`deck.pptx`, `deck.pdf`, `template_report.json`, `deck_check.json`,
`export_check.json`, `deck.evidence_map.json`, `deck.layout_map.json`,
`deck.summary.json`, `result.json`.
