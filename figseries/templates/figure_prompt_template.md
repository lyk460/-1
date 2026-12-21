# Figure generation prompt template

Build one prompt per figure by filling the three blocks below. Block A (style)
is identical for every figure in the series; only Block B (content) changes.
Keep Block C (output constraints) identical across the series.

## Block A — style spec (verbatim from style_config.json)

Generate a scientific figure using exactly this style:
- palette: <list all palette hex codes>
- fonts: <font family>, <title size>, <label size>, <annotation size>
- stroke widths: <list widths>
- object rendering: <for each object type: name -> shape, fill, stroke, stroke width, one-line rule>
- layout: <orientation>, background <color>, grid <on/off>

## Block B — content (verbatim from the case; never alter)

The figure must contain exactly these objects and nothing else:
- <object type> x <count> (meaning: <scientific meaning>)
- ...
- layout orientation: <orientation>
- relationships/labels to preserve: <any labeled relationships>

## Block C — output constraints

- Output one figure only, on a plain white background.
- Use only the palette and fonts from Block A.
- Do not add any object, symbol, or text that is not listed in Block B.
- Do not change the number, order, or orientation of the objects.
- Return editable SVG. If SVG is unavailable, return a clean raster that can be
  redrawn as SVG following the same style and layout.

For a non-anchor figure, also attach the confirmed anchor figure as the
reference image and add: "match the drawing style, palette, fonts and stroke
widths of the attached reference figure, while keeping this figure's own
objects, count, order and orientation from Block B."
