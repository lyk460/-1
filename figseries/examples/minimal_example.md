# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Input (synthetic)

A three-figure series about a cell + antibody, with a reference figure `fig1.svg`:

- `fig1.svg` (reference): cell (fill `#F2F2F2`, stroke `#404040`), nucleus (fill
  `#0072B2`), antibody (fill `#E69F00`), label text `Arial` 10pt.
- `fig2.svg`: same objects, different arrangement (should be restyled to match).
- `fig3.svg`: same objects but nucleus drawn in `#FF0000` (a style violation).

## 2. Extract the style spec from the reference

```bash
python3 scripts/validate_style.py --extract fig1.svg -o style_config.json
```

yields a `style_config.json` with:

```json
{
  "schema_version": "1.0",
  "palette": ["#000000", "#0072b2", "#404040", "#e69f00", "#f2f2f2", "#ffffff"],
  "fonts": ["Arial", "font-size:10"],
  "stroke_widths": [1.0, 1.2],
  "source": "fig1.svg"
}
```

Then add the `objects` and `layout` fields (cell/nucleus/antibody rendering rules
and asset references) from the case dictionary.

## 3. Generate / restyle each figure

Call the image-generation model with `templates/figure_prompt_template.md` filled
in — Block A (style) identical for all three figures, Block B (content) per
figure with its object count and orientation preserved.

## 4. Check consistency

```bash
python3 scripts/validate_style.py --style-config style_config.json \
  --figures fig1.svg fig2.svg fig3.svg
```

`fig1` + `fig2` report `consistent: true`; `fig3` reports the violation
`color not in palette: #ff0000`, which is then fixed by recoloring the nucleus to
`#0072B2` and re-running the check.

## 5. Outputs

- `figures/*.svg` (editable) + `*.png` previews.
- `style_config.json` (reusable spec).
- `asset_mapping.json` (object → asset, per figure).
- `result.json` (`case_id`, `status`, `figures`, `style_config`, `asset_mapping`,
  `uncertainty`, `exceptions`).

A new figure added later reuses the same `style_config.json`, the same prompt
Block A, and the same checker — so the series stays one family.
