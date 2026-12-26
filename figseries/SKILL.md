---
name: figure-series-style-unification
description: >-
  Reuses figure assets and unifies visual style across a series of related
  scientific figures. When source figures exist as SVG, restyles them
  deterministically in place (palette, fonts, stroke widths) so scientific
  content, text and geometry survive byte-exact and cross-figure style sets
  match mechanically; falls back to image-model generation only for genuinely
  new raster content with no SVG source. Verifies style-set equality, content
  preservation and declared preserve values with measured values, renders PNG
  previews with a real SVG renderer, and emits a reusable style config and
  asset mapping. Trigger on: unify figure style, figure series, consistent
  figures, reuse figure assets, restyle figures, match figure colors and
  fonts, series illustration style.
---

# Figure Series: Asset Reuse & Style Unification

A series of scientific figures must look like one family — same object
rendering, icons, colors, and fonts — while each figure keeps its scientific
content byte-exact. The main path is **deterministic in-place restyle** of the
provided SVGs: editing style attributes only never moves a node, drops a label
or rewrites "37 °C", and makes cross-figure color/font/stroke sets equal by
construction. The image model is used only when a figure must be created or
replaced and no SVG source exists.

## When to use

- The case provides existing figures (SVG/raster), available assets, a
  reference style or explicit style rules, and asks to unify the series and
  deliver the figures plus a reusable style config and asset mapping.

## Hard rules (do not violate)

1. Read the actual input files — `case.json` (figures, objects, `style`,
   `preserve`, `output_contract`), `task.md`, the figure SVGs, the style file.
2. Preserve the scientific content exactly: objects, counts, positions,
   orientation, labels, and every declared `preserve` value stays verbatim.
3. Source SVGs are restyled deterministically, never regenerated. The image
   model is only for content with no SVG source.
4. One style spec for the whole series: same object type → same color, font
   and rendering rule in every figure.
5. Reuse the provided assets; never invent or substitute an object. A missing
   asset is reported, not guessed.
6. Deliver editable SVG plus a real-renderer PNG preview, actually produced —
   never a prompt, a suggestion, or a raster re-drawn with an image library.
7. Save each finished figure to `/app/output` immediately; budget short →
   `partial` with the missing item named; never fabricate results or scores.

## Workflow

### Phase 0 — Inventory, lock, contract
- List every input. Per figure record: objects, counts, layout orientation,
  text labels and values (this is the **lock list** — extraction from the SVG
  is mechanical, transcription from raster is manual and marked uncertain).
- Copy the case's `preserve` values verbatim into `preserve.json`
  (list of strings).
- **Read the `output_contract` now** and list every mandatory field; it is the
  Phase 5 delivery checklist. A missing mandatory field loses points even if
  every figure is correct.

### Phase 1 — Style spec
Produce `style_config.json` (template: `templates/style_config_template.json`):
`palette`, `fonts` (families plus `font-size:<n>` levels), `stroke_widths`,
`objects`, `layout`. Sources, in priority order: the case's style file /
explicit rules > a reference figure via
`python3 scripts/validate_style.py --extract <ref.svg> -o style_config.json`.

### Phase 2 — Asset mapping
Produce `asset_mapping.json` (template: `templates/asset_mapping_template.json`):
per figure, map every object type to its asset file and expected `count`; add
a `selector` substring only when the SVG structure is under your control, else
leave it out (`not_checked`, never guessed).

### Phase 3 — Restyle every figure deterministically (main path)

1. Propose the old→new color map mechanically, then review it semantically
   (which old color plays which role in the target palette):

   ```bash
   python3 scripts/restyle_figure.py --restyle <source.svg> \
     --style-config style_config.json --suggest-map
   ```

2. Apply per figure (style attributes only — geometry and text untouched):

   ```bash
   python3 scripts/restyle_figure.py --restyle <source.svg> \
     --color-map color_map.json --style-config style_config.json \
     --preserve preserve.json \
     -o /app/output/figures/<fig>.svg --report reports/<fig>.restyle.json
   ```

   Exit 2 means a text element or preserve value went missing — stop and
   inspect the named item instead of continuing.

3. A figure that exists only as raster and must be unified: restyle is
   impossible. Only here (and for genuinely new figures) call the image
   model once, with the confirmed style as Block A, the figure's content as
   Block B, output constraints as Block C (see the drift table below), and set
   `model_edit_tested: true` for that figure after verifying its output;
   deliver it alongside the restyled SVGs and name the mixed provenance in
   `result.json`.

### Phase 4 — Verify with measured values

```bash
python3 scripts/validate_style.py --verification \
  --style-config style_config.json --preserve preserve.json \
  --asset-mapping asset_mapping.json \
  --figures /app/output/figures/*.svg -o /app/output/verification.json
```

Checks (each with measured values): fill/stroke/font/stroke-width/canvas sets
EQUAL across figures; every preserve value verbatim; object counts per the
mapping. Fix only cheap violations once (adjust the color map and re-run the
restyle for that figure); never loop, never delete a finished figure; record
unresolved items in `result.json.exceptions`.

### Phase 5 — Previews and delivery
- Render previews from the final SVGs:

  ```bash
  python3 scripts/render_preview.py --figures /app/output/figures/*.svg \
    --out-dir /app/output/figures --report reports/previews.json
  ```

  Exit 3 = no renderer available → keep the SVGs, record the limitation in
  `result.json.uncertainty`; do NOT fake a PNG.
- Outputs: `figures/*.svg|png`, `style_config.json`, `asset_mapping.json`,
  `color_map.json`, `verification.json`, `reports/`, `result.json`.
- `result.json`: `case_id` + every mandatory contract field + `status`,
  `figures` (with per-figure `model_edit_tested`), `style_config`,
  `asset_mapping`, `verification`, `uncertainty`, `exceptions`. **Fill the
  contract's own field names** — e.g. if the contract declares `style_spec`,
  `asset_map`, `verification`, `summary`, then `style_spec` carries the
  style_config content, `asset_map` the mapping, `verification` the
  verification.json content, and `summary` a short factual summary of what was
  unified and preserved. **Before delivering, re-read and re-parse
  `result.json`**: every mandatory field present with a real value, every
  referenced file exists.

## Drift fix table (image-model fallback branch only)

Fix one cause at a time, then re-check that single figure; do not re-roll.

| Drift symptom | Fix |
|---|---|
| 画法/形状变化 | regenerate with a confirmed-style SVG as the reference image; re-assert the object's rule verbatim in Block A |
| 配色/字体漂移 | exact hex codes and font family+sizes in Block A |
| 多了/少了对象或文字 | re-assert Block B's exact object list and count; add "no extra objects, symbols, or text" |
| 文字/数值漂移 | do NOT accept: restore the locked texts by editing the SVG `<text>` elements deterministically, or regenerate once |
| 风格整体漂移（如变 3D）| remove style words from Block B; keep them only in Block A |
| 对象大小/比例变化 | add a relative-size cue to Block B ("X is twice the height of Y") |

## Exception handling

- Missing asset / ambiguous color mapping → name it; build the spec from
  explicit rules; state the choice made; never invent silently.
- Content conflict (a figure must change its science) → stop and flag.
- Restyle parse failure on a source SVG → deliver the source as-is, mark the
  figure `partial`, name the parse error.

See `examples/minimal_example.md` for a complete call and illustrative output.
