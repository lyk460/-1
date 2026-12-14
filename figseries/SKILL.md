---
name: figure-series-style-unification
description: >-
  Reuses figure assets and unifies visual style across a series of related
  scientific figures. Extracts or defines one shared style spec (palette,
  fonts, stroke widths, object rendering), maps each object to its asset, guides
  an image-generation model to produce every figure with the same style while
  preserving scientific content and layout, then checks SVG consistency and
  emits a reusable style config and asset mapping. Trigger on: unify figure
  style, figure series, consistent figures, reuse figure assets, restyle
  figures, match figure colors and fonts, series illustration style.
---

# Figure Series: Asset Reuse & Style Unification

A series of scientific figures must look like one family — same object
rendering, icons, colors, and fonts — while each figure keeps its own scientific
content, layout orientation, and node counts. This Skill defines the style ONCE
as a machine-readable spec, applies it to every figure (including newly added or
replaced ones), and verifies the result instead of trusting the image model's
output blindly.

## When to use

- The case provides a set of existing or to-be-added figures, object
  descriptions, available assets, a reference figure, or explicit style rules.
- The task asks to unify a figure series and deliver the figures plus a reusable
  asset mapping and style config.

## Hard rules (do not violate)

1. Read the actual input files. Never assume object names, counts, colors, or
   fonts from labels or from the topic's domain.
2. Preserve the scientific content: the objects, their count, layout orientation,
   and any labeled relationships must stay exactly as specified. The Skill only
   unifies style; it never changes the science.
3. One style spec for the whole series. A color or font used for one object type
   in one figure must be the same in every figure.
4. Reuse the provided assets; do not invent or substitute an object that was not
   given. If an asset is missing, report it instead of drawing a guess.
5. Deliver editable SVG (plus a PNG preview where required), not only a raster.
6. Validate, do not assume: run the consistency check and fix violations before
   finishing.
7. Honest status: state what could not be done, what was preserved, and any
   ambiguity. Do not fabricate results or benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the figures to process,
  object descriptions, available assets, reference figure(s), style
  requirements, and the `output_contract`.
- Asset files (SVG icons/objects) and existing figures, as provided.

## Workflow

### Phase 0 — Inventory
List every input (figures, assets, reference) with path and a short description.
Record for each figure: what objects it contains, their count, and the layout
orientation (e.g. left-to-right, top-to-bottom).

### Phase 1 — Define the style spec (once)
Produce `style_config.json` with exactly these fields (see
`templates/style_config_template.json`):

- `palette` — the full set of allowed colors (fills and strokes).
- `fonts` — allowed font families and sizes.
- `stroke_widths` — allowed stroke widths.
- `objects` — for each object type: the asset it maps to, its fill, its stroke,
  and a one-line rendering rule (shape + how it is drawn).
- `layout` — orientation and any global rules (e.g. background, grid).

If a reference figure exists, run the bundled extractor to seed the palette:

```bash
python3 scripts/validate_style.py --extract <reference.svg> -o style_config.json
```

then add the `objects` and `layout` fields from the dictionary. If no reference
exists, build the spec from the case's explicit style rules.

### Phase 2 — Build the asset mapping
Produce `asset_mapping.json`: for each figure, map every required object to its
asset file and confirm the object count. Reuse the same asset wherever the same
object type appears (see `templates/asset_mapping_template.json`).

### Phase 3 — Generate each figure
For every figure, call the image-generation model once with a prompt built from
`templates/figure_prompt_template.md`. The prompt must state, in this order:

1. the style spec (palette hex codes, font family and sizes, stroke widths,
   object rendering rules) verbatim from `style_config.json`;
2. the figure's own content (objects, their count, layout orientation,
   relationships) verbatim from the case;
3. the output requirements (editable SVG, white background, no extra objects,
   no added text).

Keep the content block unchanged across figures; only the per-figure content
varies. Request SVG output; if the model returns a raster, redraw it as SVG
following the same spec and the preserved layout.

### Phase 4 — Validate consistency
Run the checker over the produced SVGs:

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures fig1.svg fig2.svg ...
```

Fix every reported violation (color/font/stroke-width outside the spec), then
re-run until `consistent: true`. Also confirm each figure's object count and
orientation match the inventory — the checker verifies style, you verify content.

### Phase 5 — Write outputs under `/app/output`
- `figures/` — each figure as editable `*.svg` plus a `*.png` preview (when
  required).
- `style_config.json` — the reusable style spec.
- `asset_mapping.json` — the reusable object→asset mapping.
- `result.json` — `case_id` + all `output_contract` fields + `status`,
  `figures`, `style_config`, `asset_mapping`, `uncertainty`, `exceptions`.

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "figures": [],
  "style_config": {},
  "asset_mapping": {},
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Missing asset / missing reference figure** → name it; build the spec from the
  explicit rules; never invent a substitute silently.
- **Ambiguous object mapping** → state the ambiguity and the choice made.
- **Content conflict (a figure must change its science)** → stop and flag; the
  Skill does not alter content.
- **Image model returns raster only** → redraw as SVG following the spec; note
  that a redraw was required.
- **Consistency check fails** → fix and re-run; do not ship `consistent: false`.

## Using the bundled tools

- `scripts/validate_style.py --extract <svg> -o style_config.json`
  seed the palette/fonts/widths from a reference figure.
- `scripts/validate_style.py --style-config style_config.json --figures *.svg`
  check a series; exit code 1 means a violation exists.

See `examples/minimal_example.md` for a complete call and illustrative output.
