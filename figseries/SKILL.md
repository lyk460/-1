---
name: figure-series-style-unification
description: >-
  Reuses figure assets and unifies visual style across a series of related
  scientific figures. Defines one machine-readable style spec (palette, fonts,
  stroke widths, object rendering), maps each object to its asset, generates
  each figure with the image-generation model under one shared style prompt
  (or restyles an existing SVG deterministically in place when one is
  provided), then verifies style consistency and content preservation and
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

## Choose the path per figure (decide BEFORE doing any work)

| Input situation | Path |
|---|---|
| An existing **SVG** figure is provided and only its style must change | **Restyle** it in place (`restyle_figure.py`) — deterministic, keeps structure |
| No figure exists yet, or the input is raster/description-only | **Generate** it with the image model using the shared style prompt, then restyle the SVG output to lock colors/fonts into the spec |

Most cases are generation cases. Do not attempt to restyle a figure that is not
an SVG. Do not regenerate a figure whose SVG already exists and only needs
restyling.

## Hard rules (do not violate)

1. Read the actual input files. Never assume object names, counts, colors, or
   fonts from labels or from the topic's domain.
2. Preserve the scientific content: objects, their count, layout orientation,
   positions, and any labeled relationships stay exactly as specified. The Skill
   only unifies style; it never changes the science.
3. One style spec for the whole series: the same object type uses the same
   color, font and rendering rule in every figure.
4. Reuse the provided assets; do not invent or substitute an object that was not
   given. If an asset is missing, report it instead of drawing a guess.
5. Deliver editable SVG (plus a PNG preview where required), not only a raster.
6. **Save deliverables early**: write each finished figure to `/app/output`
   immediately; checks run at the end and must never crowd out delivery.
7. Honest status: state what could not be done, what was preserved, and any
   ambiguity. Do not fabricate results or benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the figures to process,
  object descriptions, available assets, reference figure(s), style
  requirements, and the `output_contract`.
- Asset files (SVG icons/objects) and existing figures, as provided.

## Workflow

### Phase 0 — Inventory (fast)
List every input with path. For each figure record: objects, their count, layout
orientation, and which path (restyle vs generate) it takes.

### Phase 1 — Style spec (once, for the whole series)
Produce `style_config.json` (template in `templates/style_config_template.json`):
`palette`, `fonts`, `stroke_widths`, `objects` (asset, fill, stroke, rendering
rule per type), `layout`. Seed it from a reference figure if one exists:

```bash
python3 scripts/validate_style.py --extract <reference.svg> -o style_config.json
```

### Phase 2 — Asset mapping
Produce `asset_mapping.json`: per figure, map every object type to its asset
file and expected count (template in `templates/asset_mapping_template.json`).
Add a `selector` substring per object only when the SVG source is under your
control; otherwise omit it (the content check will mark it `not_checked`).

### Phase 3 — Produce every figure
For each figure, follow the path chosen in Phase 0:

**Generate** (default): one image-model call per figure with a prompt from
`templates/figure_prompt_template.md` — Block A (style spec: exact palette hex
codes, fonts, stroke widths, object rules) identical for all figures; Block B
(this figure's objects, counts, orientation, labels) verbatim from the case;
Block C (one figure, white background, no extra objects/text, editable SVG)
identical for all figures. Then run the restyler over the SVG output to lock its
colors/fonts/widths into the spec:

```bash
python3 scripts/restyle_figure.py --restyle <raw.svg> \
  --color-map <color_map.json> --style-config style_config.json \
  -o /app/output/figures/<fig>.svg --report reports/<fig>.restyle.json
```

**Restyle** (existing SVG): same command on the provided SVG. The report records
`structure_preserved: true` — counts, positions and orientation are untouched.

Write each finished SVG to `/app/output/figures/` as soon as it is done.

### Phase 4 — Verify (advisory, once)
Run both checks once, near the end:

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures /app/output/figures/*.svg
python3 scripts/validate_style.py --check-content \
  --asset-mapping asset_mapping.json --figures /app/output/figures/*.svg
```

Fix a violation only when the fix is cheap (a color you forgot to map, an
obviously wrong font). Do NOT loop on fixes and do NOT delete finished figures
because a check failed. Record every unresolved violation in
`result.json.exceptions`/`uncertainty` and deliver what exists.

### Phase 5 — Previews and outputs under `/app/output`
- `figures/` — each `*.svg` plus a `*.png` preview (when required).
- `style_config.json`, `asset_mapping.json`, `color_map.json` — reusable configs.
- `reports/` — restyle reports and the two check reports.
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
- **Image model returns raster only** → deliver the raster plus your best SVG
  redraw; note the redraw in `exceptions`.
- **A check fails and the fix is not cheap** → record it and deliver; never
  trade finished figures for a green check.
- **Budget running low** → deliver finished figures and configs immediately with
  `status: partial`, naming what is missing.

## Using the bundled tools

- `scripts/validate_style.py --extract <svg> -o style_config.json`
  seed palette/fonts/widths from a reference figure.
- `scripts/restyle_figure.py --restyle <svg> --color-map <json> --style-config <json> -o <out.svg> --report <json>`
  deterministic in-place recolor + font/width normalization (structure preserved).
- `scripts/validate_style.py --style-config <json> --figures *.svg`
  style-consistency check; exit code 1 = a violation exists.
- `scripts/validate_style.py --check-content --asset-mapping <json> --figures *.svg`
  object-count preservation check (objects without a selector are `not_checked`).

See `examples/minimal_example.md` for a complete call and illustrative output.
