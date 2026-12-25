"""Opt-in, preset-independent design briefs for original Latin lettering."""

from . import provider

_METRICS = {
    "cap_height": (400, 900),
    "x_height": (200, 800),
    "ascender": (400, 1000),
    "descender": (-400, -50),
    "stem": (5, 300),
    "advance": (150, 1500),
    "sidebearing": (0, 250),
    "slant": (-45, 45),
}
_GUIDANCE = ("concept", "strokes", "terminals", "counters")
_SYSTEM = """Act as a type designer. Turn the user's prompt, even a mood or occasion,
into a coherent, original Latin typeface brief. Infer missing details.
Return only a JSON object with exactly these fields, no markdown or code:
- version: integer 1
- concept: describe the visual identity and intended use
- strokes: describe weight, contrast, stress and curves
- terminals: describe stroke endings and joins
- counters: describe interior shapes and openings
- motifs: array of 0..4 distinct ornament descriptions, empty if unadorned
- constraints: array of 1..6 distinct, testable consistency rules linking
  specific glyphs, e.g. "Use the same bowl curvature in P, R and B."
- metrics: object with every integer field listed below
Use single-line plain text of 1..240 characters per description or rule.
Use 1000 units per em, baseline 0, positive y upwards. Slant is in degrees
with positive values leaning right. Advance and sidebearing refer to H,
with equal sidebearings. Leave room between the two stems of H.
Require x_height < cap_height <= ascender and 2*(sidebearing+stem) < advance.
Metric ranges:
""" + "\n".join(f"{name}: {lo}..{hi}" for name, (lo, hi) in _METRICS.items())


def _description(value: object) -> bool:
    return (type(value) is str and 1 <= len(value) <= 240
            and value.isprintable() and bool(value.strip()))


def validate_brief(value: object) -> dict:
    """Validate and detach JSON data without contacting a model or changing a project."""
    if (type(value) is not dict or value.keys() != {"version", "metrics", "motifs", "constraints", *_GUIDANCE}
            or type(value["version"]) is not int or value["version"] != 1):
        raise provider.ProviderError("Expected a Typecraft version 1 design brief.")
    metrics = value["metrics"]
    if type(metrics) is not dict or metrics.keys() != _METRICS.keys():
        raise provider.ProviderError("The brief must specify every design metric.")
    for key, (low, high) in _METRICS.items():
        if type(metrics[key]) is not int or not low <= metrics[key] <= high:
            raise provider.ProviderError(f"The brief requires an integer {key} from {low} to {high}.")
    if not metrics["x_height"] < metrics["cap_height"] <= metrics["ascender"]:
        raise provider.ProviderError("The brief has inconsistent letter heights.")
    if 2 * (metrics["stem"] + metrics["sidebearing"]) >= metrics["advance"]:
        raise provider.ProviderError("The brief leaves no space between the stems of H.")
    if not all(_description(value[key]) for key in _GUIDANCE):
        raise provider.ProviderError("Each design description needs 1–240 printable characters.")
    for key, low, high in (("motifs", 0, 4), ("constraints", 1, 6)):
        items = value[key]
        if (type(items) is not list or not low <= len(items) <= high
                or not all(_description(item) for item in items)
                or len({item.strip().casefold() for item in items}) != len(items)):
            raise provider.ProviderError(f"Expected {low}–{high} distinct {key} of 1–240 printable characters.")
    return {
        "version": 1, "metrics": metrics.copy(),
        **{key: value[key] for key in _GUIDANCE},
        "motifs": value["motifs"].copy(), "constraints": value["constraints"].copy(),
    }


def design_brief(prompt: str, config: dict, *, cancelled=lambda: False) -> dict:
    """Request one brief from the selected model. Send only the prompt as user data."""
    result = provider._complete(config, _SYSTEM, {"prompt": prompt}, cancelled=cancelled)
    if cancelled():
        raise provider.ProviderError("Request cancelled.")
    return validate_brief(result)
