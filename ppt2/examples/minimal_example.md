# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Input

Paper material with Introduction / Methods / Results (Fig. 3: F1 0.80 -> 0.92) /
Discussion; template `template.pptx`; constraints 10 slides, 12 minutes. Edit
instruction: "compress the problem slide; change audience to reviewers".

## 2. Generate and version

```bash
python3 scripts/deck_workspace.py -w deck_ws init --outline deck_outline.json
```

`deck_outline.json` has one claim per slide, evidence (paper locations), figure
references with `mode: redraw|cite` and an optional `image` path, and speaker
notes.

## 3. Apply the edit and commit

The agent rewrites only the affected slides (keeps numbers/units identical),
writes `deck_outline_v2.json`, then:

```bash
python3 scripts/deck_workspace.py -w deck_ws commit \
  --outline deck_outline_v2.json --message "compress s1, audience->reviewers"
python3 scripts/check_edit.py --before deck_outline.json \
  --after deck_outline_v2.json -o edit_check.json
```

The commit returns a per-slide diff covering title/claim/bullets/notes/
**figures**/evidence plus advisory completeness warnings. `check_edit.py`
verifies numbers and units survived the edit — a dropped "0.92" is named per
slide and fails the check.

## 4. Redraw figures from data (when `mode: redraw`)

```bash
python3 scripts/redraw_figure.py --data series.csv --chart bar \
  --x group --y accuracy,baseline --title "Accuracy by group" \
  --ylabel "score" --out /app/work/fig3.png --font "Calibri" --dpi 300
```

A missing column or non-numeric value fails with a named error — fall back to
`mode: cite` with the original image.

## 5. Inspect template, build, verify

```bash
python3 scripts/inspect_template.py template.pptx -o template_report.json
python3 scripts/build_deck.py --outline deck_outline_v2.json \
  --template template.pptx --output /app/output/deck.pptx --work-dir /app/work
python3 scripts/check_deck.py /app/output/deck.pptx \
  --template-report template_report.json --min-font-pt 14 -o deck_check.json
python3 scripts/check_export.py --deck /app/output/deck.pptx --pdf /app/output/deck.pdf \
  -o export_check.json
```

A figure with an `image` path fills the layout's PICTURE placeholder when one
exists (placeholder API), otherwise it is inserted proportionally into the
right half while the body text narrows to the left — text and image never
overlap. `deck.summary.json` flags notes that merely repeat bullets;
`deck.layout_map.json` records the per-slide master/layout inheritance. To
re-style the whole deck, use `set_theme.py` at the theme level; with a starting
deck, `diff_decks.py` produces the original-vs-adapted record.

## 5. Iterate / roll back

```bash
python3 scripts/deck_workspace.py -w deck_ws diff --from v1 --to v2
python3 scripts/deck_workspace.py -w deck_ws rollback --to v1   # undo a bad edit
python3 scripts/deck_workspace.py -w deck_ws log
```

## 6. Outputs

- `deck.pptx`, `deck.pdf`, `deck.evidence_map.json`, `deck.layout_map.json`,
  `deck.summary.json`, `template_report.json`, `deck_check.json`, `export_check.json`.
- `versions/v1.json`, `versions/v2.json`, `diffs/v1_v2.json`, `history.json`.
- `result.json` with `case_id`, `status`, `deck`, `evidence_map`, `versions`, `render`.

Every revision is recoverable, every change (including figure swaps) is
diffable, and the export is machine-checked against the deck.
