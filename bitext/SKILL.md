---
name: figure-text-correction-bilingual
description: >-
  Corrects text labels in scientific figures and produces Chinese / English /
  bilingual versions: verifies spelling, numbers, units and scientific symbols
  against a given correct-text or CN-EN correspondence table, applies typesetting
  rules (line breaks, font sizes, spacing, no occlusion), and preserves the
  original graphics and logical relations. Trigger on: fix figure labels,
  correct typos in a figure, bilingual figure, Chinese-English labels, unit or
  symbol notation, relabel a figure, figure text typesetting.
---

# Figure Text Correction & Bilingual Typesetting

Fixes the text inside scientific figures without touching the science. It uses
the given correct text (or a confirmed CN-EN correspondence table) to repair
spelling, numbers, units and scientific symbols, typesets the labels so they are
clear and uncluttered, and produces the exact language version the case asks for
(Chinese, English, or bilingual) — never a version the task did not request.

## When to use

- The case provides an original figure, the target labels and their positions or
  the objects they point to, the correct text or a CN-EN table, and the required
  output language version.
- The task asks to correct labels / symbols / units, or to make a bilingual
  version.

## Hard rules (do not violate)

1. Read the actual figure and the given text table. Never guess the spelling,
   symbol, unit, or translation from the topic's domain.
2. Use the provided correct text verbatim. Do not re-translate scientific terms
   yourself, and do not shorten a label by deleting a scientific qualifier.
3. Language version is a hard requirement: if the case says keep it English,
   keep it English even if the task prompt is written in Chinese. Produce only
   the requested version(s), never extra unrequested languages.
4. Preserve everything that is not a target label: graphics, colors, arrows,
   relationships, and non-target text stay exactly as they were.
5. Numbers and units must be exact: keep the numeric value; fix only the unit
   notation (e.g. `ug/ml` -> `µg/mL`, `m2` -> `m²`, `p<0.05` -> `p < 0.05`).
6. Typeset clearly: no text overlap, no crowding, no occlusion of key graphics;
   use line breaks for long labels; keep font sizes balanced.
7. Verify, do not assume: run the label checker and fix every mismatch before
   finishing.
8. Honest status: report what was corrected, what was kept, and any ambiguity.
   Do not fabricate results.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the original figure, the
  target labels + positions/objects, the correct text or CN-EN table, the
  required language version, font requirements, and the `output_contract`.
- The original figure file (SVG or raster) and the text table.

## Workflow

### Phase 0 — Inventory
List the figure, the target labels with their positions, the correct text per
label, the required language version, and any unit/symbol corrections. Note
which labels must stay unchanged.

### Phase 1 — Build the label table
Write `label_table.json` (see `templates/label_table_template.json`): for each
label, `id`, `position`, `original`, `correct_zh`, `correct_en`, and the
`language`. Add a `units` and `symbols` section for unit/symbol-only fixes.

### Phase 2 — Check symbols and units
Apply these notation rules to every corrected label:

- Units: number then a space then unit; correct Greek/SI symbols (`µ`, `°C`,
  `mol·L⁻¹`); superscript/subscript for powers and charges (`m²`, `Ca²⁺`,
  `CO₂`).
- Statistics: `p < 0.05`, not `p<0.05`; keep the exact number.
- Symbols: use the case's given symbol; do not replace `α` with "alpha" or drop
  a superscript.

### Phase 3 — Generate the corrected figure
Call the image-generation model with a prompt that states, in this order:

1. the original figure to edit and the instruction to change ONLY the target
   labels;
2. the label corrections verbatim (original -> corrected, per language);
3. the typesetting rules (see `templates/typesetting_rules.md`);
4. the output constraint: preserve all graphics/colors/relations, output the
   required language version only, return editable SVG.

For a bilingual version, put the primary language first and the secondary
language smaller (see the typesetting rules). For a raster-only model, redraw the
labels as SVG following the same rules and the preserved layout.

### Phase 4 — Verify labels
Run the checker over the produced SVG:

```bash
python3 scripts/verify_labels.py --svg figure.svg --label-table label_table.json
```

It reports per-label accuracy, leftover typos, and unexpected text. Fix every
`ok: false` and every `leftover_typos` entry, then re-run until `consistent: true`.

### Phase 5 — Write outputs under `/app/output`
- `figures/` — the corrected figure(s) in the required language version (SVG, plus
  a PNG preview when required).
- `label_verification.json` — the machine-readable label check result.
- `label_table.json` — the reusable correction table.
- `result.json` — `case_id` + all `output_contract` fields + `status`,
  `figures`, `label_verification`, `uncertainty`, `exceptions`.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "figures": [],
  "label_verification": {},
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Ambiguous translation** → use the given table; never invent a term.
- **A label has no given correct text** → leave it unchanged and note it.
- **Long label overflows** → wrap at a word boundary; do not shrink below the
  minimum font size or delete a qualifier.
- **Occlusion risk** → move the label to clear space and add/keep a leader line;
  never cover a key graphic.
- **Raster-only model output** → redraw as SVG; note that a redraw was required.
- **Verification fails** → fix and re-run; do not ship `consistent: false`.

## Using the bundled tool

- `scripts/verify_labels.py --svg figure.svg --label-table label_table.json`
  checks accuracy, language version, leftover typos, and unexpected text;
  exit code 1 means a mismatch exists.

See `examples/minimal_example.md` for a complete call and illustrative output.
