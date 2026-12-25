"""Portable static glyph drawings and fresh Fontcel bindings for every build."""

import json
from dataclasses import dataclass
from string import ascii_letters
from unicodedata import normalize

MASTER = "wght=400"


def check_letter(char):
    if not isinstance(char, str) or len(char) != 1 or char not in ascii_letters:
        raise ValueError("Choose a Latin letter A-Z or a-z")


def _coord(n):
    if type(n) not in (float, int) or not -4096 <= n <= 4096:
        raise ValueError("Invalid drawing coordinate")


def _validate(char, drawing):
    check_letter(char)
    if (not isinstance(drawing, dict)
            or drawing.keys() != {"master", "unicode", "advance", "contours"}
            or drawing["master"] != MASTER or drawing["unicode"] != f"U+{ord(char):04X}"):
        raise ValueError("Drawing does not match its letter and master")
    _coord(drawing["advance"])
    if drawing["advance"] <= 0:
        raise ValueError("Advance must be positive")
    contours = drawing["contours"]
    if not isinstance(contours, list) or not 1 <= len(contours) <= 16:
        raise ValueError("Expected 1 to 16 closed contours")
    count = 0
    for contour in contours:
        if (not isinstance(contour, dict) or contour.keys() != {"role", "points"}
                or contour["role"] not in ("outline", "counter")):
            raise ValueError("Expected an outline or counter")
        points = contour["points"]
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("Expected a closed contour")
        count += len(points)
        if count > 128:
            raise ValueError("At most 128 nodes per drawing")
        for point in points:
            if (not isinstance(point, dict)
                    or point.keys() != {"x", "y", "incoming", "outgoing", "smooth"}
                    or type(point["smooth"]) is not bool):
                raise ValueError("Invalid cubic node")
            _coord(point["x"])
            _coord(point["y"])
            for handle in (point["incoming"], point["outgoing"]):
                if handle is not None:
                    if not isinstance(handle, list) or len(handle) != 2:
                        raise ValueError("Expected a pair of handle coordinates")
                    _coord(handle[0])
                    _coord(handle[1])


@dataclass(frozen=True, slots=True, init=False)
class LockedDrawing:
    """Share immutable outlines between history entries, even on long replays."""

    char: str
    after: int
    _json: str

    def __init__(self, char, after, drawing):
        _validate(char, drawing)
        if type(after) is not int or after < 0:
            raise ValueError("Invalid override position")
        raw = json.dumps(drawing, allow_nan=False, sort_keys=True, separators=(",", ":"))
        object.__setattr__(self, "char", char)
        object.__setattr__(self, "after", after)
        object.__setattr__(self, "_json", raw)

    def to_dict(self):
        return {"after": self.after, "drawing": json.loads(self._json)}


def locks_from_dict(obj, override_count):
    if not isinstance(obj, dict):
        raise ValueError("Expected a drawing map")
    locks = {}
    for char, record in obj.items():
        if not isinstance(record, dict) or record.keys() != {"after", "drawing"}:
            raise ValueError("Invalid drawing record")
        lock = LockedDrawing(char, record["after"], record["drawing"])
        if lock.after > override_count:
            raise ValueError("Unknown drawing position")
        locks[char] = lock
    return locks


def _snapshot(g):
    # This editor supports closed cubic outlines from the single Regular UFO.
    # Fail explicitly instead of flattening an unsupported source.
    if g.components or any(c.open or c.curve_type != "cubic" for c in g.contours):
        raise ValueError("Expected closed cubic contours")
    return {
        "master": MASTER,
        "unicode": f"U+{ord(g.char):04X}",
        "advance": g.advance,
        "contours": [
            {"role": c.role, "points": [
                p.model_dump(mode="json", include={"x", "y", "smooth", "incoming", "outgoing"})
                for p in c.points
            ]} for c in g.contours
        ],
    }


def _topology(drawing):
    return [(c["role"], [(p["incoming"] is not None, p["outgoing"] is not None)
                         for p in c["points"]]) for c in drawing["contours"]]


def _relative(g, edit):
    if edit["op"] == "slant":
        return {"op": "transform", "glyph": g.id, "slant_degrees": edit["value"]}
    return {"op": "metrics", "glyph": g.id, "advance_delta": edit["value"]}


def _accents(family, letters, advances):
    """Keep the imported component references. Align direct canonical derivatives."""
    dependents = {char: [] for char in letters}
    for glyph in family.glyphs:
        nfd = normalize("NFD", glyph.char)
        if len(nfd) < 2 or nfd[0] not in letters:
            continue
        base = letters[nfd[0]]
        if not any(c.source == base.id for c in glyph.components):
            continue
        dependents[base.char].append(glyph.char)
        delta = base.advance - advances[base.char]
        if delta:
            glyph.advance += delta
            for c in glyph.components:
                if c.source != base.id:
                    c.x += delta / 2
    return dependents


def apply_drawings(family, overrides, locks, previews, decorations=()):
    """Build independent generated and locked alternatives. Only the latter exports."""
    from fontcel import edits

    def letters():
        return {g.char: g for g in family.glyphs if g.char and g.char in ascii_letters}

    if family.masters:
        raise ValueError("Only the single Regular source is supported")
    chars = letters()
    advances = {ch: g.advance for ch, g in chars.items()}
    if overrides:
        ops = [_relative(chars[e["glyph"]], e) for e in overrides]
        family = edits.apply_batch(family, ops).family
        chars = letters()

    if decorations:
        from .outline import decorate
        family = decorate(family, chars, decorations)
        chars = letters()

    generated = {}
    if locks:
        replacements = []
        for ch, lock in locks.items():
            g = chars[ch]
            generated[ch] = _snapshot(g)
            # Retain this import's glyph ID, so composites continue to reference
            # their base. Fontcel allocates fresh contour and node IDs locally.
            drawing = lock.to_dict()["drawing"]
            payload = g.model_dump()
            payload.update(contours=drawing["contours"], advance=drawing["advance"])
            replacements.append({"op": "put_glyph", "glyph": payload})
            # The snapshot already includes every edit preceding its lock.
            replacements.extend(_relative(g, e) for e in overrides[lock.after:] if e["glyph"] == ch)
        family = edits.apply_batch(family, replacements).family
        chars = letters()

    accents = _accents(family, chars, advances)
    if previews is not None:
        for ch, glyph in chars.items():
            current = _snapshot(glyph)
            item = {"current": current, "dependents": accents[ch], "incompatible": False}
            if ch in generated:
                item["generated"] = generated[ch]
                item["incompatible"] = _topology(current) != _topology(generated[ch])
            previews[ch] = item
    return family
