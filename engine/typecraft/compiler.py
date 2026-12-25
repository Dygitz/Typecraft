"""Compile one Typecraft design into a static or variable font, without a server."""

import io
import json
import plistlib
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import decoration
from .glyphs import apply_drawings, locks_from_dict
from .variable import compile_variable, prepare_source

FORMATS = ("ttf", "woff2", "otf", "vttf", "vwoff2")

_PRESETS = (
    "geometric", "grotesque", "humanist", "rounded",
    "slab", "technical", "condensed", "contrast",
)
_RANGES = {
    "stem": (40, 130),
    "width": (0.7, 1.3),
    "soften": (0, 0.32),
    "spacing": (0.7, 1.4),
    "roundness": (0.5, 0.78),
    "contrast": (0, 0.55),
    "slant": (0, 15),
}
_GLYPH_RANGES = {"slant": (-30, 30), "advance": (-200, 200)}


def _check_number(key, value, ranges):
    if not isinstance(key, str) or key not in ranges:
        raise ValueError(f"Unknown operation or parameter: {key!r}")
    low, high = ranges[key]
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{key} must be a number in [{low}, {high}]")


def _prepare(document: dict) -> tuple[dict, list[dict]]:
    # Punchcutter accepts arbitrary Python source paths in its native spec.
    # Only synthesize known fields, even for documents loaded from disk.
    if not isinstance(document, dict) or document.keys() - {
        "family", "preset", "design", "overrides", "locks", "decorations"
    }:
        raise ValueError("Expected a Typecraft design object")
    family = document.get("family")
    if not isinstance(family, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9 -]{0,47}", family
    ) or family.endswith(" "):
        raise ValueError("Invalid family name")
    preset = document.get("preset")
    if preset not in _PRESETS:
        raise ValueError("Unknown preset")

    design = document.get("design", {})
    if not isinstance(design, dict):
        raise ValueError("Expected a design object")
    for key, value in design.items():
        if key == "a":
            if value not in ("single", "double"):
                raise ValueError("a must be single or double")
        else:
            _check_number(key, value, _RANGES)

    overrides = document.get("overrides", [])
    if not isinstance(overrides, list) or len(overrides) > 256:
        raise ValueError("Expected a list of at most 256 overrides")
    for edit in overrides:
        if not isinstance(edit, dict) or edit.keys() != {"glyph", "op", "value"}:
            raise ValueError("Expected glyph, op and value")
        if not isinstance(edit["glyph"], str) or not re.fullmatch("[A-Za-z]", edit["glyph"]):
            raise ValueError("Expected one Latin letter")
        _check_number(edit["op"], edit["value"], _GLYPH_RANGES)

    spec = {"family": family, "preset": preset, "design": design.copy(), "weights": [400]}
    return spec, [edit.copy() for edit in overrides]


def _normalize_groups(ufo_dir: Path) -> None:
    """Make kerning group IDs safe for Fontcel while retaining actual glyph names."""
    group_path = ufo_dir / "groups.plist"
    kern_path = ufo_dir / "kerning.plist"
    groups = plistlib.loads(group_path.read_bytes())
    kerning = plistlib.loads(kern_path.read_bytes())
    renamed = {}
    used = set(groups)
    for name in sorted(groups):
        match = re.fullmatch(r"(public\.kern[12]\.)(.*)", name)
        if match and not re.fullmatch("[A-Za-z0-9_-]{1,64}", match[2]):
            i = len(renamed)
            while (new := f"{match[1]}tc_{i}") in used:
                i += 1
            renamed[name] = new
            used.add(new)
    if not renamed:
        return

    def remap(mapping):
        return {renamed.get(k, k): v for k, v in mapping.items()}

    updated = {left: remap(right) for left, right in remap(kerning).items()}
    group_path.write_bytes(plistlib.dumps(remap(groups)))
    kern_path.write_bytes(plistlib.dumps(updated))


def _fit_ink(data):
    """Include the final rounded outlines and composites in Windows clipping bounds."""
    from fontTools.ttLib import TTFont

    with TTFont(io.BytesIO(data), recalcBBoxes=False, recalcTimestamp=False) as font:
        os2, head = font["OS/2"], font["head"]
        if head.yMax <= os2.usWinAscent and -head.yMin <= os2.usWinDescent:
            return data
        os2.usWinAscent = max(os2.usWinAscent, head.yMax)
        os2.usWinDescent = max(os2.usWinDescent, -head.yMin)
        output = io.BytesIO()
        font.save(output)
        return output.getvalue()


def _render(spec, overrides, format, locks, glyphs, report, decorations) -> bytes:
    from fontcel import font, ufo, validate
    from fontcel.opentype import find_ots_sanitize
    from pc.build import build

    if not find_ots_sanitize():
        raise RuntimeError("OpenType Sanitizer is required to export fonts")
    variable = format in ("vttf", "vwoff2")
    if variable:
        if locks:
            raise RuntimeError("Variable export needs a Bold drawing for locked letters: "
                               + ", ".join(sorted(locks)) + ". Unlock them or export a static font.")
        spec["weights"] = [400, 700]
    with TemporaryDirectory(prefix="typecraft-") as folder:
        root = Path(folder)
        path = root / "brief.json"
        path.write_text(json.dumps(spec), encoding="ascii")
        # Emit editable sources only. Fontcel compiles after the edits.
        build(str(path), folder, quiet=True, formats=())
        sources = root / "sources"
        name = spec["family"].replace(" ", "")
        for source in sources.glob("*.ufo"):
            _normalize_groups(source)
            prepare_source(source, slab=spec["preset"] == "slab")
        if variable:
            data = compile_variable(sources / f"{name}.designspace", overrides, web=format == "vwoff2")
        else:
            family = ufo.decode(sources / f"{name}-Regular.ufo")
            family = apply_drawings(family, overrides, locks, glyphs, decorations)
            data = font.font_bytes(family, format)
            if decorations:
                data = _fit_ink(data)

    result = validate.validate_bytes(data, run_ots=True, run_external=False,
                                     required_text="AVATAR RŔ Ľďľť 0123456789")
    checks = result["checks"]
    if not result["ok"]:
        failures = [c["message"] for c in checks if c["status"] == "fail"]
        raise RuntimeError("Font validation failed: " + "; ".join(failures))
    if report is not None:
        report.update(format=format, checks=len(checks),
                      warnings=[c["message"] for c in checks if c["status"] == "warn"])
    return data


def compile_font(document: dict, format: str = "ttf", *, glyphs: dict | None = None,
                 report: dict | None = None) -> bytes:
    """Return a validated static or variable font. Call off the UI thread.

    The optional report contains the format, check count and validation warnings.
    Invalid input raises ValueError. Dependency and generation failures raise
    RuntimeError so the caller can preserve the last good preview.
    """
    if format not in FORMATS:
        raise ValueError("Supported formats are " + ", ".join(FORMATS))
    spec, overrides = _prepare(document)
    locks = locks_from_dict(document.get("locks", {}), len(overrides))
    layers = decoration.layers(document.get("decorations", []))
    if layers and format in ("vttf", "vwoff2"):
        raise ValueError("Decorations require a static font. Choose TTF, OTF or WOFF2.")
    try:
        return _render(spec, overrides, format, locks, glyphs, report, layers)
    except ImportError as exc:
        raise RuntimeError("Install the engine as described in docs/compiler.md") from exc
    except RuntimeError:
        raise
    except (Exception, SystemExit) as exc:
        # The upstream CLI library uses SystemExit for some build failures.
        raise RuntimeError(f"Font build failed: {exc}") from exc
