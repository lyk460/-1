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

### Phase 4 — Build the deck

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx
```

If the template argument is `blank`, a default deck is created. The script fills
titles, leveled bullets, figure references, and speaker notes, then re-opens the
file to verify the declared slides and notes are present. It also writes
`deck.evidence_map.json` and `deck.summary.json`.

### Phase 5 — Speaker notes
Write `notes` for each slide: the transition from the previous slide, what to
emphasize, and one backup fact for Q&A. Never paste the bullet text.

### Phase 6 — Render and check
Export a PDF preview with the office renderer. Check: no text overflow, no
clipped figures, fonts intact, page count matches. Re-run build_deck after any
fix; keep a change record.

### Phase 7 — Deliver under `/app/output`
- `deck.pptx` — the editable deck.
- `deck.pdf` — the rendered preview.
- `deck.evidence_map.json` — per-slide paper locations.
- `deck.summary.json` — slide/notes/evidence coverage + checks.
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

## Using the bundled tool

- `scripts/build_deck.py --outline deck_outline.json --template <template.pptx|blank> --output <deck.pptx>`
- Dependency: `python-pptx`. If it is not installed, run `pip install python-pptx`
  once before building; the script reports a clear error if the module is missing.

See `examples/minimal_example.md` for a complete call and illustrative output.
