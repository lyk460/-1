---
name: paper-to-academic-deck
description: >-
  Converts a research paper into a page-level, narratable, editable academic
  presentation: extracts the paper's main line (problem, method, results,
  limitations), designs one-claim-per-slide structure, maps every page back to
  its paper figure/table/section, generates speaker notes distinct from the page
  text, fills a PowerPoint template, and records evidence mapping and render
  checks. Trigger on: paper to slides, make a talk deck, academic presentation,
  turn paper into PPT, research presentation, talk slides, seminar deck.
---

# Paper → Academic Deck

A paper is a continuous narrative; a talk is a page-level argument: one claim
per slide, each claim anchored to a figure, table, or conclusion in the paper,
arranged so it can be spoken in the given time and opened in the given template.
This Skill does that structural rewrite — it does not summarize-for-you, does
not design figures, and does not polish prose.

## When to use

- The case provides a paper (PDF) or research material, a target template
  (PPTX with master/layouts), and constraints (audience, time, slide count).
- The task asks for an editable deck plus speaker notes and an evidence map.

## Hard rules (do not violate)

1. Read the actual paper and template. Never assume content, figure numbers, or
   units from the title or the topic's domain.
2. The deck follows the paper's own contribution, not the paper's paragraph
   order. Distinguish the main conclusion from supporting detail.
3. Every page maps to a real figure, table, formula, section, or page of the
   paper. Do not cite a figure that does not exist, and do not pass off a
   schematic as experimental data.
4. Copy numbers, units, and method names exactly. Never "improve" a value while
   moving it to a slide.
5. One claim per slide; rewrite long paragraphs into speakable phrases; keep the
   information density within the slide count.
6. Speaker notes are not a repeat of the slide text: they give transitions,
   emphasis, and backup evidence for questions.
7. Respect the template: fill its placeholders, keep its fonts/colors/footer,
   and do not overflow or shrink text below a readable size.
8. Produce editable source + a rendered preview, and a change record so the deck
   can be rebuilt. Do not fabricate content, state, or benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the paper path, the
  template path, audience/time/slide-count constraints, and the `output_contract`.
- The paper (PDF) and the template (PPTX).

## Delivery order and budget (read before starting)

The runtime budget is limited (about 64 model requests / 900 s). Deliver in
this order and stop adding steps when budget runs short:

1. **Core deliverables first** — `deck.pptx`, `deck.evidence_map.json`,
   `deck.summary.json`, and `result.json`. These alone constitute a valid,
   honest deliverable.
2. **Then the preview** — export `deck.pdf` with the office renderer.
3. **Checks last, advisory only** — `template_report.json`, `deck_check.json`,
   `export_check.json`. A failed check is recorded in `result.json.exceptions`;
   it never blocks, deletes, or rewrites a finished deliverable, and it never
   triggers a fix loop. Fix something only when the fix is one command and
   budget remains.

Never sacrifice a finished core deliverable for a green check.

## Workflow

### Phase 0 — Inventory
List the paper, template, and constraints (audience, time, slide count). Record
the paper's section/figure/table structure as you read it.

### Phase 1 — Extract the main line
Read the paper (use the provided pdf-text tool; OCR only for image-only pages).
Write a narrative skeleton with exactly four beats: **problem**, **method**,
**key results**, **limitations**. Mark which items are main conclusions and
which are supporting detail.

### Phase 2 — Design the page structure
Write `deck_outline.json` (see `templates/deck_outline_template.json`). One
claim per slide; bullets are short phrases (not copied paragraphs); keep the
slide count within the constraint. Put figures/tables on the pages that argue
with them, never as decoration.

### Phase 3 — Attach evidence
For every slide, fill `evidence` with the paper location (figure/table/section/
page) and, where useful, the exact quote. Fill `figures` with the paper's own
number and caption — do not renumber.

### Phase 4 — Inspect the template and build the deck

```bash
python3 scripts/inspect_template.py /app/work/template.pptx -o template_report.json
python3 scripts/build_deck.py --outline deck_outline.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx \
  --work-dir /app/work
```

If the template argument is `blank`, a default deck is created. The script fills
titles, leveled bullets, **figure images** (an outline figure with an `image`
path is inserted proportionally — never stretched; a missing image becomes a
labelled placeholder plus a recorded exception), and speaker notes. It picks a
real body layout (OBJECT/BODY placeholder, not a subtitle), respects per-slide
`layout` overrides and `min_font_pt`, then re-opens the file to verify the
declared slides and notes are present **and that no notes merely repeat the
slide's bullets** (`notes_distinct_from_bullets`). It also writes
`deck.evidence_map.json`, `deck.summary.json`, and `deck.layout_map.json` — the
per-slide master/layout/placeholder inheritance record.

### Phase 5 — Speaker notes
Write `notes` for each slide: the transition from the previous slide, what to
emphasize, and one backup fact for Q&A. Never paste the bullet text — the
builder flags any slide where notes equal bullets.

### Phase 6 — Render and check
Export a PDF preview with the office renderer, then verify deck and export —
both checks are advisory (see "Delivery order and budget"):

```bash
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 -o /app/output/deck_check.json
python3 scripts/check_export.py --deck /app/output/deck.pptx \
  --pdf /app/output/deck.pdf -o /app/output/export_check.json
```

`check_deck.py`: no text overflow (estimate), fonts on the template theme,
layouts from the template, font-size floor, page count. `check_export.py`:
PDF pages = slides, aspect unchanged, fonts embedded, no pictures lost, no
blank text page. Record failures in `result.json.exceptions`; re-run build_deck
only for a one-command fix with budget to spare.

### Phase 7 — Deliver under `/app/output`
- `deck.pptx` — the editable deck.
- `deck.pdf` — the rendered preview.
- `deck.evidence_map.json` — per-slide paper locations.
- `deck.layout_map.json` — per-slide template inheritance record.
- `deck.summary.json` — slide/notes/evidence coverage + checks.
- `template_report.json`, `deck_check.json`, `export_check.json`.
- `result.json` — `case_id` + `output_contract` fields + `status`, `deck`,
  `evidence_map`, `render`, `uncertainty`, `exceptions`.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "deck": "…",
  "evidence_map": "…",
  "render": "…",
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Figure/table cannot be extracted (image-only, encrypted PDF)** → cite the
  number and location; note that the image was not embedded; do not draw a fake.
- **Template has too few placeholders** → use the closest layout and record the
  deviation; never overwrite the master.
- **Long title / dense slide** → split or shorten to phrases; do not shrink below
  the minimum font size.
- **Font missing** → use the template's font; if unavailable, record the
  substitution.
- **Slide count over the limit** → merge supporting detail into notes, not onto
  extra slides.
- **Render fails** → keep the editable source and report the failure honestly.

## Using the bundled tools

- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/build_deck.py --outline deck_outline.json --template <template.pptx|blank> --output <deck.pptx> --work-dir <dir>`
  (also writes `deck.layout_map.json` and flags notes that repeat bullets)
- `scripts/check_deck.py <deck.pptx> --template-report template_report.json --min-font-pt 14 -o deck_check.json`
- `scripts/check_export.py --deck <deck.pptx> --pdf <deck.pdf> -o export_check.json`
- Dependency: `python-pptx`. If it is not installed, run `pip install python-pptx`
  once before building; the script reports a clear error if the module is missing.

See `examples/minimal_example.md` for a complete call and illustrative output.
