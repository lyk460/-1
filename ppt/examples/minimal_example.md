# Minimal call example (illustrative)

> Synthetic example showing the interface and the complete flow. It is NOT a
> formal test-case result; real results are produced by the evaluator on the
> platform's fixed cases.

## 1. Input

A paper (PDF) with an Introduction (problem), Methods (pipeline), Results
(Fig. 3 reports F1 0.80 -> 0.92), and Discussion (limitations). Constraints:
<= 10 slides, 12 minutes, domain-expert audience. A template `template.pptx`.

## 2. Extract the main line and write the outline

Four beats: problem (existing methods fail under condition C), method (two-stage
pipeline M), key result (F1 0.80 -> 0.92, +12%), limitation (needs labeled data).
One claim per slide, each with a paper location, plus `evidence` and `notes`.
A figure that can be placed from an image file carries
`"image": "figs/fig3.png", "mode": "cite"`. See `templates/deck_outline_template.json`.

## 3. Build (the only mandatory script run)

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template template.pptx --output /app/output/deck.pptx --work-dir /app/work
```

The builder fills titles and bullets into a real body layout, inserts the
figure image proportionally (narrowing the body so text and image do not
overlap), writes speaker notes, verifies slides/notes are present and that no
notes merely repeat the bullets, and writes the three evidence files in the
same call.

## 4. Illustrative output

- `deck.pptx` — 5 editable slides (title, problem, method, results, limitations)
  with leveled bullets, the figure "Fig. 3 — accuracy vs baseline (p.7)" inserted
  proportionally, and speaker notes on every slide (none repeating the bullets).
- `deck.layout_map.json` — per slide: layout name, master, placeholders filled,
  pictures inserted.
- `deck.summary.json` — `slide_count_matches: true`, `notes_present: true`,
  `notes_distinct_from_bullets: true`, `slides_with_evidence: 4`, `exceptions: []`.
- `deck.evidence_map.json` — per-slide paper locations.
- `result.json` — `case_id`, `status`, `deck`, `evidence_map`, `render`.

A PDF preview is rendered once if the office renderer is reachable; the three
check scripts (`inspect_template.py`, `check_deck.py`, `check_export.py`) are
optional post-delivery audits, run only when budget clearly remains.

The numbers 0.80 and 0.92 come from the paper, not from memory; each slide can be
traced to its source location.
