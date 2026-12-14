---
name: figure-export-preflight
description: >-
  Exports scientific figures to TIFF / PDF / EPS exactly per a technical
  requirements config (file name, physical size, resolution, color mode,
  compression, font embedding, transparency, line width, size limit), then
  measures the ACTUAL generated file and writes an honest preflight.json with
  required vs measured values and an all_pass summary. Trigger on: export figure,
  save as TIFF PDF EPS, figure export spec, preflight check, file inspection,
  dpi resolution color mode, font embedding, artwork delivery.
---

# Standards-Compliant Figure Export & File Inspection

A figure that looks right in the plotting tool can still be delivered wrong:
text clipped at the edges, missing glyphs, wrong physical size, resolution,
color mode, font or line width, or a file that will not open. This Skill exports
from an existing plotting script exactly to the given spec, then verifies the
real output file instead of trusting the export command.

## When to use

- The case provides a technical requirements JSON and a Python script exposing
  `make_figure()` (returning a matplotlib Figure).
- The task asks to export TIFF / PDF / EPS files and produce a `preflight.json`.

## Hard rules (do not violate)

1. Read the actual requirements and the actual plotting script; never assume a
   spec or a filename.
2. Export exactly the `file_name` and format the config asks for.
3. `preflight.json` must come from measuring the real generated file. Never
   report a value you did not read from the file.
4. Do not claim a software compatibility check you did not run ("opens in Adobe
   Illustrator" etc.). Report only what you measured.
5. For raster outputs, never fake a high resolution by editing a dpi tag or by
   naive upsampling. Report the true pixel dimensions and dpi.
6. Preserve what the format must preserve: vector paths in PDF/EPS, embedded
   fonts when required, transparency where the format supports it.
7. On any mismatch, say so (`pass: false`) rather than relaxing the requirement
   silently.

## Inputs (read at start)

- `/input/case.json` and `/input/task.md` — `case_id`, the requirements JSON
  path, the plotting script path, and the `output_contract`.
- The requirements JSON: `file_name`, `format`, physical size (`width_in` /
  `height_in` or `size` or `*_cm`), `dpi`/`resolution`, `color_mode`, `compression`,
  `font_embed`, `transparency`, `line_width`, `max_file_size_mb` (see
  `templates/requirements_template.json`).
- The plotting script: defines `make_figure()`.

## Workflow

### Phase 0 — Inventory
Read the requirements and the plotting script; record the target file name,
format, and each spec value.

### Phase 1 — Export and inspect (one command)

```bash
python3 scripts/export_artwork.py <requirements.json> <figure_script.py> <output_dir>
```

This loads `make_figure()`, sets the figure size and line width, applies the
font-embedding / color-mode / compression / transparency settings, saves the
file in the requested format, then measures the actual file and writes:

- `<output_dir>/<file_name>` — the exported TIFF / PDF / EPS;
- `<output_dir>/preflight.json` — `{checks: [{name, required, measured, pass}], all_pass}`;
- `<output_dir>/result.json` — `case_id`, `status`, `exported_file`, `preflight`.

### Phase 2 — Review the preflight
Read `preflight.json`. Each check shows the required value, the measured value
(from the real file), and `pass`. `all_pass` is the conjunction. Check that the
measured values were actually read (e.g. TIFF dimensions/dpi/color/compression
from the image header; PDF/EPS MediaBox/BoundingBox and font records).

### Phase 3 — Fix failures
If a check fails, adjust the export parameters (size, dpi, color mode,
compression, font embedding) and re-run. Do not edit `preflight.json` to make a
failed check pass.

### Phase 4 — Deliver
Keep the exported file, `preflight.json`, and `result.json` under `/app/output`.
If the config has an `output_contract`, include every one of its fields in
`result.json`.

## Export parameter mapping (what the script does)

| requirement | applied to |
|---|---|
| file_name, format | TIFF (.tif/.tiff), PDF, EPS |
| width/height (in or cm) | `fig.set_size_inches`; measured from header |
| dpi / resolution | raster render dpi (TIFF) or vector note (PDF/EPS) |
| color_mode | TIFF pixel mode RGB / L(grayscale) / CMYK via Pillow |
| compression | TIFF LZW / deflate / none; PDF/EPS vector |
| font_embed | PDF/EPS set `pdf.fonttype=42`, `ps.fonttype=42` (TrueType embed) |
| transparency | TIFF alpha channel; EPS/PDF note (PS has no transparency) |
| line_width | applied to all lines, patches, spines |
| max_file_size_mb | measured file size check |

## Output contract

`result.json` must contain `case_id` and every field the case's `output_contract`
declares. When no contract is declared, use:

```json
{
  "case_id": "…",
  "status": "success | partial | failed",
  "exported_file": "…",
  "preflight": {},
  "uncertainty": [],
  "exceptions": []
}
```

## Exception handling

- **Unsupported format / missing make_figure()** → fail with a named error.
- **PostScript (EPS) transparency request** → report as not supported by the
  format; do not pretend the transparency is preserved.
- **CMYK with transparency** → keep alpha via RGBA and note the deviation.
- **Font not embeddable** → report the measured result; do not claim embedding.
- **A check cannot be measured** → record `measured: null` and `pass: false`,
  with a note, rather than inventing a value.

## Using the bundled tool

`scripts/export_artwork.py` is the only runtime entrypoint; call it exactly as
above. See `examples/minimal_example.md` for a complete call and illustrative
output.
