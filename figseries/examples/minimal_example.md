# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 0. Read the contract and lock the content

Read `/input/case.json`: note the `output_contract` mandatory fields (and
whether a PNG preview is required), copy the `preserve` values verbatim into
`preserve.json`, and per figure list the objects, counts, labels and values
(the lock list).

## 1. Build the style spec

From the case's style file / explicit rules (or seed from a reference figure):

```bash
python3 scripts/validate_style.py --extract reference.svg -o style_config.json
```

## 2. Asset mapping

`asset_mapping.json`: per figure, object type → asset + expected `count` +
optional `selector` (omit when unknown — the check reports `not_checked`).

## 3. Restyle every source SVG deterministically (main path)

Propose the color map, review it semantically, then apply per figure:

```bash
python3 scripts/restyle_figure.py --restyle inputs/series/series_a.svg \
  --style-config style_config.json --suggest-map
# -> { "suggested_color_map": { "#e74c3c": "#ff7f0e", ... } }

python3 scripts/restyle_figure.py --restyle inputs/series/series_a.svg \
  --color-map color_map.json --style-config style_config.json \
  --preserve preserve.json \
  -o /app/output/figures/series_a.svg --report reports/series_a.restyle.json
# -> { "nodes_before": 8, "nodes_after": 8, "structure_preserved": true,
#      "preserve_guard": { "passed": true, "text_elements_before": 3, ... } }
```

Exit 2 = a text or preserve value went missing — inspect the named item.

(Only for a figure with no SVG source: call the image model once with the
three-block prompt — style spec as Block A, the figure's content as Block B,
output constraints as Block C — and mark `model_edit_tested: true` after
verifying the returned figure. See the drift-fix table in SKILL.md if the
model output drifts.)

## 4. Verify with measured values

```bash
python3 scripts/validate_style.py --verification \
  --style-config style_config.json --preserve preserve.json \
  --asset-mapping asset_mapping.json \
  --figures /app/output/figures/*.svg -o /app/output/verification.json
# -> { "status": "ok", "n_checks": 7, "n_fail": 0, "checks": [
#      { "check": "font_set_equal_across_figures", "status": "pass", "measured": ... },
#      { "check": "preserve_values_verbatim", "status": "pass", ... } ] }
```

## 5. Previews and delivery

```bash
python3 scripts/render_preview.py --figures /app/output/figures/*.svg \
  --out-dir /app/output/figures --report reports/previews.json
# -> { "status": "ok", "renderers_available": ["chrome"], "previews": [
#      { "figure": "series_a.svg", "exit_code": 0, "png_sha256": "..." } ] }
```

Exit 3 = no renderer available: keep the SVGs, record the limitation in
`result.json.uncertainty`; never fake a PNG.

`result.json`: `case_id` + every mandatory contract field + `status`,
`figures` (with per-figure `model_edit_tested`), `style_config`,
`asset_mapping`, `verification`, `uncertainty`, `exceptions`. Before
delivering, re-read and re-parse it: every mandatory field present with a real
value, every referenced file exists.
