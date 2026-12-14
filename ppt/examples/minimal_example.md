# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Input

A paper (PDF) with an Introduction (problem), Methods (pipeline), Results
(Fig. 3 reports F1 0.80 -> 0.92), and Discussion (limitations). Constraints:
<= 10 slides, 12 minutes, domain-expert audience. A template `template.pptx`.

## 2. Extract the main line and write the outline

Four beats: problem (existing methods fail under condition C), method (two-stage
pipeline M), key result (F1 0.80 -> 0.92, +12%), limitation (needs labeled data).
One claim per slide, each with a paper location. See `templates/deck_outline_template.json`.

## 3. Build the deck

```bash
python3 scripts/build_deck.py --outline deck_outline.json \
  --template template.pptx --output /app/output/deck.pptx
```

## 4. Illustrative output

- `deck.pptx` — 5 editable slides (title, problem, method, results, limitations)
  with leveled bullets, the figure reference "Fig. 3 — accuracy vs baseline
  (p.7)", and speaker notes on every slide.
- `deck.evidence_map.json` — per slide, the paper location and quote, e.g.
  `{"id":"s3","title":"Results","evidence":[{"kind":"figure","ref":"Fig. 3","location":"Results, p.7","quote":"M improves F1 from 0.80 to 0.92"}]}`.
- `deck.summary.json` — `slide_count_matches: true`, `notes_present: true`,
  `slides_with_evidence: 4`.
- `deck.pdf` — rendered preview from the office renderer.
- `result.json` — `case_id`, `status`, `deck`, `evidence_map`, `render`.

The numbers 0.80 and 0.92 come from the paper, not from memory; each slide can be
traced to its source location.
