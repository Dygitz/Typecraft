"""Bridge Punchcutter's two-master designspace to the pinned Fontcel importer."""

from math import ceil
from pathlib import Path

from .glyphs import apply_drawings


def _separate_slab_caron(font) -> bool:
    """Keep the vertical caron clear of the slab L's projecting top serif."""
    composite = font["Lcaron"]
    mark = next(c for c in composite.components if c.baseGlyph == "caronvert")
    points = [p for contour in font["caronvert"].contours for p in contour.points]
    bottom = min(p.y for p in points) + mark.transformation.dy
    serif = max(p.x for c in font["L"].contours for p in c.points if p.y >= bottom)
    left = min(p.x for p in points) + mark.transformation.dx
    if left > serif:
        return False
    # A 32-unit gap in the 1,000-unit em leaves room for quadratic rounding.
    mark.transformation = mark.transformation.translate(ceil(serif + 32 - left), 0)
    right = max(p.x for p in points) + mark.transformation.dx
    composite.width = max(composite.width, ceil(right + 10))
    return True


def prepare_source(source: Path, *, slab: bool = False) -> None:
    """Annotate generated UFOs so a collapsed cubic handle remains present.

    Fontcel normally treats a handle coinciding with its node as absent.
    Its native UFO round-trip metadata disambiguates that case. Punchcutter
    emits closed contours, so the neighbors of the first node wrap around.
    """
    from fontcel.ufo import NS
    from ufoLib2 import Font

    with Font.open(source, lazy=False) as font:
        changed = slab and _separate_slab_caron(font)
        for glyph in font:
            for ci, contour in enumerate(glyph.contours):
                pts = contour.points
                for i, node in enumerate(pts):
                    if not node.type:
                        continue
                    prev, nxt = pts[i - 1], pts[(i + 1) % len(pts)]
                    flags = [not p.type and (p.x, p.y) == (node.x, node.y)
                             for p in (prev, nxt)]
                    if any(flags):
                        node.identifier = node.identifier or f"tc_{ci}_{i}"
                        glyph.lib.setdefault(NS + "handlePresence", {})[node.identifier] = flags
                        changed = True
        if changed:
            font.save()


def _check_masters(family) -> None:
    from fontcel import masters
    from fontcel.model import glyph_name

    axes = [(a.tag, a.minimum, a.default, a.maximum) for a in family.axes]
    if (axes != [("wght", 400, 400, 700)] or len(family.masters) != 1
            or family.masters[0].weight != 700 or family.masters[0].sparse):
        raise RuntimeError("Expected complete Regular (400) and Bold (700) weight masters")
    problems = masters.compatibility(family)
    if problems:
        names = {g.id: glyph_name(g) for g in family.glyphs}
        details = list(dict.fromkeys(
            f"{names[item['glyph']]} ({item['reason']})" for item in problems
        ))
        raise RuntimeError("Incompatible Regular and Bold outlines: " + ", ".join(details[:8])
                           + ". Adjust the design or export a static font.")


def compile_variable(path: Path, overrides: list[dict], *, web: bool) -> bytes:
    from fontcel import designspace, sources

    # The pinned importer resolves per-master glyph and component identifiers
    # by name and maps kerning to the base IDs. Only read our generated files.
    family = designspace._decode_designspace_doc(path.resolve(), path.parent.resolve())
    _check_masters(family)
    if overrides:
        # Recreate each master independently so letter edits and dependent
        # accents retain the proportions of that master, including at Bold.
        master = family.masters[0]
        bold = designspace._master_family(family, master)
        regular = designspace._master_family(family, None)
        bold = apply_drawings(bold, overrides, {}, None)
        regular = apply_drawings(regular, overrides, {}, None)
        family.glyphs = regular.glyphs
        master.drawings = {g.id: sources.capture(g) for g in bold.glyphs}
        _check_masters(family)

    return designspace.compile_variable(family, web_flavor="woff2" if web else None)
