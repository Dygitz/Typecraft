# Local font proofs

After [compiler setup](compiler.md#developer-setup), call the Python API with
the actual candidate TTF and a short test string. Run it off the UI thread.

```python
from pathlib import Path
from typecraft.compiler import compile_font
from typecraft.specimen import render_specimen

ttf = compile_font({"family": "Orbit", "preset": "geometric"})
png, report = render_specimen(ttf, "AVATAR Toffee 0123")
Path("proof.png").write_bytes(png)
for issue in report["issues"]:
    glyph = report["glyphs"][issue["glyph"]]
    print(issue["code"], glyph["cluster"], glyph["ink"])
```

OpenType Sanitizer checks the file in a temporary directory. HarfBuzz shapes
the sanitized copy and rasterizes the selected outlines at 96 pixels per em
without system font fallback. The result is a grayscale PNG with black ink
on white. Repeating a proof in the same engine environment produces identical
bytes and diagnostics. This call runs locally, sends nothing to a provider
and leaves the design untouched.

## Reading the evidence

The JSON-compatible report includes `width`, `height`, `ppem`, `baseline`,
and the top and bottom Windows clipping limits in `clip`. Coordinates start
at the top left of the PNG, with positive y downward. The canvas expands for
overhangs and vertical overflow so the reviewer can see the whole outline.

Each entry in `glyphs` gives the shaped glyph ID (`gid`), the source cluster's
zero-based Python string index (`cluster`), positioned origin (`x`, `y`),
horizontal `advance` in pixels, and `ink` bounds as
`[left, top, right, bottom]` with exclusive right and bottom edges, or `null`
for no visible pixels. Shaping can combine several characters into a glyph.

Each item in `issues` identifies a zero-based `glyph` index in this array.

| Code | Meaning |
| --- | --- |
| `missing` | Shaping selected glyph zero, even if the fallback box is visible. |
| `blank` | A mapped glyph for a non-space cluster has no visible ink. |
| `overflow` | Ink extends beyond the font's Windows clipping limits. |
| `collision` | This glyph and `other` share a pixel with at least 50% coverage in each mask. The check skips glyph zero and pairs within a cluster. |

These are review signals. Script joins and decorative overlaps can be intentional.
A clean proof covers only the sampled text at this size. The renderer supports
one horizontal run at the default font instance, with no paragraph layout,
mixed-direction reordering or color layers.

Inputs are limited to 8 MiB of TrueType data and 1–64 printable Unicode
characters. Output is limited to 128 shaped glyphs, 512 pixels per glyph
dimension and an 8192 × 512 canvas. Invalid requests, oversized results and
failed sanitization raise `ValueError`. A missing sanitizer raises `RuntimeError`.
