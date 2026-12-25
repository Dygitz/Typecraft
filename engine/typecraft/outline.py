"""Resolve decorative recipes against the generated glyph, in font units."""
from math import ceil
import pathops

from .decoration import commands, letters
from .glyphs import _snapshot, _validate

_DROP = ("M0 0 L100 0 C100 15 69 6 69 43 C69 67 78 67 78 80 "
         "C78 106 22 106 22 80 C22 67 31 66 31 43 C31 6 0 15 0 0 Z")
_SPIKE = "M0 0 L50 100 L100 0 Z"


def _motif(text):
    path = pathops.Path()
    for cmd, args in commands(text):
        if cmd == "M":
            path.moveTo(*args)
        elif cmd == "L":
            path.lineTo(*args)
        elif cmd == "H":
            path.lineTo(args[0], y)
        elif cmd == "V":
            path.lineTo(x, args[0])
        elif cmd == "Q":
            path.quadTo(*args)
        elif cmd == "C":
            path.cubicTo(*args)
        else:
            path.close()
            continue
        if cmd == "H":
            x = args[0]
        elif cmd == "V":
            y = args[0]
        else:
            x, y = args[-2:]
    path.fillType = pathops.FillType.EVEN_ODD
    path.simplify()
    if path.area < 1 or len(path.verbs) > 160:
        raise ValueError("Draw a simpler closed shape with a visible area")
    return path


def _anchors(path, top):
    """Find solid runs just inside the extreme, including curved bowls and diagonals."""
    left, low, right, high = path.bounds
    direction = 1 if top else -1
    edge = high if top else low
    step = max(3, (right - left) / 240)
    level = edge - direction * min(16, (high - low) / 4)
    start = None
    runs = []
    for i in range(ceil((right - left) / step) + 2):
        x = left + i * step
        if path.contains((x, level)):
            if start is None:
                start = x
        elif start is not None:
            runs.append((start, x - step))
            start = None
    for a, b in sorted(runs, key=lambda r: r[0] - r[1])[:4]:
        count = 2 if b - a > 195 else 1
        for j in range(count):
            center = a + (b - a) * (j + 1) / (count + 1)
            y = level
            while direction * (edge - y) > 2 and path.contains((center, y + direction * 2)):
                y += direction * 2
            yield center, y, max(16, (b - a) / count)


def _edge(path, layer, char):
    kind = layer["effect"]
    top = kind in ("top", "spikes")
    motif = _motif({"drips": _DROP, "spikes": _SPIKE}.get(kind, layer.get("path")))
    anchors = list(_anchors(path, top))
    if not anchors:
        raise ValueError(f"No visible edge on {char}. Try a different motif.")
    if kind == "drips":
        # Exposed undersides of crossbars get a shorter drop when space permits.
        for contour in path.contours:
            if contour.clockwise:
                continue
            for verb, points in contour:
                if verb == pathops.PathVerb.LINE:
                    x, y = points[0]
                    if x - px > 145 and abs(y - py) < 1 and y > path.bounds[1] + 145:
                        mid = (px + x) / 2
                        if not any(path.contains((mid, y - dy)) for dy in range(5, 136, 5)):
                            anchors.append((mid, y, 95))
                if points:
                    px, py = points[-1]
    for i, (x, y, width) in enumerate(anchors[:6]):
        # Stable variation across letters, independent of Python's randomized hash.
        scale = 1 if not i or kind != "drips" else .45 + ((ord(char) * 17 + i * 31) % 45) / 100
        height = layer["size"] * scale
        span = min(width * .83, height * (.73 if kind == "drips" else 1))
        sign = 1 if top else -1
        stamp = motif.transform(span / 100, 0, 0, sign * height / 100,
                                x - span / 2, y - sign * min(8, height * .2))
        path = pathops.op(path, stamp, pathops.PathOp.UNION)
    return path


def decorate(family, chars, layers):
    from fontcel import edits
    from fontcel.drawing import ink_path, path_contours

    replacements = []
    for char, glyph in chars.items():
        active = [layer for layer in layers if char in letters(layer["target"])]
        if not active:
            continue
        path = ink_path(glyph.contours)
        left, low, right, high = path.bounds
        for layer in active:
            kind = layer["effect"]
            if kind in ("add", "cut", "replace"):
                motif = _motif(layer["path"]).transform(
                    (right - left) / 100, 0, 0, (low - high) / 100, left, high)
                if kind == "replace":
                    path = motif
                    path.simplify()
                else:
                    op = pathops.PathOp.UNION if kind == "add" else pathops.PathOp.DIFFERENCE
                    path = pathops.op(path, motif, op)
            else:
                path = _edge(path, layer, char)
            if path.area < 1 or len(path.verbs) > 192:
                raise ValueError(f"Decoration erased {char} or made it too complex. Simplify the shape.")
        drawing = _snapshot(glyph.model_copy(update={"contours": path_contours(path)}))
        _validate(char, drawing)
        payload = glyph.model_dump()
        payload["contours"] = drawing["contours"]
        replacements.append({"op": "put_glyph", "glyph": payload})
    return edits.apply_batch(family, replacements).family if replacements else family
