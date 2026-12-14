# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Seed the style spec from a reference figure

```bash
python3 scripts/validate_style.py --extract reference.svg -o style_config.json
```

Then add `objects` (fill/stroke/rule per object type) and `layout` by hand.

## 2. Author the color map from the case's style rules

```json
{ "#ff0000": "#0072b2", "#00ff00": "#e69f00" }
```

## 3. Restyle an existing figure in place

```bash
python3 scripts/restyle_figure.py --restyle fig1.svg \
  --color-map color_map.json --style-config style_config.json \
  -o figures/fig1.svg --report reports/fig1.restyle.json
```

Illustrative report:

```json
{ "nodes_before": 4, "nodes_after": 4, "structure_preserved": true,
  "recolored_attributes": 2, "font_family_normalized": 1,
  "font_size_normalized": 1, "stroke_width_normalized": 2,
  "unmapped_colors": ["#000000"] }
```

## 4. Verify style and content

```bash
python3 scripts/validate_style.py --style-config style_config.json --figures figures/*.svg
# -> { "violations": [], "consistent": true }

python3 scripts/validate_style.py --check-content \
  --asset-mapping asset_mapping.json --figures figures/*.svg
# -> { "objects": [{ "object": "node", "expected": 2, "matched": 2, "pass": true }],
#      "content_preserved": true }
```

## 5. Deliver

`figures/*.svg` + PNG previews, `style_config.json`, `asset_mapping.json`,
`color_map.json`, `reports/`, and `result.json` with `case_id`, `status`,
`figures`, `style_config`, `asset_mapping`, `uncertainty`, `exceptions`.

The restyle report proves the structure was preserved; the two checks prove the
series is style-consistent and the content counts still match.
