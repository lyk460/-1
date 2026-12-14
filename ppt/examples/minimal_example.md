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

## 3. Inspect the template and build

```bash
python3 scripts/inspect_template.py template.pptx -o template_report.json
python3 scripts/build_deck.py --outline deck_outline.json \
  --template template.pptx --output /app/output/deck.pptx --work-dir /app/work
```

A figure entry with `"image": "figs/fig3.png", "mode": "cite"` is inserted
proportionally; a missing image becomes a labelled placeholder plus a recorded
exception. The builder writes `deck.evidence_map.json`, `deck.summary.json`
(including `notes_distinct_from_bullets`), and `deck.layout_map.json`.

## 4. Illustrative output

- `deck.pptx` — 5 editable slides (title, problem, method, results, limitations)
  with leveled bullets, the figure "Fig. 3 — accuracy vs baseline (p.7)" inserted
  proportionally, and speaker notes on every slide (none repeating the bullets).
- `deck.layout_map.json` — per slide: layout name, master, placeholders filled,
  pictures inserted.
- `deck.summary.json` — `slide_count_matches: true`, `notes_present: true`,
  `notes_distinct_from_bullets: true`, `slides_with_evidence: 4`.
- `deck_check.json` — fonts on theme, layouts from template, font-size floor,
  overflow estimate.
- `export_check.json` — PDF pages = slides, aspect unchanged, fonts embedded,
  no pictures lost.
- `result.json` — `case_id`, `status`, `deck`, `evidence_map`, `render`.

The numbers 0.80 and 0.92 come from the paper, not from memory; each slide can be
traced to its source location.
