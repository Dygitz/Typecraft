# Compiling original glyphs

The Python engine can build a static Regular TTF directly from a set of
drawings. Each outline is the entire glyph. The compiler adds a visible
missing-glyph box and a blank space. It leaves every other missing character
unmapped, so a small proof can establish a direction before drawing a full set.

Follow the [compiler setup](compiler.md#developer-setup) and run this from Python.

```python
from pathlib import Path
from typecraft.vector import compile_vector

source = {
    "family": "Nightfall",
    "glyphs": {
        "A": {
            "advance": 600,
            "path": "M50 0 L300 700 L550 0 Z M210 120 L390 120 L300 430 Z",
        },
        "D": {
            "advance": 620,
            "path": (
                "M50 0 L50 700 C720 700 720 0 50 0 Z "
                "M150 100 L150 600 Q450 600 450 350 Q450 100 150 100 Z"
            ),
        },
    },
}
Path("Nightfall-Regular.ttf").write_bytes(compile_vector(source))
```

## Drawing contract

- Use exactly `family` and `glyphs`. A family starts with an ASCII letter or digit
  and can include ASCII letters, digits, spaces and hyphens up to 48 characters.
  Omit trailing spaces.
- Supply 1–256 separate Unicode letters, numbers, punctuation marks or symbols.
  Each key is a single character. Its value contains exactly `advance` and `path`.
- Use 1,000 units per em with the baseline at zero. Positive y goes up. Advance
  is an integer from 1 to 2,000. Left side bearing comes from the leftmost
  TrueType coordinate. Ink can extend outside the advance.
- Use absolute commands with space-separated integer coordinates. The x range
  is −500 through 2,000 and the y range is −500 through 1,200. Keep each path
  within 4,096 characters, 128 commands and 16 contours.

| Command | Meaning |
| --- | --- |
| `M x y` | Start a contour |
| `L x y` | Draw a straight line |
| `Q cx cy x y` | Draw a quadratic curve with one control point |
| `C cx1 cy1 cx2 cy2 x y` | Draw a cubic curve with two control points |
| `Z` | Close the contour |

Every contour must enclose area. Nested contours cut counters using the
even-odd fill rule, so overlapping strokes can also leave holes. The engine
resolves the intersections, normalizes winding and approximates cubics with
quadratics before rounding. It rejects excessive complexity after conversion.
The default ascender and descender are 800 and −200. They expand to contain
the resulting glyphs.

`compile_vector` returns bytes after Fontcel validation and OpenType Sanitizer
checks. Invalid input raises `ValueError`. Missing dependencies or validation
failures raise `RuntimeError`. Sorting characters and fixing timestamps makes
the output reproducible with the same toolchain.

This API is for engine experiments. It has no automatic kerning, shaping rules,
variable masters, project persistence or desktop prompt integration yet.
The existing [preset workflow](compiler.md) remains available separately.
