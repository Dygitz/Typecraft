"""Local spacing proposals for generated Latin proofs and OpenType pair export."""

import argparse
import io
from copy import deepcopy
from pathlib import Path

from .expand import COVERAGE, _read, _seed
from .proof import _json
from .review import _publish
from .vector import compile_vector

_MAX_ADVANCE_CHANGE = 32
_MAX_KERN = 100


def _verify_shaping(data, drawings, pairs):
    """Check each pair as an isolated run so preceding lookups cannot mask errors."""
    import uharfbuzz as hb

    font = hb.Font(hb.Face(data))
    for pair, adjustment in pairs.items():
        buffer = hb.Buffer()
        buffer.add_str(pair)
        buffer.guess_segment_properties()
        hb.shape(font, buffer, {"kern": True})
        left, right = (drawings[c]["advance"] for c in pair)
        if ([pos.x_advance for pos in buffer.glyph_positions] != [left + adjustment, right]
                or any(not info.codepoint for info in buffer.glyph_infos)):
            raise ValueError(f"Kerning did not survive export for {pair!r}.")


def compile_spaced(source: dict, pairs: dict) -> bytes:
    """Build a static TTF from adjusted source and a separate pair dictionary."""
    if not isinstance(pairs, dict) or len(pairs) > 512:
        raise ValueError("Supply up to 512 kerning pairs.")
    raw = compile_vector(source)
    if not pairs:
        return raw
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.ttLib import TTFont
    from fontcel import validate

    drawings = source["glyphs"]
    out = io.BytesIO()
    with TTFont(io.BytesIO(raw), recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        rules = []
        for pair, value in pairs.items():
            if (not isinstance(pair, str) or len(pair) != 2
                    or any(c not in COVERAGE or c not in drawings for c in pair)
                    or type(value) is not int or not 0 < abs(value) <= _MAX_KERN
                    or drawings[pair[0]]["advance"] + value < 1):
                raise ValueError("Expected two covered ASCII glyphs and a nonzero adjustment within ±100.")
            # Only compiler-generated glyph names enter feature syntax, even for punctuation.
            left, right = (cmap[ord(c)] for c in pair)
            rules.append(f"pos {left} {right} {value};")
        feature = "feature kern { " + " ".join(sorted(rules)) + " } kern;"
        addOpenTypeFeaturesFromString(font, feature)
        font.save(out)

    data = out.getvalue()
    checks = validate.validate_bytes(data, run_ots=True, run_external=False,
                                     required_text="".join(sorted(drawings)))
    if not checks["ok"]:
        raise ValueError("The kerned font failed OpenType validation.")
    _verify_shaping(data, drawings, pairs)
    return data


def _measure(data, letters):
    """Return outline bearings and ink edges sampled at five-unit intervals."""
    import uharfbuzz as hb
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
    from .specimen import _sprite

    profiles, metrics = {}, {}
    raster = hb.Font(hb.Face(data))
    with TTFont(io.BytesIO(data)) as font:
        glyphs, cmap = font.getGlyphSet(), font.getBestCmap()
        # Unseen neighbors may reach left of their origin. Our compiler stores
        # the control box minimum as the bearing, a conservative lower bound.
        overhang = max(0, -min(lsb for _, lsb in font["hmtx"].metrics.values()))
        for char in sorted(letters):
            name = cmap[ord(char)]
            pen = BoundsPen(glyphs)
            glyphs[name].draw(pen)
            mask, box = _sprite(raster, font.getGlyphID(name), 0.2, 0, 0)
            if not pen.bounds or not box:
                raise ValueError(f"No measurable ink for {char!r}.")
            advance = glyphs[name].width
            metrics[char] = {"left": round(pen.bounds[0]), "right": round(advance - pen.bounds[2]),
                             "advance": advance}
            left, top = box[:2]
            profile = {}
            for y in range(mask.height):
                row = mask.crop((0, y, mask.width, y + 1)).getbbox()
                if row:
                    profile[y + top] = ((left + row[0]) * 5, (left + row[2]) * 5)
            profiles[char] = profile
    return metrics, profiles, overhang


def _gaps(left, right, advance):
    # Include neighboring rows for clearance around tips and diagonal stems.
    widths = sorted(advance + right[y][0] - left[y][1] for y in left.keys() & right.keys())
    if not widths:
        return None
    nearest = min(advance + right[row][0] - edge[1] for y, edge in left.items()
                  for row in (y - 1, y, y + 1) if row in right)
    return nearest, widths[len(widths) // 4]


def propose_spacing(source: dict, sample: str, *, locks=(), gap=70, pairs=None) -> dict:
    """Prepare a detached candidate. Nothing is saved or sent to a model."""
    from .specimen import render_specimen

    if type(gap) is not int or not 10 <= gap <= 160:
        raise ValueError("Choose an integer optical gap from 10 through 160.")
    if (not isinstance(sample, str) or not 2 <= len(sample) <= 64
            or any(c not in COVERAGE + " " for c in sample)):
        raise ValueError("Use 2–64 printable ASCII characters.")
    base = {} if pairs is None else pairs
    original = compile_spaced(source, base)
    glyphs = source["glyphs"]
    letters = set(sample) - {" "}
    if missing := letters - glyphs.keys():
        raise ValueError(f"Missing sample glyphs: {''.join(sorted(missing))}")
    if (not isinstance(locks, (str, list, tuple, set, frozenset))
            or any(not isinstance(c, str) or c not in glyphs for c in locks)):
        raise ValueError("Locks must identify existing glyphs.")
    protected = set(locks)
    runs = sorted({sample[i:i+2] for i in range(len(sample) - 1) if " " not in sample[i:i+2]})
    if not runs:
        raise ValueError("Include at least one adjacent pair.")
    metrics, profiles, overhang = _measure(original, letters)
    distances = {a + b: _gaps(profiles[a], profiles[b], metrics[a]["advance"]) for a, b in runs}
    candidate = deepcopy(source)
    proposed = base.copy()
    changes = {}
    # A global advance affects every following character. Do not move the
    # origin of a locked neighbor or disturb earlier pairs outside this sample.
    fixed = protected | {a for a, b in runs if b in protected or distances[a + b] is None}
    fixed.update(pair[0] for pair in base if pair not in runs or pair[1] in protected)
    for char in sorted({pair[0] for pair in runs} - fixed):
        m = metrics[char]
        delta = round(gap / 2) - m["right"]
        advance = m["advance"]
        # Tighten globally only when even the most overhanging follower
        # retains a gap. Any additional tightening belongs to a specific pair.
        room = max(0, m["right"] - overhang - 15)
        delta = max(1 - advance, -room, -_MAX_ADVANCE_CHANGE,
                    min(delta, _MAX_ADVANCE_CHANGE, 2000 - advance))
        if abs(delta) >= 5:
            changes[char] = delta
            candidate["glyphs"][char]["advance"] += delta

    gaps = {}
    for pair in runs:
        a, b = pair
        advance = metrics[a]["advance"]
        if distances[pair] is None:
            gaps[pair] = {"status": "no_shared_rows"}
            continue
        nearest, optical = distances[pair]
        prior = base.get(pair, 0)
        change = changes.get(a, 0)
        locked = bool(protected.intersection(pair))
        if not locked:
            shift = max(gap - optical, min(gap, 15) - nearest)
            adjustment = max(1 - advance - change, -_MAX_KERN, min(_MAX_KERN, shift - change))
            if adjustment:
                proposed[pair] = adjustment
            else:
                proposed.pop(pair, None)
        total = change + proposed.get(pair, 0)
        gaps[pair] = {"locked": locked, "before": optical + prior, "after": optical + total,
                      "clearanceBefore": nearest + prior, "clearanceAfter": nearest + total}

    font = compile_spaced(candidate, proposed)
    before, old = render_specimen(original, sample)
    after, new = render_specimen(font, sample)
    if any(issue not in old["issues"] for issue in new["issues"]):
        raise ValueError("Spacing would introduce a new specimen issue. Try a wider gap or lock the pair.")
    report = {"sample": sample, "gap": gap, "locks": sorted(protected),
              "measurements": metrics, "advanceChanges": changes, "gaps": gaps,
              "originalPairs": base.copy(), "pairs": proposed.copy(),
              "issuesBefore": old["issues"], "issuesAfter": new["issues"]}
    return {"source": candidate, "pairs": proposed, "font": font,
            "before": before, "after": after, "report": report}


def space_proof(proof: Path, *, sample: str, output: Path, gap=70, locked="", accept=False):
    """Save proof images and a report. Only explicit acceptance publishes font bytes."""
    seed = _seed(proof)
    path = proof / "kerning.json"
    pairs = _read(path) if path.exists() or path.is_symlink() else {}
    if not isinstance(pairs, dict):
        raise ValueError("Expected a dictionary in kerning.json.")
    if not isinstance(locked, str):
        raise ValueError("Additional locks must be a string of characters.")
    locks = set(seed["locks"]) | set(locked)
    result = propose_spacing(seed["approved"], sample, locks=locks, gap=gap, pairs=pairs)
    report = result["report"]
    _publish(output, {"before.png": result["before"], "after.png": result["after"],
                      "report.json": _json(report)})
    if accept is True:
        _publish(output / "accepted", {
            "source.json": _json(result["source"]), "brief.json": _json(seed["brief"]),
            "locks.json": _json(sorted(locks)), "kerning.json": _json(result["pairs"]),
            "proof.ttf": result["font"], "specimen.png": result["after"],
        })
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review spacing and export a static kerned TTF.")
    parser.add_argument("--proof", type=Path, required=True)
    parser.add_argument("--sample", required=True, help="Words and pairs, e.g. 'AV To nn OO'")
    parser.add_argument("--output", type=Path, required=True, help="New destination directory")
    parser.add_argument("--locked", default="", help="Additional glyphs to leave unchanged")
    parser.add_argument("--gap", type=int, default=70, help="Target optical gap in font units (10–160)")
    parser.add_argument("--accept", action="store_true", help="Also export the proposed TTF under accepted/")
    args = parser.parse_args(argv)
    try:
        report = space_proof(args.proof, sample=args.sample, output=args.output, gap=args.gap,
                             locked=args.locked, accept=args.accept)
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        parser.error(str(exc))
    print(f"Compare before.png and after.png in {args.output}. "
          f"Review {len(report['issuesAfter'])} remaining issue(s) in report.json.")
    if args.accept:
        print(args.output / "accepted" / "proof.ttf")


if __name__ == "__main__":
    main()
