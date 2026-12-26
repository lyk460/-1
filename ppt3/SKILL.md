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

## Delivery order and budget (read before starting)

The runtime budget is limited (about 64 model requests / 900 s). Deliver in
this order and stop adding steps when budget runs short:

1. **Core deliverables first** — `deck.pptx`, `deck.summary.json`,
   `deck.layout_map.json`, and `result.json`.
2. **Then the preview** — export `deck.pdf` with the office renderer.
3. **Evidence and checks last, advisory only** — `template_report.json`,
   `theme_change.json`, `deck_diff.json`, `deck_check.json`, `export_check.json`.
   A failed check is recorded in `result.json.exceptions`; it never blocks,
   deletes, or rewrites a finished deliverable, and it never triggers a fix
   loop. Fix something only when the fix is one command and budget remains.

Never sacrifice a finished core deliverable for a green check.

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

### Phase 3 — Coverage gate, then build

First run the coverage gate on the outline (cheap, no pptx needed) — it checks
that every stated requirement lands on a slide, every non-trivial number on
the slides appears in the paper text, every slide has located evidence, and
the slide count meets the case's declared count (a short deck is a hard gap —
pad the outline before building):

```bash
python3 scripts/coverage_gate.py --outline deck_outline.json \
  --paper /app/work/paper.txt --case /input/case.json \
  --task-md /input/task.md --out /app/output/coverage_report.json
```

Then build, passing `--case` so every field the case's `output_contract`
declares is filled at the `result.json` root with real values (unproduced
fields are named in `contract_fields.unpopulated`, never fabricated):

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx \
  --work-dir /app/work --case /input/case.json
```

`build_deck.py` fills the title/body placeholders, leveled bullets, speaker
notes — and **places figure images**: an outline figure with an `image` path is
inserted proportionally into the slide's right half (never stretched or
squashed; `mode: redraw|cite` is kept in the record), and the body placeholder
is narrowed to the left half so text and image never overlap. A missing image
file becomes a labelled text placeholder plus a recorded exception, never a
silent gap. It respects per-slide `layout` overrides and a `min_font_pt` floor,
picks a real body layout (OBJECT/BODY placeholder, not a subtitle), then
re-opens the file to verify slides and notes. It writes
`deck.evidence_map.json`, `deck.summary.json` (with exceptions), and
**`deck.layout_map.json`** — the per-slide master/layout/placeholder
inheritance record that proves the template was actually applied.

### Phase 4 — Deck-wide style via the master theme (when required)

When the task asks to re-style the whole deck (e.g. change the font family),
do it at the theme level so every inheriting placeholder follows — never edit
text boxes one by one:

```bash
python3 scripts/set_theme.py /app/output/deck.pptx \
  --major-font "Georgia" --minor-font "Calibri" --ea-font "Microsoft YaHei" \
  -o theme_change.json
```

The before/after font names in `theme_change.json` are the change record.
Verify with a re-run of `inspect_template.py` (theme_fonts should show the new
fonts).

### Phase 5 — Check batch consistency

```bash
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 \
  -o /app/output/deck_check.json
```

It checks slide count, layout usage, title-geometry consistency per layout, the
font set **against the template's theme fonts** (off-theme fonts = substitution
risk), layouts actually coming from the template, the font-size floor, figure
references, a text-overflow estimate, and **picture/text overlap**. Fix a
failing check only when the fix is one command and budget remains.

### Phase 6 — Export and compare
Render `deck.pdf` (and PNG previews where required) with the office renderer,
then verify the export matches the deck:

```bash
python3 scripts/check_export.py --deck /app/output/deck.pptx \
  --pdf /app/output/deck.pdf -o /app/output/export_check.json
```

It verifies page count = slide count, MediaBox aspect = slide aspect, fonts are
embedded, no pictures were lost, and no text page rendered blank. A failed
check means the export dropped something — record it and, when the fix is cheap
(font embedding, image re-export), redo the export.

### Phase 7 — Original-vs-adapted comparison (audit evidence)

If the case provides a starting deck that you adapted, produce the before/after
record:

```bash
python3 scripts/diff_decks.py --before /app/work/start.pptx \
  --after /app/output/deck.pptx -o /app/output/deck_diff.json
```

It reports the slide-count delta and per-slide changes in layout, title, body
text, notes, pictures, and placeholder geometry, plus the font inventory of
both decks — the verifiable answer to "what did the adaptation change".

### Phase 8 — Deliver under `/app/output`
- `deck.pptx`, `deck.pdf`, `template_report.json`, `deck_check.json`,
  `export_check.json`.
- `deck.evidence_map.json`, `deck.layout_map.json`, `deck.summary.json`.
- `theme_change.json`, `deck_diff.json` (when style adaptation / a starting
  deck was involved).
- `result.json` — `case_id` + `output_contract` fields + `status`, `deck`,
  `template_report`, `deck_check`, `export_check`, `render`, `uncertainty`,
  `exceptions`.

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
  "export_check": "…",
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
- **Figure source missing / bitmap only** → set `mode: cite`; if the image file
  itself is missing, insert a labelled placeholder and record the exception —
  never fake the data and never leave a silent hole.
- **Export drops fonts/images/pages** → `check_export.py` names which; redo the
  export when cheap, otherwise record and deliver with `status: partial`.

## Using the bundled tools

- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/coverage_gate.py --outline <json> --paper <paper.txt> --case <case.json> --task-md <task.md> --out coverage_report.json`
  (requirements coverage, number provenance vs the paper, evidence closure,
  slide-count coverage; runs on the outline before the build)
- `scripts/build_deck.py --outline <json> --template <template.pptx|blank> --output <deck.pptx> --work-dir <dir> [--case case.json]`
  (proportional figure insertion with body narrowing; also writes
  `deck.layout_map.json` — the per-slide inheritance record; `--case` fills
  every output_contract field at the result root)
- `scripts/set_theme.py <deck.pptx> --major-font F --minor-font F --ea-font F -o theme_change.json`
  (deck-wide font management via the master theme)
- `scripts/check_deck.py <deck.pptx> --template-report template_report.json --min-font-pt 14 -o deck_check.json`
  (includes the picture/text overlap check)
- `scripts/check_export.py --deck <deck.pptx> --pdf <deck.pdf> -o export_check.json`
- `scripts/diff_decks.py --before <old.pptx> --after <new.pptx> -o deck_diff.json`
  (original-vs-adapted evidence record)
- Dependency: `python-pptx` (`pip install python-pptx` if missing).

See `examples/minimal_example.md` for a complete call and illustrative output.
