"""Build a small static TrueType font from original, data-only outlines."""

import io
import re
import unicodedata

from .document import _parameter

_ARITY = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}
_NOTDEF = "M50 0 L450 0 L450 700 L50 700 Z M100 50 L400 50 L400 650 L100 650 Z"


def _commands(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 4096:
        raise ValueError("Expected an outline path up to 4096 characters")
    tokens = re.findall(r"[MLQCZ]|[^MLQCZ\s]+", text)
    index = contours = count = 0
    drawing = False
    while index < len(tokens):
        op = tokens[index]
        index += 1
        if op not in _ARITY or (op == "M") == drawing:
            raise ValueError("Begin each contour with M, draw with L Q C and close with Z")
        size = _ARITY[op]
        args = tokens[index:index + size]
        if len(args) != size or any(not re.fullmatch(r"-?[0-9]{1,4}", a) for a in args):
            raise ValueError("Use explicit commands with space-separated integer coordinates")
        coords = tuple(map(int, args))
        if any(not -500 <= n <= (1200 if i % 2 else 2000) for i, n in enumerate(coords)):
            raise ValueError("Keep x in [-500, 2000] and y in [-500, 1200]")
        index += size
        count += 1
        contours += op == "M"
        if count > 128 or contours > 16:
            raise ValueError("Use at most 128 commands and 16 contours per glyph")
        drawing = op != "Z"
        yield op, coords
    if not contours or drawing:
        raise ValueError("Close each contour with Z")


def _outline(text):
    import pathops
    from fontTools.pens.areaPen import AreaPen
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    path = pathops.Path()
    for op, args in _commands(text):
        if op == "M":
            path.moveTo(*args)
        elif op == "L":
            path.lineTo(*args)
        elif op == "Q":
            path.quadTo(*args)
        elif op == "C":
            path.cubicTo(*args)
        else:
            path.close()
    if any(c.area < 1 for c in path.contours):
        raise ValueError("Each contour must enclose a visible area")

    # Resolve nested contours and intersections before converting to TrueType's
    # clockwise outer contours and counterclockwise holes.
    path.fillType = pathops.FillType.EVEN_ODD
    try:
        path.simplify(clockwise=True)
    except pathops.PathOpsError as exc:
        raise ValueError("Cannot resolve outline intersections") from exc
    if path.area < 1 or len(path.verbs) > 256:
        raise ValueError("Outline is empty or too complex after resolving contours")
    pen = TTGlyphPen(None)
    path.draw(Cu2QuPen(pen, max_err=0.5))
    glyph = pen.glyph()
    if not glyph.numberOfContours or len(glyph.coordinates) > 1024:
        raise ValueError("Empty or too complex after converting to quadratic curves")
    area = AreaPen(None)
    glyph.draw(area, None)
    if area.value > -1:  # Clockwise ink has negative signed area.
        raise ValueError("No visible ink remains after rounding to font units")
    return glyph


def _build(family, drawings):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    shapes = {".notdef": _outline(_NOTDEF), "space": TTGlyphPen(None).glyph()}
    advances = {".notdef": 500, "space": 250}
    cmap = {32: "space"}
    for char in sorted(drawings):
        item = drawings[char]
        if not isinstance(item, dict) or item.keys() != {"advance", "path"}:
            raise ValueError(f"Expected advance and path for {char}")
        advance = item["advance"]
        if type(advance) is not int or not 1 <= advance <= 2000:
            raise ValueError(f"Use an integer advance from 1 to 2000 for {char}")
        cp = ord(char)
        name = f"uni{cp:04X}" if cp <= 0xFFFF else f"u{cp:X}"
        try:
            shapes[name] = _outline(item["path"])
        except ValueError as exc:
            raise ValueError(f"Invalid outline for {char}: {exc}") from exc
        advances[name] = advance
        cmap[cp] = name

    builder = FontBuilder(1000)
    # Fix the timestamp (2000-01-01 in OpenType seconds) for reproducible proofs.
    builder.font["head"].created = builder.font["head"].modified = 3029529600
    builder.setupGlyphOrder(list(shapes))
    builder.setupCharacterMap(cmap)
    builder.setupGlyf(shapes)
    builder.setupHorizontalMetrics({n: (advances[n], g.xMin) for n, g in shapes.items()})
    ascent = max(800, max(g.yMax for g in shapes.values()))
    descent = min(-200, min(g.yMin for g in shapes.values()))
    builder.setupHorizontalHeader(ascent=ascent, descent=descent, lineGap=150)
    builder.setupOS2(
        version=4, fsSelection=0xC0, fsType=0, achVendID="NONE",
        sTypoAscender=ascent, sTypoDescender=descent, sTypoLineGap=150,
        usWinAscent=ascent, usWinDescent=-descent, yStrikeoutSize=50, yStrikeoutPosition=300,
    )
    ps_name = family.replace(" ", "") + "-Regular"
    builder.setupNameTable({
        "familyName": family, "styleName": "Regular", "fullName": family + " Regular",
        "psName": ps_name, "uniqueFontIdentifier": "1.000;NONE;" + ps_name,
        "version": "Version 1.000",
    })
    builder.setupPost(underlinePosition=-100, underlineThickness=50)
    data = io.BytesIO()
    builder.save(data)
    return data.getvalue()


def validate_family(family: str) -> None:
    """Check the family name before requesting any glyphs."""
    _parameter("family", family)


def compile_vector(document: dict) -> bytes:
    """Compile a subset from absolute, y-up outlines. See docs/vector.md.

    Invalid source data raises ValueError. Missing tools or failed font
    validation raise RuntimeError. No preset or implicit glyph substitution.
    """
    if not isinstance(document, dict) or document.keys() != {"family", "glyphs"}:
        raise ValueError("Expected family and glyphs")
    family, glyphs = document["family"], document["glyphs"]
    validate_family(family)
    if not isinstance(glyphs, dict) or not 1 <= len(glyphs) <= 256:
        raise ValueError("Supply 1 to 256 glyphs")
    if any(not isinstance(c, str) or len(c) != 1 or unicodedata.category(c)[0] not in "LNPS"
           for c in glyphs):
        raise ValueError("Each glyph key must be one letter, number, punctuation mark or symbol")
    try:
        from fontcel import validate
        from fontcel.opentype import find_ots_sanitize

        if not find_ots_sanitize():
            raise RuntimeError("OpenType Sanitizer is required to export fonts")
        data = _build(family, glyphs)
        result = validate.validate_bytes(data, run_ots=True, run_external=False,
                                         required_text="".join(sorted(glyphs)))
    except ImportError as exc:
        raise RuntimeError("Install the engine as described in docs/compiler.md") from exc
    if not result["ok"]:
        failures = [c["message"] for c in result["checks"] if c["status"] == "fail"]
        raise RuntimeError("Font validation failed: " + "; ".join(failures))
    return data
