# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Input (synthetic)

An SVG figure with two misspelled labels:

- `before.svg`: `recetpor` (should be `receptor`), `concentraion` (should be
  `concentration`); required language: English.

## 2. Label table (`label_table.json`)

```json
{
  "schema_version": "1.0", "case_id": "example-case", "language": "en",
  "labels": [
    {"id": "L1", "position": "top-left", "original": "recetpor",
     "correct_en": "receptor", "correct_zh": "受体"},
    {"id": "L2", "position": "bottom", "original": "concentraion",
     "correct_en": "concentration", "correct_zh": "浓度"}
  ]
}
```

## 3. Correct and typeset the figure

Call the image-generation model with the correction table verbatim and the
typesetting rules (`templates/typesetting_rules.md`), changing only the two
target labels, keeping all graphics, and returning editable SVG.

## 4. Verify

```bash
python3 scripts/verify_labels.py --svg after.svg --label-table label_table.json
```

`before.svg` reports `ok: false` with `leftover_typos: [recetpor, concentraion]`
and exit code 1; `after.svg` reports `consistent: true` and exit code 0.

## 5. Outputs

- `figures/after.svg` (editable) + PNG preview.
- `label_verification.json` (the check result).
- `label_table.json` (reusable correction table).
- `result.json` (`case_id`, `status`, `figures`, `label_verification`,
  `uncertainty`, `exceptions`).
