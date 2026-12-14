---
name: figure-series-style-unification
description: >-
  Reuses figure assets and unifies visual style across a series of related
  scientific figures. Defines one machine-readable style spec (palette, fonts,
  stroke widths, object rendering), maps each object to its asset, restyles
  existing figures deterministically in place (recolor + font + stroke-width, no
  structural change) so scientific content, node counts, positions and
  orientation are preserved by construction, generates missing figures from a
  prompt template, then verifies both style consistency and content preservation
  and emits a reusable style config and asset mapping. Trigger on: unify figure
  style, figure series, consistent figures, reuse figure assets, restyle
  figures, match figure colors and fonts, series illustration style.
---

# Figure Series: Asset Reuse & Style Unification

A series of scientific figures must look like one family — same object
rendering, icons, colors, and fonts — while each figure keeps its own scientific
content, layout orientation, and node counts. The reliable way to do this is NOT
to ask the image model to redraw each figure (that silently changes counts,
positions, or colors); it is to **edit the existing SVG in place**: change only
the presentation attributes and leave the structure untouched. This Skill defines
the style once, applies it deterministically, and verifies both the style and the
content instead of trusting the image model's output blindly.

## When to use

- The case provides a set of existing or to-be-added figures, object
  descriptions, available assets, a reference figure, or explicit style rules.
- The task asks to unify a figure series and deliver the figures plus a reusable
  asset mapping and style config.

## Hard rules (do not violate)

1. Read the actual input files. Never assume object names, counts, colors, or
   fonts from labels or from the topic's domain.
2. Preserve the scientific content: objects, their count, layout orientation,
   positions, and any labeled relationships must stay exactly as specified. The
   Skill only unifies style; it never changes the science.
3. Prefer in-place restyle over redraw. For an existing SVG, recolor and
   normalize attributes; do not regenerate the structure. Redraw only when no
   existing figure exists.
4. One style spec for the whole series. A color or font used for one object type
   in one figure must be the same in every figure.
5. Reuse the provided assets; do not invent or substitute an object that was not
   given. If an asset is missing, report it instead of drawing a guess.
6. Deliver editable SVG (plus a PNG preview where required), not only a raster.
7. Validate, do not assume: run the style check AND the content check and fix
   violations before finishing.
8. Honest status: state what could not be done, what was preserved, and any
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
  and a one-line rendering rule.
- `layout` — orientation and global rules (background, grid).

If a reference figure exists, seed the palette/fonts/widths:

```bash
python3 scripts/validate_style.py --extract <reference.svg> -o style_config.json
```

then add the `objects` and `layout` fields. Otherwise build the spec from the
case's explicit style rules.

### Phase 2 — Build the asset mapping
Produce `asset_mapping.json`: for each figure, map every required object type to
its asset file, and record the expected `count` and a `selector` (a short
substring that identifies that object in the SVG, e.g. `class="node"`). The
selector lets the content check verify the count mechanically
(see `templates/asset_mapping_template.json`).

### Phase 3 — Restyle or generate each figure
For a figure that already exists as SVG, restyle it **in place**:

```bash
python3 scripts/restyle_figure.py --restyle <fig.svg> \
  --color-map <color_map.json> --style-config style_config.json \
  -o figures/<fig>.svg --report reports/<fig>.restyle.json
```

`color_map.json` maps each old color to its new series color (author it from the
case's style rules; template in `templates/color_map_template.json`). The
restyler recolors fills/strokes, normalizes font family/size and stroke widths,
and leaves every element, count, position and orientation unchanged — the report
records `structure_preserved: true`.

For a figure that must be newly created, generate it with the image model using
`templates/figure_prompt_template.md`, then run the same restyler over the result
so its colors/fonts/widths are pulled into the spec deterministically.

Where the case provides an asset SVG that must replace a drawn object, inline or
reference that asset at the object's position (content-preserving); the content
check below confirms the object count still matches.

### Phase 4 — Validate style and content
Run BOTH checks:

```bash
# style: every color/font/width is in the spec
python3 scripts/validate_style.py --style-config style_config.json \
  --figures figures/*.svg

# content: object counts and orientation match the mapping
python3 scripts/validate_style.py --check-content \
  --asset-mapping asset_mapping.json --figures figures/*.svg
```

Fix every reported violation (recolor, re-normalize, or correct a substituted
asset), then re-run until `consistent: true` and `content_preserved: true`.

### Phase 5 — Render previews
Produce a PNG preview for each SVG with the available renderer (SVG→PNG). Keep
the SVG as the editable source of truth.

### Phase 6 — Write outputs under `/app/output`
- `figures/` — each figure as editable `*.svg` plus a `*.png` preview.
- `style_config.json`, `asset_mapping.json`, `color_map.json` — reusable configs.
- `reports/` — per-figure restyle reports and the two check reports.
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

- **Missing asset / reference figure** → name it; build the spec from explicit
  rules; never invent a substitute silently.
- **Ambiguous object mapping** → state the ambiguity and the choice made.
- **Content conflict (a figure must change its science)** → stop and flag; the
  Skill does not alter content.
- **Image model returns raster only** → redraw as SVG following the spec, then
  restyle deterministically; note that a redraw was required.
- **An unmapped color remains after restyle** → add it to the color map or the
  palette and re-run; do not ship `consistent: false`.
- **Style/content check fails** → fix and re-run; do not ship a failing report.

## Using the bundled tools

- `scripts/validate_style.py --extract <svg> -o style_config.json`
  seed the palette/fonts/widths from a reference figure.
- `scripts/restyle_figure.py --restyle <svg> --color-map <json> --style-config <json> -o <out.svg> --report <json>`
  deterministic in-place recolor + font/width normalization.
- `scripts/validate_style.py --style-config <json> --figures *.svg`
  style-consistency check; exit code 1 = a violation exists.
- `scripts/validate_style.py --check-content --asset-mapping <json> --figures *.svg`
  object-count/orientation preservation check; exit code 1 = a mismatch.

See `examples/minimal_example.md` for a complete call and illustrative output.
