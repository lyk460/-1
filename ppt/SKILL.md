---
name: paper-to-academic-deck
description: >-
  Converts a research paper into a page-level, narratable, editable academic
  presentation: extracts the paper's main line (problem, method, results,
  limitations), designs one-claim-per-slide structure, maps every page back to
  its paper figure/table/section, generates speaker notes distinct from the page
  text, fills a PowerPoint template with proportional figure placement, and
  records per-slide evidence and template-inheritance mapping. Trigger on:
  paper to slides, make a talk deck, academic presentation, turn paper into
  PPT, research presentation, talk slides, seminar deck.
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
   emphasis, and backup evidence for questions. The builder flags any slide
   whose notes merely repeat its bullets.
7. Respect the template: fill its placeholders, keep its fonts/colors/footer,
   and do not overflow or shrink text below a readable size.
8. Produce editable source + a rendered preview, and an evidence record so the
   deck can be rebuilt and audited. Do not fabricate content, state, or
   benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the paper path, the
  template path, audience/time/slide-count constraints, and the `output_contract`.
- The paper (PDF) and the template (PPTX).

## Budget rule (read before starting — non-negotiable)

The runtime budget is limited (about 64 model requests / 900 s). Spend it on
the graded core — reading the paper and extracting the main line — not on tool
churn.

1. **Exactly one mandatory script run per case**: `build_deck.py`. It produces
   the deck plus `deck.evidence_map.json`, `deck.layout_map.json`, and
   `deck.summary.json` in one call, and its summary carries the machine checks
   that matter (slide count, notes present and distinct from bullets,
   exceptions).
2. A PDF preview is nice-to-have; render it once if the office renderer is
   reachable, and skip it if that would risk the core deliverable.
3. The three check scripts (`inspect_template.py`, `check_deck.py`,
   `check_export.py`) are in the package for optional post-delivery auditing.
   **Run them only when the core deliverables are already written and budget
   clearly remains.** They never block, delete, or rewrite a finished
   deliverable; a failed check is recorded in `result.json.exceptions` and
   never triggers a fix loop.

Never sacrifice a finished core deliverable for a green check.

## Workflow

### Phase 0 — Inventory
List the paper, template, and constraints (audience, time, slide count). Record
the paper's section/figure/table structure as you read it.

### Phase 1 — Extract the main line
Read the paper (use the provided pdf-text tool; OCR only for image-only pages).
Write a narrative skeleton with exactly four beats: **problem**, **method**,
**key results**, **limitations**. Mark which items are main conclusions and
which are supporting detail. This is the graded core — spend the reading
budget here.

### Phase 2 — Design the page structure
Write `deck_outline.json` (see `templates/deck_outline_template.json`). One
claim per slide; bullets are short phrases (not copied paragraphs); keep the
slide count within the constraint. Put figures/tables on the pages that argue
with them, never as decoration. For a figure you can place from an image file,
set `"image": "figs/fig3.png"`; otherwise leave `image` unset and the builder
emits a labelled text reference.

### Phase 3 — Attach evidence and speaker notes
For every slide, fill `evidence` with the paper location (figure/table/section/
page) and, where useful, the exact quote. Fill `figures` with the paper's own
number and caption — do not renumber. Write `notes` for each slide: the
transition from the previous slide, what to emphasize, and one backup fact for
Q&A. Never paste the bullet text.

### Phase 4 — Build the deck (the only mandatory script run)

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx \
  --work-dir /app/work
```

If the template argument is `blank`, a default deck is created. The script:

- fills titles and leveled bullets into a real body layout (OBJECT/BODY
  placeholder, never a subtitle);
- inserts figure images **proportionally** (never stretched); a missing image
  becomes a labelled placeholder plus a recorded exception;
- when an image is placed, narrows the body placeholder so text and image do
  not overlap;
- writes speaker notes, then re-opens the file and verifies slides and notes
  are present and that no notes merely repeat the bullets
  (`notes_distinct_from_bullets`);
- writes `deck.evidence_map.json` (per-slide paper locations),
  `deck.layout_map.json` (per-slide master/layout/placeholder inheritance),
  and `deck.summary.json` (coverage + checks + exceptions).

### Phase 5 — Coverage gate (before any export)

`check_deck.py` answers "is what is on the slides true?"; the coverage gate
answers the complementary question the task also asks: "is everything that was
asked for actually on the slides, with a source?". Extract the paper text
(`pdftotext` or copy the text file) to `/app/work/paper.txt`, then:

```bash
python3 scripts/coverage_gate.py --outline deck_outline.json \
  --paper /app/work/paper.txt --case /input/case.json \
  --task-md /input/task.md --out /app/output/coverage_report.json
```

Four checks: every requirement in case.json / task.md is answered by some
slide (token overlap, named per requirement); every non-trivial number on the
slides appears in the paper text (a number the paper does not contain is a
fabrication, typo, or memory-rounding — fix it or remove it); every slide
carries a located evidence entry; every placed figure has matching evidence.
Any hard gap (exit 1) must be fixed in the outline and re-built before
delivery — a deck that leaves a stated requirement unanswered loses points no
matter how good its slides look.

### Phase 6 — Preview (optional, once)
Export `deck.pdf` with the office renderer if it is reachable. If the render
fails, keep the editable deck and record the failure — do not loop.

### Phase 7 — Deliver under `/app/output`
- `deck.pptx` — the editable deck.
- `deck.pdf` — the rendered preview (when produced).
- `deck.evidence_map.json` — per-slide paper locations.
- `deck.layout_map.json` — per-slide template inheritance record.
- `deck.summary.json` — slide/notes/evidence coverage + checks + exceptions.
- `coverage_report.json` — the coverage gate result (must be clean or every
  gap explained in `exceptions`).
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

**Mandatory (once per case):**

```bash
python3 scripts/coverage_gate.py --outline deck_outline.json \
  --paper /app/work/paper.txt --case /input/case.json \
  --task-md /input/task.md --out /app/output/coverage_report.json
python3 scripts/build_deck.py --outline deck_outline.json \
  --template <template.pptx|blank> --output <deck.pptx> --work-dir <dir>
```

`coverage_gate.py` runs on the outline (no pptx needed, cheap): requirements
coverage, number provenance against the paper text, evidence closure. Fix
hard gaps in the outline, then build.

Dependency: `python-pptx`. If it is not installed, run `pip install
python-pptx` once before building; the script reports a clear error if the
module is missing.

**Optional post-delivery audit (only when the core is already delivered and
budget clearly remains — see Budget rule):**

- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/check_deck.py <deck.pptx> --template-report template_report.json --min-font-pt 14 -o deck_check.json`
- `scripts/check_export.py --deck <deck.pptx> --pdf <deck.pdf> -o export_check.json`

See `examples/minimal_example.md` for a complete call and illustrative output.
