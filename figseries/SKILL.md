---
name: figure-series-style-unification
description: >-
  Reuses figure assets and unifies visual style across a series of related
  scientific figures by driving an image-generation model with one shared style
  prompt per figure. Defines one machine-readable style spec (palette, fonts,
  stroke widths, object rendering), maps each object to its provided asset,
  generates every figure under that spec so object rendering, icons, colors and
  fonts stay consistent, then verifies both style consistency and content
  preservation and emits a reusable style config and asset mapping. Trigger on:
  unify figure style, figure series, consistent figures, reuse figure assets,
  restyle figures, match figure colors and fonts, series illustration style.
---

# Figure Series: Asset Reuse & Style Unification

A series of scientific figures must look like one family — same object
rendering (画法), icons, colors, and fonts — while each figure keeps its own
scientific content, layout orientation, and node counts. The primary mechanism
is the image-generation model: it is the only tool that can genuinely unify
drawing style across figures. This Skill defines the style ONCE, maps every
object to its provided asset, generates each figure under that shared spec, then
verifies style and content instead of trusting the model's output blindly.

## When to use

- The case provides a set of existing or to-be-added figures, object
  descriptions, available assets, a reference figure, or explicit style rules.
- The task asks to unify a figure series and deliver the figures plus a reusable
  asset mapping and style config.

## Hard rules (do not violate)

1. Read the actual input files. Never assume object names, counts, colors, or
   fonts from labels or from the topic's domain.
2. Preserve the scientific content: objects, their count, layout orientation,
   positions, and any labeled relationships stay exactly as specified. The Skill
   only unifies style; it never changes the science.
3. Generate with the image model; do not settle for attribute-only recolor.
   Unifying 画法 (how an object is drawn) requires the model to redraw it — a
   script that only changes fill/font/stroke cannot unify rendering style.
4. One style spec for the whole series: the same object type uses the same
   color, font and rendering rule in every figure.
5. Reuse the provided assets; do not invent or substitute an object that was not
   given. If an asset is missing, report it instead of drawing a guess.
6. Deliver editable SVG (plus a PNG preview where required), not only a raster.
7. **Deliver actually generated files, never suggestions**: every required
   figure must end as a real SVG (or PNG) file under `/app/output`. A prompt,
   plan, or text description alone does not satisfy a figure slot. If budget
   runs out before a figure is generated, record it as `partial` with its id
   named — that is honest delivery, not a fake. Only never present a prompt or
   text as if it were a generated figure.
8. **Save deliverables early**: write each finished figure to `/app/output`
   immediately; verification runs after generation and must never crowd out
   delivery.
9. Honest status: state what could not be done, what was preserved, and any
   ambiguity. Do not fabricate results or benchmark scores.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the figures to process,
  object descriptions, available assets, reference figure(s), style
  requirements, and the `output_contract`.
- Asset files (SVG icons/objects) and existing figures, as provided.

## Workflow

### Phase 0 — Inventory and contract
List every input with path. For each figure record: the objects it contains,
their count, the layout orientation, and the assets each object maps to. If a
figure exists as an SVG or raster, read it here to extract this inventory — it
is the content source for generation, not a file to restyle.

**Read the `output_contract` from `/input/case.json` now.** Write down every
mandatory field name it declares (and whether a PNG preview is required). This
is the delivery checklist for Phase 5 — a missing mandatory field loses points
even if every figure is correct.

### Phase 1 — Style spec (once, for the whole series)
Produce `style_config.json` (template in `templates/style_config_template.json`):
`palette`, `fonts`, `stroke_widths`, `objects` (asset, fill, stroke, stroke
width, rendering rule per type), `layout`. Seed it from a reference figure if
one exists:

```bash
python3 scripts/validate_style.py --extract <reference.svg> -o style_config.json
```

then complete the `objects` and `layout` fields from the case's style rules.
Otherwise build the whole spec from the case's explicit rules.

### Phase 2 — Asset mapping
Produce `asset_mapping.json` (template in `templates/asset_mapping_template.json`):
per figure, map every object type to its asset file and expected `count`. Add a
`selector` substring per object only when the generated SVG's structure is under
your control (e.g. `class="node"`); the post-generation content check uses it to
mechanically confirm the count. Omit it when unknown — the check will mark it
`not_checked` instead of guessing.

### Phase 3 — Generate every figure with the image model (the one path)
For **every** figure — including one that already exists as an SVG or raster —
call the image-generation model once. Work in two steps so the whole series
hangs off one confirmed style anchor.

**Step 3a — Generate the anchor figure first.** Pick the figure that best
represents the series (the first one, or the one with the most object types).
Call the image model once with the three-block prompt below, then check its
style immediately:

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures /app/output/figures/<anchor>.svg
```

If the anchor has off-spec colors/fonts/widths, fix them cheaply with
`restyle_figure.py` (below) or regenerate the anchor **once**. Do not generate
the rest until the anchor matches the spec — an unconfirmed anchor multiplies
its drift into every later figure.

**Step 3b — Generate the remaining figures against the anchor.** For every
other figure, call the image model once with the same three-block prompt, and
**pass the confirmed anchor SVG as the reference image** so the model reproduces
its rendering style. Each figure keeps its own Block B (content) but must match
the anchor's drawing style, palette, fonts, and stroke widths.

For both steps, the three prompt blocks are:

- **Block A — style spec** (identical across the series): exact palette hex
  codes, font family and sizes, stroke widths, and the per-object rendering
  rules, verbatim from `style_config.json`.
- **Block B — content** (this figure only): the objects, their count, layout
  orientation, relationships and labels, verbatim from the case/Phase 0. For
  each object type, state which provided asset it must use **and describe that
  asset's exact shape/icon/color/meaning verbatim from the case** — the model
  must reproduce the provided asset, not invent a similar object. If the case
  provides the asset as an SVG icon, mirror its geometry; never substitute a
  look-alike.
- **Block C — output constraints** (identical across the series): one figure
  only, plain white background, use only Block A's palette/fonts, no extra
  objects or text, keep count/order/orientation, return editable SVG. For
  non-anchor figures, add: match the drawing style, palette, fonts and stroke
  widths of the attached reference figure.

Between any two figures, only Block B changes: Block A and Block C are
byte-identical across the series. If the style itself must change, edit
`style_config.json` (Block A) and regenerate **all** figures from the same
spec — never restyle one figure with a different Block A, or the series drifts
apart.

Regenerate existing figures too: recolor alone cannot unify 画法. The existing
figure supplies the content for Block B; the model redraws it in the series
style.

After the model returns SVG, if it is structurally right but carries a few
off-spec colors/fonts/widths, lock them deterministically (a cheap fix, not a
regeneration):

```bash
python3 scripts/restyle_figure.py --restyle <raw.svg> \
  --color-map <color_map.json> --style-config style_config.json \
  -o /app/output/figures/<fig>.svg --report reports/<fig>.restyle.json
```

Write each finished SVG to `/app/output/figures/` as soon as it is done.

### Phase 4 — Verify (style + content, fix cheap violations once)
Run both checks after generation:

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures /app/output/figures/*.svg
python3 scripts/validate_style.py --check-content \
  --asset-mapping asset_mapping.json --figures /app/output/figures/*.svg
```

Fix a violation only when the fix is cheap (an unmapped color you can recolor via
`restyle_figure.py`, an obviously wrong font) and re-verify once. Do NOT
regenerate on loop and do NOT delete a finished figure because a check failed.
Record every unresolved violation in `result.json.exceptions`/`uncertainty` and
deliver what exists.

### Phase 5 — Previews and outputs under `/app/output`
- `figures/` — each `*.svg` plus a `*.png` preview. Produce the PNG when the
  case's `output_contract` or task text requires it; when in doubt, produce it
  — an extra PNG is harmless, a missing required PNG loses points.
- `style_config.json`, `asset_mapping.json`, `color_map.json` — reusable configs.
- `reports/` — restyle reports and the two check reports.
- `result.json` — `case_id` + every mandatory field from the Phase 0 checklist +
  `status`, `figures`, `style_config`, `asset_mapping`, `uncertainty`,
  `exceptions`.

**Before delivering, re-check the Phase 0 contract checklist field by field.**
Every mandatory `output_contract` field must be present in `result.json` with a
real value (not `null` and not an empty placeholder). Add any missing field now;
do not deliver a `result.json` that omits a mandatory field.

Also confirm each figure id from `asset_mapping.json` has a real generated file
under `/app/output/figures/`. A missing figure is either generated now or
recorded in `result.json` as `partial` with its id named — never silently
omitted.

## Output contract

The case's `output_contract` (from `/input/case.json`) is authoritative: read it
in Phase 0 and fill **every** field it declares. The default below is only for
cases that declare no contract — document that you used it:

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

## Drift fix table (跑偏原因与修法)

When a generated figure drifts from the series, use this table instead of
repeatedly re-rolling the model. Fix one cause at a time, then re-check that
single figure.

| Drift symptom | Likely cause | Fix |
|---|---|---|
| 画法/形状变化 (an object is drawn differently) | The model lost the rendering rule | Regenerate that figure with the anchor SVG as the reference image; re-assert the object's `rule` from `style_config.json` verbatim in Block A |
| 配色漂移 (palette wanders) | Colors described loosely | Re-state the exact hex codes in Block A; if the structure is correct, lock colors with `restyle_figure.py` |
| 字体/字号漂移 | Font described loosely | Re-state the exact `fonts` (family + sizes) in Block A |
| 多了对象/图标/文字 (extra objects or text) | Model filled gaps | Re-assert Block B's exact object list and count; add "no extra objects, symbols, or text" |
| 少了对象 (missing objects) | Model dropped a required object | Re-assert Block B's count and the asset each object must use |
| 风格整体漂移（如变光滑 3D）| Style words leaked into Block B | Remove style words from Block B — keep them only in Block A |
| 对象大小/比例变化 | No scale cue | Add a relative-size cue to Block B (e.g. "X is twice the height of Y") |

If a fix is not cheap, do not loop: record the drift in
`result.json.exceptions` and deliver the figure as-is.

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
- `scripts/validate_style.py --style-config <json> --figures *.svg`
  post-generation style-consistency check; exit 1 = a violation exists.
- `scripts/validate_style.py --check-content --asset-mapping <json> --figures *.svg`
  post-generation object-count preservation check (objects without a selector
  are `not_checked`).
- `scripts/restyle_figure.py --restyle <svg> --color-map <json> --style-config <json> -o <out.svg> --report <json>`
  optional post-generation color/font/width lock for a figure whose structure is
  already correct — a cheap fix, never a substitute for generation.

See `examples/minimal_example.md` for a complete call and illustrative output.
