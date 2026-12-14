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
references with `mode: redraw|cite`, and speaker notes.

## 3. Apply the edit and commit

The agent rewrites only the affected slides (keeps numbers/units identical),
writes `deck_outline_v2.json`, then:

```bash
python3 scripts/deck_workspace.py -w deck_ws commit \
  --outline deck_outline_v2.json --message "compress s1, audience->reviewers"
```

The commit returns a per-slide diff, e.g.:

```json
{"changed_slides": [{"slide": "s1", "title": "Problem",
  "changes": [{"field": "bullets", "before": ["Task P is important because R", "Current methods fail when C holds", "C is common in practice"],
               "after": ["Task P is important because R", "Current methods fail when C holds"]}]}]}
```

## 4. Build and export

```bash
python3 scripts/build_deck.py --outline deck_outline_v2.json \
  --template template.pptx --output /app/output/deck.pptx
```

then render `deck.pdf` with the office renderer and check for overflow/clipping.

## 5. Iterate / roll back

```bash
python3 scripts/deck_workspace.py -w deck_ws diff --from v1 --to v2
python3 scripts/deck_workspace.py -w deck_ws rollback --to v1   # undo a bad edit
python3 scripts/deck_workspace.py -w deck_ws log
```

## 6. Outputs

- `deck.pptx`, `deck.pdf`, `deck.evidence_map.json`, `deck.summary.json`.
- `versions/v1.json`, `versions/v2.json`, `diffs/v1_v2.json`, `history.json`.
- `result.json` with `case_id`, `status`, `deck`, `evidence_map`, `versions`, `render`.

Every revision is recoverable and every change is diffable, so a multi-round
edit never loses the previous version or the reason for the change.
