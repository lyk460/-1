---
name: academic-deck-generate-edit
description: >-
  Generates and iteratively edits an academic presentation deck: builds page
  structure from paper material, applies content edits (compress, expand, change
  audience or language) while keeping terminology and numbers consistent with
  the source, versions every revision with per-slide diffs and rollback, and
  fills a PowerPoint template with an editable result plus a rendered preview.
  Trigger on: generate slides, edit a deck, academic PPT, revise presentation,
  deck iteration, version slides, compress or translate slides, change slide
  audience.
---

# Academic Deck Generation & Editing

Turning one set of research material into a deck is a repeated, high-frequency
job (group meeting, proposal, defense, review). The hard part is not pasting
paragraphs into pages but curating and reordering: which results earn their own
slide, how few method bullets are enough, which figure comes first, and how to
edit one slide without breaking the master or losing the previous version. This
Skill covers that whole cycle — generate, edit, insert figures, iterate with
versioning, and export — while keeping every page traceable to the source.

## When to use

- The case provides paper/research material, a template (PPTX), and constraints
  (audience, time, slide count), and asks to generate or edit an academic deck.
- The task involves iterating on a deck: compress/expand, change audience,
  change language, insert figures, or roll back a bad edit.

## Hard rules (do not violate)

1. Read the actual paper, data tables, and template. Never assume numbers,
   figure numbers, units, or the template's placeholders.
2. Page numbers, values, units, and terminology must match the source exactly.
   Never "round from memory" or rename a method.
3. One claim per slide; the deck follows the source's contribution, not its
   paragraph order.
4. Distinguish figures you may redraw from data (say so) and figures you must
   cite as the original image. Never pass off a placeholder or an invented
   curve as a data figure.
5. Editing one slide must not change the master or other slides. Apply edits
   page-by-page and verify.
6. Every revision is versioned; keep a per-slide diff, a change reason, and the
   ability to roll back.
7. Respect the template (placeholders, fonts, colors, footer); do not overflow
   or shrink below a readable size; export a rendered preview.
8. Honest status: name what could not be done and do not fabricate content,
   state, or benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, material path, template
  path, audience/time/slide-count, the edit instruction (if any), and the
  `output_contract`.
- The paper/research material and the template.

## Budget rule (read before starting — non-negotiable)

The runtime budget is limited (about 64 model requests / 900 s). Spend it on
the graded core — reading the material and writing a correct outline — not on
tool churn. The mandatory flow below is exactly five tool calls per case:

1. `deck_workspace.py init` and `commit` (versioning, one call each)
2. `inspect_template.py` (template structure)
3. `build_deck.py` (deck + evidence/layout/summary in one call)
4. `check_deck.py` (layout/theme/font/overlap)
5. `check_export.py` (export consistency)

plus one optional PDF preview render. Every other bundled tool is
**demand-driven**: run it only when the case's task text explicitly asks for
that capability (see "Demand-driven tools"). Checks are advisory: a failed
check is recorded in `result.json.exceptions`; it never blocks, deletes, or
rewrites a finished deliverable, and it never triggers a fix loop.

Never sacrifice a finished core deliverable for a green check.

## Workflow

### Phase 0 — Inventory
List the material, template, constraints, and the edit instruction (compress /
expand / audience / language / figure list). Record the source's figure/table
structure.

### Phase 1 — Generate the outline (v1)
Read the material, extract the main line (problem / method / key results /
limitations), and write `deck_outline.json` (see
`templates/deck_outline_template.json`). One claim per slide; bullets are short
phrases; every slide carries `evidence` (paper location) and `notes`. Put figures
on the pages that argue with them; mark each figure `mode: "redraw"` (you have
the data) or `mode: "cite"` (use the original image).

Initialize the version workspace:

```bash
python3 scripts/deck_workspace.py -w /app/work/deck_ws init --outline deck_outline.json
```

### Phase 2 — Apply content edits
Read the edit instruction. For compress / expand / change-audience / change-
language, rewrite ONLY the affected slides in the outline; keep numbers, units,
and terminology identical to the source. Write the edited outline and commit it:

```bash
python3 scripts/deck_workspace.py -w /app/work/deck_ws commit \
  --outline deck_outline_v2.json --message "compress s1, change audience to reviewers"
```

The commit produces a per-slide diff (added/removed slides, changed
title/claim/bullets/notes/**figures**/evidence) plus advisory completeness
warnings (missing evidence/notes). Review the diff before proceeding — it is
the audit trail for "what did this edit actually change".

### Phase 3 — Inspect the template and build the deck

```bash
python3 scripts/inspect_template.py /app/work/template.pptx -o template_report.json
python3 scripts/build_deck.py --outline deck_outline_v2.json \
  --template /app/work/template.pptx --output /app/output/deck.pptx \
  --work-dir /app/work
```

`--template blank` creates a default deck. The script fills titles, leveled
bullets, **figure images** (an outline figure with an `image` path is inserted
proportionally — never stretched; a missing image becomes a labelled
placeholder plus a recorded exception), and speaker notes. When the layout
provides a PICTURE placeholder it is filled through the placeholder API;
otherwise the image goes to the right half and the body text is narrowed to
the left so text and image never overlap. It picks a real body layout
(OBJECT/BODY placeholder; a PICTURE placeholder is never mistaken for the text
body), respects per-slide `layout` overrides and `min_font_pt`, then re-opens
the file to verify slides, notes, and that **no notes merely repeat the
bullets** (`notes_distinct_from_bullets`). It writes `deck.evidence_map.json`,
`deck.summary.json`, and `deck.layout_map.json` — the per-slide
master/layout/placeholder inheritance record.

### Phase 4 — Export and check
Render a PDF preview with the office renderer (once), then verify deck and
export — both checks are advisory (see "Budget rule"):

```bash
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 -o /app/output/deck_check.json
python3 scripts/check_export.py --deck /app/output/deck.pptx \
  --pdf /app/output/deck.pdf -o /app/output/export_check.json
```

`check_deck.py`: overflow estimate, fonts on theme, layouts from the template,
font-size floor, **picture/text overlap**. `check_export.py`: PDF pages =
slides, aspect unchanged, fonts embedded, no pictures lost, no blank text page.
Record failures in `result.json.exceptions`; if a fix is one command, apply it
and re-commit so the fix is versioned too.

### Phase 5 — Iterate and roll back
For each round, commit a new version. To undo a bad edit:

```bash
python3 scripts/deck_workspace.py -w /app/work/deck_ws rollback --to v1
```

`log` lists the whole history; `diff --from v1 --to v2` shows exactly what
changed. The current version is always `/app/work/deck_ws/current.json`.

### Phase 6 — Deliver under `/app/output`
- `deck.pptx` — editable deck (current version).
- `deck.pdf` — rendered preview.
- `deck.evidence_map.json` — per-slide source locations.
- `deck.layout_map.json` — per-slide template inheritance record.
- `deck.summary.json` — slide/notes/evidence coverage + checks.
- `template_report.json`, `deck_check.json`, `export_check.json`.
- `versions/`, `diffs/`, `history.json` — the iteration record.
- `result.json` — `case_id` + `output_contract` fields + `status`, `deck`,
  `evidence_map`, `versions`, `render`, `uncertainty`, `exceptions`.

## Demand-driven tools (run only when the case explicitly asks)

These tools stay in the package for the capabilities they add, but they are
NOT part of the mandatory flow. Invoke the matching tool only when the case's
task text asks for that capability, and skip it when budget is tight:

- **Whole-deck re-style** (e.g. "change the deck's font family"): re-style at
  the theme level, not text box by text box:
  `python3 scripts/set_theme.py /app/output/deck.pptx --major-font "Georgia"
  --minor-font "Calibri" -o /app/output/theme_change.json`
- **Redrawn figure** (an outline figure marked `mode: "redraw"` whose source
  data file is provided): re-render it to match the deck instead of pasting a
  bitmap: `python3 scripts/redraw_figure.py --data series.csv --chart bar
  --x group --y accuracy,baseline --title "Accuracy by group" --ylabel "score"
  --out /app/work/fig3.png --font "Calibri" --dpi 300`. `--y` accepts a comma
  list (grouped bars / multiple lines). A missing column or non-numeric value
  fails with a named error — fall back to `mode: cite` with the original
  image. Never invent data to redraw.
- **Starting deck provided** (the case gives a deck to adapt): produce the
  deck-level before/after record:
  `python3 scripts/diff_decks.py --before /app/work/start.pptx
  --after /app/output/deck.pptx -o /app/output/deck_diff.json`
- **Edit-fidelity audit** (post-delivery, budget permitting, after an outline
  edit that changed bullet content): `python3 scripts/check_edit.py --before
  deck_outline.json --after deck_outline_v2.json -o
  /app/output/edit_check.json` names any dropped number or unit (e.g. "0.92"
  disappeared while compressing) per slide; numbers added during the edit are
  listed for review — they must come from the source.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "deck": "…",
  "evidence_map": "…",
  "versions": "…",
  "render": "…",
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Figure is a bitmap / cannot be redrawn** → set `mode: "cite"` and use the
  original image; never fake the data. If the image file itself is missing,
  insert a labelled placeholder and record the exception — no silent hole.
- **Template has too few placeholders** → use the closest layout and record the
  deviation.
- **A slide overflows / font missing** → split/shorten; keep the template font;
  record the substitution.
- **Edit changes the wrong slide** → check the diff; roll back and re-apply.
- **Export drops fonts/images/pages** → `check_export.py` names which; redo the
  export when cheap, otherwise record and deliver with `status: partial`.
- **Render fails** → keep the editable source and report the failure.
- **Slide count over the limit** → move supporting detail into notes.

## Using the bundled tools

**Mandatory (per case):**

- `scripts/deck_workspace.py` — versioning: `init`, `commit`, `diff`, `rollback`, `log`
  (per-slide diff covers title/claim/bullets/notes/figures/evidence; commit adds
  advisory completeness warnings)
- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/build_deck.py --outline <json> --template <template.pptx|blank> --output <deck.pptx> --work-dir <dir>`
  (PICTURE-placeholder fill or right-half fallback with body narrowing;
  notes-echo check; also writes `deck.layout_map.json`)
- `scripts/check_deck.py <deck.pptx> --template-report template_report.json --min-font-pt 14 -o deck_check.json`
  (includes the picture/text overlap check)
- `scripts/check_export.py --deck <deck.pptx> --pdf <deck.pdf> -o export_check.json`

**Demand-driven (only when the case explicitly asks — see that section):**

- `scripts/set_theme.py <deck.pptx> --major-font F --minor-font F --ea-font F -o theme_change.json`
- `scripts/redraw_figure.py --data <csv> --chart bar|line --x <col> --y <col[,col]> --out <png>`
- `scripts/diff_decks.py --before <old.pptx> --after <new.pptx> -o deck_diff.json`
- `scripts/check_edit.py --before <v1.json> --after <v2.json> -o edit_check.json`

Dependencies: `python-pptx` (`pip install python-pptx` if missing);
`matplotlib` for `redraw_figure.py` (only when redrawing is requested).

See `examples/minimal_example.md` for a complete call and illustrative output.
