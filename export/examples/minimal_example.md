# Minimal call example (illustrative)

> Synthetic example showing the interface and the full flow. It is NOT a formal
> test-case result; real results are produced by the evaluator on the platform's
> fixed cases.

## 1. Requirements (`req.json`, excerpt)

```json
{
  "case_id": "example-case",
  "file_name": "fig.tiff",
  "format": "tiff",
  "width_in": 6.0, "height_in": 4.0,
  "dpi": 300, "color_mode": "RGB", "compression": "lzw",
  "max_file_size_mb": 20
}
```

## 2. Plotting script (`make_fig.py`)

```python
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

def make_figure():
    fig, ax = plt.subplots()
    x = np.linspace(0, 2*np.pi, 100)
    ax.plot(x, np.sin(x), label="sin")
    ax.set_xlabel("x (rad)"); ax.set_ylabel("amplitude"); ax.legend()
    return fig
```

## 3. Run

```bash
python3 scripts/export_artwork.py req.json make_fig.py /app/output
```

## 4. Illustrative output

- `/app/output/fig.tiff` — exported figure.
- `/app/output/preflight.json` — checks read from the real file, e.g.:

```json
{
  "file": "/app/output/fig.tiff",
  "file_size_mb": 0.124,
  "checks": [
    {"name": "format", "required": "tiff", "measured": "tiff", "pass": true},
    {"name": "width_in", "required": 6.0, "measured": 6.0, "pass": true},
    {"name": "dpi", "required": 300.0, "measured": 300.0, "pass": true},
    {"name": "color_mode", "required": "RGB", "measured": "RGB", "pass": true},
    {"name": "compression", "required": "lzw", "measured": "lzw", "pass": true}
  ],
  "all_pass": true
}
```

- `/app/output/result.json` — `case_id`, `status`, `exported_file`, `preflight`.

If a check fails (e.g. a too-small `max_file_size_mb`), `preflight.json` reports
`pass: false` with the true measured value and `result.json` sets
`status: partial` — the report always reflects the real file.
