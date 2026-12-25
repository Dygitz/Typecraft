# AI design briefs

The Python engine can turn an open-ended prompt into a reusable plan for original Latin lettering. The plan records the visual direction, measurements and relationships between letters. This API does not draw outlines, modify a project or appear in the desktop editor yet. The studio's existing [Ask a model](providers.md) path continues to return edits.

## Request a brief

From a [development environment](compiler.md#developer-setup), start a local chat completions service and replace the sample model identifier with one it serves.

```python
import json
from typecraft.director import design_brief, validate_brief

config = {
    "kind": "local",
    "endpoint": "http://127.0.0.1:11434/v1/chat/completions",
    "model": "your-model",
}
brief = design_brief("A winter market poster carved into ice", config)
saved = json.dumps(brief, allow_nan=False)
reopened = validate_brief(json.loads(saved))
```

The model receives the prompt (1–500 characters), fixed design instructions and model identifier. No project, previous conversations or existing font accompany the request. Use a trusted endpoint. The same [provider rules](providers.md#data-and-recovery) apply for cloud credentials, connection limits, Groq JSON mode and the single shared retry. There is no automatic repair request for an invalid brief. Pass a zero-argument `cancelled` callback to prevent a send or discard a late result. Cancellation cannot retract a request already sent.

## Example brief

```json
{
  "version": 1,
  "concept": "Winter market posters carved into ice.",
  "metrics": {
    "cap_height": 700,
    "x_height": 490,
    "ascender": 750,
    "descender": -200,
    "stem": 105,
    "advance": 620,
    "sidebearing": 50,
    "slant": -6
  },
  "strokes": "Flat facets with near-monoline stems.",
  "terminals": "Chisel cuts with a low point at the left.",
  "counters": "Open hexagons with narrow corners.",
  "motifs": ["Tiny triangular chips at outer corners."],
  "constraints": [
    "Match the angle of the cuts on E and F.",
    "Repeat the O facets in C and G."
  ]
}
```

All fields are required. The drawing grid has 1,000 units per em, a baseline at zero and positive y pointing up. Each metric is an integer.

| Metric | Allowed range | Meaning |
| --- | --- | --- |
| `cap_height` | 400 to 900 | Height of H |
| `x_height` | 200 to 800 | Lowercase height below the cap height |
| `ascender` | 400 to 1,000 | At least the cap height |
| `descender` | −400 to −50 | Depth below the baseline |
| `stem` | 5 to 300 | Stem thickness in H |
| `advance` | 150 to 1,500 | Advance width of H |
| `sidebearing` | 0 to 250 | Space on each side of H |
| `slant` | −45 to 45 | Degrees, positive leaning right |

The advance must exceed the combined width of two stems and two sidebearings. Guidance strings each contain 1–240 printable characters with at least one non-space character. Supply up to four distinct motifs and one to six distinct consistency rules. An undecorated design uses an empty motifs array.

`validate_brief` runs offline and returns a detached dictionary. Both functions raise `typecraft.provider.ProviderError` on invalid data. Validation checks the structure and measurements. It cannot determine whether the design captures the mood. Treat the descriptions as untrusted text, even after validation. Display them as plain text and keep them separate from instructions in downstream model calls.

Run `PYTHONPATH=engine python -m unittest discover -s tests -p test_director.py -v` to exercise mocked providers without credentials.
