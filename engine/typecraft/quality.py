"""Offline export checks for Typecraft's generated, static TrueType faces."""

import argparse
import io
import json
import subprocess
import unicodedata
from itertools import product
from pathlib import Path

_ASCII = "".join(map(chr, range(32, 127)))
_MAX_BYTES = 8 * 1024 * 1024
_SAMPLES = {"AV", "VA", "To", "Ta", "Yo", "WA", "nn", "OO", "ff", "T.", "r,", "!?",
            "A:", "(A", "A)", "A.", "T,"}


def _finding(code, message, glyphs=""):
    return {"code": code, "message": message, "glyphs": glyphs}


def _coverage(face, expected, report):
    errors = report["errors"]
    cmap = face.getBestCmap() or {}
    if not 2 <= len(cmap) <= 257 or any(
        cp != 32 and unicodedata.category(chr(cp))[0] not in "LNPS" for cp in cmap
    ):
        errors.append(_finding("cmap", "Rebuild the character map from the approved source."))
        return {}
    covered = "".join(map(chr, sorted(cmap)))
    report["covered"] = covered
    report["missing"] = "".join(c for c in _ASCII if c not in covered)
    if expected is not None:
        mismatch = set(covered) ^ (set(expected) | {" "})
        if mismatch:
            errors.append(_finding("coverage", "Match the exported characters to the source.",
                                   "".join(sorted(mismatch))))
    if " " not in covered:
        errors.append(_finding("space", "Restore the space character.", " "))
    if report["complete"] and report["missing"]:
        errors.append(_finding("incomplete", "Finish the missing characters or export a subset proof.",
                               report["missing"]))

    # Typecraft assigns one named glyph per code point. A swapped mapping
    # can have full coverage and still show the wrong drawing in applications.
    for cp, name in cmap.items():
        target = "space" if cp == 32 else (f"uni{cp:04X}" if cp <= 0xFFFF else f"u{cp:X}")
        if name != target or not face.getGlyphID(name):
            errors.append(_finding("cmap", "Rebuild the incorrect glyph mapping.", chr(cp)))
    for table in face["cmap"].tables:
        if table.isUnicode():
            subset = {cp: name for cp, name in cmap.items() if table.format == 12 or cp <= 0xFFFF}
            if table.cmap != subset:
                errors.append(_finding("cmap", "Reconcile conflicting Unicode character maps."))
                break
    return {chr(cp): name for cp, name in cmap.items()}


def _shape(font, text):
    import uharfbuzz as hb

    buf = hb.Buffer()
    buf.add_str(text)
    buf.direction, buf.script, buf.language = "ltr", "Latn", "und"
    hb.shape(font, buf, {"kern": True})
    if any(p.x_offset or p.y_offset or p.y_advance for p in buf.glyph_positions):
        return []  # Generated pair positioning may only change horizontal advances.
    return [(g.codepoint, p.x_advance) for g, p in zip(buf.glyph_infos, buf.glyph_positions)]


def _drawings(face, font, cmap, report):
    from fontTools.pens.areaPen import AreaPen
    from .specimen import _sprite

    errors, warnings = report["errors"], report["warnings"]
    head, hhea, os2 = face["head"], face["hhea"], face["OS/2"]
    high = min(hhea.ascent, os2.sTypoAscender, os2.usWinAscent)
    low = max(hhea.descent, os2.sTypoDescender, -os2.usWinDescent)
    if high <= 0 or low >= 0 or min(hhea.lineGap, os2.sTypoLineGap) < 0:
        errors.append(_finding("metrics", "Restore positive ascent, negative descent and nonnegative line gaps."))
    sprites = {}
    for char, name in cmap.items():
        gid = face.getGlyphID(name)
        advance, bearing = face["hmtx"][name]
        glyph = face["glyf"][name]
        if not 1 <= advance <= 2000:
            errors.append(_finding("advance", "Use a positive advance up to 2000 units.", char))
        if _shape(font, char) != [(gid, advance)]:
            errors.append(_finding("shaping", "Restore the mapped drawing and advance when shaping.", char))
        if char == " ":
            if glyph.numberOfContours:
                errors.append(_finding("space", "Remove ink from the space character.", char))
            continue
        if glyph.numberOfContours <= 0 or len(glyph.coordinates) > 1024:
            errors.append(_finding("outline", "Supply a visible, simple TrueType outline.", char))
            continue
        old = glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax
        glyph.recalcBounds(face["glyf"])
        if (old != (glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax)
                or not head.xMin <= glyph.xMin < glyph.xMax <= head.xMax
                or not head.yMin <= glyph.yMin < glyph.yMax <= head.yMax):
            errors.append(_finding("bounds", "Rebuild the glyph and font bounding boxes.", char))
            continue
        if glyph.yMin < low or glyph.yMax > high:
            errors.append(_finding("clipping", "Fit this outline inside the vertical metrics.", char))
        if bearing != glyph.xMin:
            errors.append(_finding("bearing", "Match the bearing to the left edge of the outline.", char))
        elif bearing < 0 or glyph.xMax > advance:
            warnings.append(_finding("overhang", "Check ink extending beyond the advance.", char))
        pen = AreaPen(None)
        glyph.draw(pen, None)
        sprites[char] = _sprite(font, gid, 0.096, 0, 0)
        if pen.value > -1 or not sprites[char][1]:
            errors.append(_finding("outline", "Check contour direction and visible ink.", char))
    return sprites


def _pairs(face, font, cmap, sprites, report):
    from .specimen import _collision, _sprite

    # Check every covered printable ASCII pair with GPOS enabled. Render
    # difficult, repeated and adjusted pairs for actual pixel collisions.
    ascii_chars = [c for c in _ASCII[1:] if c in cmap]
    gids = {c: face.getGlyphID(name) for c, name in cmap.items()}
    widths = {c: face["hmtx"][name][0] for c, name in cmap.items()}
    for a, b in product(ascii_chars, repeat=2):
        pair = a + b
        shaped = _shape(font, pair)
        if (len(shaped) != 2 or shaped[0][0] != gids[a] or shaped[1] != (gids[b], widths[b])
                or shaped[0][1] <= 0 or abs(shaped[0][1] - widths[a]) > 100):
            report["errors"].append(_finding("shaping", "Check glyph substitution or pair advances.", pair))
            return
        delta = shaped[0][1] - widths[a]
        if delta:
            if len(report["kerning"]) >= 512:
                report["errors"].append(_finding("layout", "Keep at most 512 adjusted pairs.", pair))
                return
            report["kerning"][pair] = delta
        elif a != b and pair not in _SAMPLES:
            continue
        mask, box = sprites[a]
        other, placed = _sprite(font, gids[b], 0.096, shaped[0][1] * 0.096, 0)
        if _collision(box, mask, placed, other):
            report["warnings"].append(_finding("collision", "Review touching ink and pair spacing.", pair))


def inspect_font(data: bytes, *, expected: str | None, complete: bool) -> dict:
    """Check the actual TTF. A proof may omit ASCII, never an expected character."""
    if type(complete) is not bool or (expected is not None and (
            not isinstance(expected, str) or not 1 <= len(expected) <= 257 or not expected.strip())):
        raise ValueError("Choose the export mode and supply the source characters.")
    report = {"complete": complete, "covered": "", "missing": _ASCII,
              "kerning": {}, "errors": [], "warnings": []}
    errors = report["errors"]
    if (not isinstance(data, bytes) or len(data) > _MAX_BYTES
            or not data.startswith(b"\x00\x01\x00\x00")):
        errors.append(_finding("format", "Supply a static generated TrueType font up to 8 MiB."))
        return report
    try:
        import uharfbuzz as hb
        from fontTools.ttLib import TTFont
        from fontTools.ttLib.sfnt import calcChecksum
        from .specimen import _sanitize
        sanitized = _sanitize(data)
    except (ImportError, RuntimeError, OSError, subprocess.SubprocessError, ValueError):
        errors.append(_finding("sanitizer", "Check the OpenType Sanitizer installation and rebuild the font."))
        return report
    try:
        # OTS can repair some defects. Check the original bytes that will ship.
        with TTFont(io.BytesIO(data), checkChecksums=2) as face:
            if calcChecksum(data) != 0xB1B0AFBA:
                errors.append(_finding("checksum", "Rebuild the damaged font."))
                return report
            for table in face.reader.keys():
                face.reader[table]  # Trigger each table checksum, including layout.
            if ("fvar" in face or "glyf" not in face or face["head"].unitsPerEm != 1000
                    or face["maxp"].numGlyphs > 258):
                errors.append(_finding("format", "Use a static generated Typecraft face at 1000 units/em."))
                return report
            if "GPOS" in face and "GPOS" not in hb.Face(sanitized).table_tags:
                errors.append(_finding("layout", "Rebuild positioning rejected by the sanitizer."))
            cmap = _coverage(face, expected, report)
            if cmap:
                font = hb.Font(hb.Face(data))
                sprites = _drawings(face, font, cmap, report)
                if not errors:
                    _pairs(face, font, cmap, sprites, report)
    except Exception:
        # FontTools and HarfBuzz use a range of exceptions for malformed tables.
        errors.append(_finding("malformed", "Cannot read all font tables. Rebuild from the original outlines."))
    return report


def require_export(report: dict) -> None:
    """Block publication on errors. Keep stylistic warnings available for review."""
    if report["errors"]:
        issue = report["errors"][0]
        detail = f" Affected characters {issue['glyphs']!r}." if issue["glyphs"] else ""
        raise ValueError(issue["message"] + detail)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inspect a generated static TTF without writing any files.")
    parser.add_argument("font", type=Path)
    parser.add_argument("--proof", action="store_true", help="Allow a deliberate subset of printable ASCII")
    parser.add_argument("--expected", help="Exact source characters, excluding the implicit space")
    args = parser.parse_args(argv)
    try:
        if args.font.is_symlink() or not args.font.is_file():
            raise ValueError("Select a regular TTF file.")
        with args.font.open("rb") as stream:
            report = inspect_font(stream.read(_MAX_BYTES + 1), expected=args.expected, complete=not args.proof)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
