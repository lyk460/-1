---
name: academic-deck-generate-edit
description: >-
  Generates and iteratively edits an academic presentation deck: builds page
  structure from paper material, applies content edits (compress, expand, change
  audience or language) while keeping terminology and numbers consistent with
  the source, inserts figures with a redraw-vs-cite decision, versions every
  revision with per-slide diffs and rollback, and fills a PowerPoint template
  with an editable result plus a rendered preview. Trigger on: generate slides,
  edit a deck, academic PPT, revise presentation, deck iteration, version
  slides, compress or translate slides, change slide audience.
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

## Workflow

### Phase 0 — Inventory
Discover the actual inputs by structure, not by guessing paths:

```bash
python3 scripts/discover.py --root /input --out /app/work/discovery.json
```

`found` → use directly; `ambiguous` → choose explicitly (never guess);
`not_found` → degrade honestly per `next_action` (no template → built-in
blank layouts + exception; no starting deck → build new; no paper → numbers
audit degrades to not_checked). Then list the material, template, constraints
(audience/time/slide count), and the edit instruction (compress / expand /
audience / language / figure list). Record the source's figure/table
structure.

### Phase 1 — Generate the outline (v1)
Read the material, extract the main line (problem / method / key results /
limitations), and write `deck_outline.json` (see
`templates/deck_outline_template.json`). One claim per slide; every slide carries:

- `role` — its narrative role (`hook / background / method / results /
  conclusion / limitations / references`). The role sequence must follow the
  argument, not the paper's paragraph order.
- `title` — an **action title**: a complete sentence stating the takeaway, not a
  topic label. Ghost-deck test: reading only the titles in order must retell the
  whole argument; if it does not, fix the outline before building.
- `bullets` — short phrases; every number in them must come from the source text
  (you will verify this with the numbers audit in Phase 4).
- `evidence` — paper location (figure/table/section/page); `build_deck.py` prints
  it as a small citation line at the bottom of the slide itself, not only in the
  side evidence map.
- `notes` — speaker notes (transition, emphasis, backup detail), distinct from
  the bullets.

Put figures on the pages that argue with them; mark each figure `mode: "redraw"`
(you have the data) or `mode: "cite"` (use the original image).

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
title/claim/bullets/notes/**figures**/evidence). Review the diff before
proceeding — it is the audit trail for "what did this edit actually change".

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
placeholder plus a recorded exception), and speaker notes. It picks a real body
layout (OBJECT/BODY placeholder), respects per-slide `layout` overrides and
`min_font_pt`, then re-opens the file to verify slides, notes, and that **no
notes merely repeat the bullets** (`notes_distinct_from_bullets`). It writes
`deck.evidence_map.json`, `deck.summary.json`, and `deck.layout_map.json` — the
per-slide master/layout/placeholder inheritance record.

### Phase 4 — Export and check
Extract the source material's text (e.g. `pdftotext` on the paper PDF, or the
text file directly) to `/app/work/material.txt`, render a PDF preview with the
office renderer, then verify deck, numbers, and export:

```bash
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 \
  --material /app/work/material.txt -o /app/output/deck_check.json
python3 scripts/check_export.py --deck /app/output/deck.pptx \
  --pdf /app/output/deck.pdf -o /app/output/export_check.json
python3 scripts/scan_placeholders.py --deck /app/output/deck.pptx \
  --json /app/output/placeholder_scan.json
```

`check_deck.py`: overflow estimate, fonts on theme, layouts from the template,
font-size floor, and the **numbers audit** — every numeric token on each slide
is looked up in the source text; unmatched tokens are listed per slide in
`numbers_unmatched` (potential typo, memory-rounding, or fabrication). Review
every unmatched number: fix it, re-locate the source and add it to `evidence`,
or justify a derived value in the notes. `check_export.py`: PDF pages = slides,
aspect unchanged, fonts embedded, no pictures lost, no blank text page.
`scan_placeholders.py` is a **hard gate**: any residual lorem / TODO / TBD /
`[insert]` / `<placeholder>` / 待填写-style text in slides, tables or notes is
named per slide — replace it with real content or delete it and re-run;
**never deliver a deck with placeholder residue** (deliver `partial` with the
hit list if you cannot fix it in budget). If a page broke, fix the outline and
re-commit (so the fix is versioned too).

### Phase 5 — Iterate and roll back
For each round, commit a new version. To undo a bad edit:

```bash
python3 scripts/deck_workspace.py -w /app/work/deck_ws rollback --to v1
```

`log` lists the whole history; `diff --from v1 --to v2` shows exactly what
changed. The current version is always `/app/work/deck_ws/current.json`.

### Phase 6 — Deliver under `/app/output`
- `deck.pptx` — editable deck (current version); `deck.pdf` — rendered preview.
- `deck.evidence_map.json` — per-slide source locations;
  `deck.layout_map.json` — per-slide template inheritance record;
  `deck.summary.json` — slide/notes/evidence coverage + checks;
  `placeholder_scan.json` — the hard-gate result.
- `template_report.json`, `deck_check.json`, `export_check.json`;
  `versions/`, `diffs/`, `history.json` — the iteration record.
- `result.json` — `case_id` + every field the case's `output_contract`
  declares (each with a real value, re-checked field by field) + `status`,
  `deck`, `evidence_map`, `versions`, `render`, `uncertainty`, `exceptions`.
  When no contract is declared, use exactly these fields and say so.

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

- `scripts/deck_workspace.py` — versioning: `init`, `commit`, `diff`, `rollback`, `log`
  (per-slide diff covers title/claim/bullets/notes/figures/evidence).
- `scripts/discover.py --root /input --out discovery.json`
  (structural discovery of template / starting deck / paper; ambiguous → choose
  explicitly, not_found → honest degradation).
- `scripts/inspect_template.py <template.pptx> -o template_report.json`
- `scripts/build_deck.py --outline <json> --template <template.pptx|blank> --output <deck.pptx> --work-dir <dir>`
  (proportional figure insertion; per-slide citation line rendered on the slide;
  role sequence and ghost-deck titles recorded in the summary; flags notes that
  repeat bullets)
- `scripts/check_deck.py <deck.pptx> --template-report template_report.json --min-font-pt 14 [--material material.txt] -o deck_check.json`
  (`--material` enables the numbers audit: unmatched slide numbers listed per slide)
- `scripts/check_export.py --deck <deck.pptx> --pdf <deck.pdf> -o export_check.json`
- `scripts/scan_placeholders.py --deck <deck.pptx> --json placeholder_scan.json`
  (hard gate: residual lorem/TODO/TBD/[insert]/待填写 etc. named per slide)
- Dependencies: `python-pptx` (`pip install python-pptx` if missing).

See `examples/minimal_example.md` for a complete call and illustrative output.
