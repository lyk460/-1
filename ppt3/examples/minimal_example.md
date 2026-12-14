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
and idx 1 (body) plus date/footer/slide-number.

## 2. Map content to layouts and build

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template template.pptx --output /app/output/deck.pptx
```

Each slide's `layout` field names the layout to use; content goes into the
title/body placeholders; figures keep their paper number and `mode: redraw|cite`.

## 3. Check batch consistency

```bash
python3 scripts/check_deck.py /app/output/deck.pptx -o /app/output/deck_check.json
```

Illustrative output:

```json
{
  "checks": [
    {"name": "slide_count_positive", "pass": true},
    {"name": "layouts_used", "pass": true},
    {"name": "title_position_consistent_per_layout", "pass": true},
    {"name": "font_families", "pass": true},
    {"name": "figure_numbering", "pass": true},
    {"name": "overflow_estimate", "pass": true}
  ],
  "all_pass": true
}
```

## 4. Export and deliver

Render `deck.pdf` with the office renderer and compare against the pptx. Deliver
`deck.pptx`, `deck.pdf`, `template_report.json`, `deck_check.json`,
`deck.evidence_map.json`, `deck.summary.json`, and `result.json`.

The template report and the deck check are the auditable evidence that the
master/layout inheritance actually happened and the whole deck stayed consistent.
