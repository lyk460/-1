# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 0. Read the contract first

Read `/input/case.json`, note the `output_contract`'s mandatory fields (and
whether a PNG preview is required), and list them as the delivery checklist.

## 1. Seed the style spec from a reference figure

```bash
python3 scripts/validate_style.py --extract reference.svg -o style_config.json
```

Then complete `objects` (asset/fill/stroke/rule per object type) and `layout`.

## 2. Author the asset mapping and (optionally) the color map

`asset_mapping.json`: per figure, object type → asset + expected `count` +
optional `selector`. `color_map.json` maps any off-spec color the model may
produce to its series color (used only for cheap post-generation fixes).

## 3. Generate every figure (anchor first, then the rest)

**Anchor first.** Pick one figure to represent the series, call the image model
once with the three-block prompt, then check its style immediately:

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures figures/fig1.svg
```

Fix off-spec colors cheaply or regenerate the anchor once; do not proceed until
it matches the spec.

**Then the rest, against the anchor.** For every other figure, call the image
model once with the same three-block prompt, attaching the confirmed anchor SVG
as the reference image so the model reproduces its style:

- Block A: style spec (palette/fonts/widths/rendering rules) — identical series-wide
- Block B: this figure's objects, counts, orientation, labels, and which asset
  each object uses — verbatim from the case
- Block C: one figure, white background, spec colors only, no extra objects/text,
  editable SVG + "match the style of the attached reference figure" — identical series-wide

Existing figures are read for their content (Block B), then regenerated so their
画法 joins the series — attribute recolor alone cannot unify drawing style.

If the returned SVG is structurally right but has a few off-spec colors, lock
them deterministically (a cheap fix, never the main mechanism):

```bash
python3 scripts/restyle_figure.py --restyle raw_fig1.svg \
  --color-map color_map.json --style-config style_config.json \
  -o figures/fig1.svg --report reports/fig1.restyle.json
# -> { "nodes_before": 4, "nodes_after": 4, "structure_preserved": true, ... }
```

## 4. Verify (style + content), fix cheap violations once

```bash
python3 scripts/validate_style.py --style-config style_config.json --figures figures/*.svg
# -> { "violations": [], "consistent": true }

python3 scripts/validate_style.py --check-content \
  --asset-mapping asset_mapping.json --figures figures/*.svg
# -> { "objects": [{ "object": "node", "expected": 2, "matched": 2, "pass": true }],
#      "content_preserved": true }
```

Fix only cheap violations (an unmapped color); record unresolved ones in
`result.json.exceptions` — never delete finished figures to satisfy a check.
When a figure drifts, consult the SKILL's drift-fix table (跑偏原因与修法)
and fix one cause at a time instead of re-rolling the model repeatedly.

## 5. Deliver

`figures/*.svg` + PNG previews, `style_config.json`, `asset_mapping.json`,
`color_map.json`, `reports/`, and `result.json` with `case_id`, `status`,
`figures`, `style_config`, `asset_mapping`, `uncertainty`, `exceptions`.

Before finishing, re-check the Step 0 contract checklist field by field: every
mandatory `output_contract` field must be present in `result.json` with a real
value. Add any missing field now.

The prompt proves the model was driven by one shared style + the correct
materials; the two checks prove the series is style-consistent and the content
counts still match.
