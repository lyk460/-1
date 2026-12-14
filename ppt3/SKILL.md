---
name: deck-template-layout-adaptation
description: >-
  Applies a PowerPoint template to academic deck content and adapts its layout:
  inspects the template's masters, layouts and placeholders, maps content to the
  correct layout, fills slides preserving theme fonts/colors and a readable
  size/spacing ladder, adapts figures proportionally with consistent numbering,
  then checks batch consistency (title geometry, fonts, figure refs, overflow)
  and verifies the exported render. Trigger on: apply a PPT template, restyle a
  deck, fit content to a template, layout adaptation, template and format,
  batch consistency, figure and font adaptation.
---

# Deck Template & Layout Adaptation

Applying a template is not "recoloring" — the master, layouts, placeholder
geometry, theme fonts and colors must actually be inherited, and content must be
rearranged so nothing overflows, figures keep their proportions, and every page
stays consistent. This Skill does that: inspect the template, map content to its
layouts, fill it, and verify the whole deck as a batch.

## When to use

- The case provides paper/research material and a target template (PPTX), and
  asks to produce a deck that genuinely applies that template.
- The task is about template application, layout constraints, font/color,
  figure adaptation, or batch consistency across the deck.

## Hard rules (do not violate)

1. Read the actual material and template; never assume the master/layout
   structure, fonts, or colors.
2. Actually apply the template: every slide uses a template layout whose
   placeholders carry the content; do not paste into a default blank deck.
3. Keep theme fonts and theme colors; do not override them with arbitrary
   fonts/colors. A missing font is reported, not silently substituted.
4. Never fix overflow by shrinking text below a readable size (use a
   size/spacing ladder: title > body > annotation, with a hard minimum).
5. Figures are scaled proportionally to their container; never stretch or
   distort them; keep axis/legend readable; keep the paper's own figure numbers.
6. Batch consistency: footer, page number, title position, margins and font
   hierarchy are the same across pages.
7. Exported PDF/PNG must match the pptx render; record font substitution, image
   loss, or note misplacement.
8. Honest status and a change record; do not fabricate content, state, or scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, material path, template
  path, constraints (slide size, fonts, colors), and the `output_contract`.
- The paper/research material and the template.

## Workflow

### Phase 0 — Inventory
List the material, template, and constraints. Record the material's figure/table
structure and the template file.

### Phase 1 — Inspect the template

```bash
python3 scripts/inspect_template.py /app/work/template.pptx -o template_report.json
```

This reports slide size, masters, layouts, each placeholder's idx/type/name and
position/size, and the theme major/minor fonts. Use it to choose the layout for
each content role (title slide, section header, content, figure).

### Phase 2 — Map content to layouts
Write `deck_outline.json` (see `templates/deck_outline_template.json`). For each
slide, set `layout` to the chosen layout's index or name; put the one-line claim
as the title and the phrases as bullets; attach evidence and notes. Mark each
figure `mode: redraw|cite` and keep the paper's own figure number and caption.

### Phase 3 — Build the deck

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx
```

`build_deck.py` fills the title/body placeholders, leveled bullets, figure
references, and speaker notes; it respects a per-slide `layout` override and a
`min_font_pt` lower bound. It then re-opens the file to verify slides and notes.

### Phase 4 — Check batch consistency

```bash
python3 scripts/check_deck.py /app/output/deck.pptx -o /app/output/deck_check.json
```

It checks slide count, layout usage, title-geometry consistency per layout, the
font set, figure-number validity, and a text-overflow estimate. Fix any failing
check (re-layout, shorten, or scale figures) and rebuild.

### Phase 5 — Export and compare
Render `deck.pdf` (and PNG previews where required) with the office renderer.
Compare against the pptx: no font substitution, no lost images, no misplaced
notes. Record any deviation.

### Phase 6 — Deliver under `/app/output`
- `deck.pptx`, `deck.pdf`, `template_report.json`, `deck_check.json`.
- `deck.evidence_map.json`, `deck.summary.json` (from build_deck.py).
- `result.json` — `case_id` + `output_contract` fields + `status`, `deck`,
  `template_report`, `deck_check`, `render`, `uncertainty`, `exceptions`.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "deck": "…",
  "template_report": "…",
  "deck_check": "…",
  "render": "…",
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Missing layout / placeholder** → use the closest layout and record the
  deviation; never overwrite the master.
- **Font missing** → keep the theme font and record the substitution; do not
  silently fall back.
- **Text overflow** → shorten/re-layout, never shrink below the minimum size.
- **Figure source missing / bitmap only** → set `mode: cite` and use the original
  image; never fake the data.
- **Export font/image loss** → record it and state that the pptx is authoritative.

## Using the bundled tools

- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/build_deck.py --outline <json> --template <template.pptx|blank> --output <deck.pptx>`
- `scripts/check_deck.py <deck.pptx> -o deck_check.json`
- Dependency: `python-pptx` (`pip install python-pptx` if missing).

See `examples/minimal_example.md` for a complete call and illustrative output.
