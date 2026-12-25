import io
import json
import unittest
from copy import deepcopy
from importlib.util import find_spec
from zipfile import ZipFile

from typecraft import project
from typecraft.compiler import compile_font
from typecraft.document import Document, History


def drawing(char, outline):
    return {"op": "drawing", "glyph": char, "drawing": outline}


def example():
    points = [dict(x=x, y=y, smooth=False, incoming=None, outgoing=None)
              for x, y in [(70, 0), (70, 700), (500, 0)]]
    return {"unicode": "U+0052", "master": "wght=400", "advance": 620,
            "contours": [{"role": "outline", "points": points}]}


class LockedDrawings(unittest.TestCase):
    def test_immutable_and_undoable(self):
        h = History(Document("Orbit"))
        outline = example()
        locked = h.apply([drawing("R", outline)], expected_revision=0)
        outline["contours"][0]["points"].clear()
        locked.to_dict()["locks"]["R"]["drawing"]["contours"].clear()
        h.apply([drawing("R", None)], expected_revision=1)
        self.assertFalse(h.current.locks)
        recovered = project.loads(project.dumps(h))
        self.assertEqual(recovered.undo(expected_revision=2), locked)
        self.assertEqual(locked.to_dict()["locks"]["R"]["drawing"], example())
        self.assertFalse(recovered.redo(expected_revision=3).locks)

    def test_identity_and_coordinate_bounds(self):
        base = Document("Orbit")
        for change in [
            {"master": "tmp"}, {"unicode": "U+0072"}, {"advance": True}, {"id": "external"},
            {"contours": []}, {"contours": example()["contours"] * 17},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                base.apply([drawing("R", example() | change)])
        for change in [
            {"x": float("nan")}, {"y": 4097}, {"incoming": [1, None]},
            {"outgoing": [10]}, {"id": "point"}, {"smooth": 1},
        ]:
            outline = example()
            outline["contours"][0]["points"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                base.apply([drawing("R", outline), drawing("R", None)])
        with self.assertRaises(ValueError):
            Document.from_dict(base.to_dict() | {"locks": {"R": {"after": 1, "drawing": example()}}})

    def test_reads_original_archives_and_rejects_drawings_in_v1(self):
        h = History(Document("Orbit"))

        def legacy():
            buffer = io.BytesIO()
            with ZipFile(io.BytesIO(project.dumps(h))) as original, ZipFile(buffer, "w") as archive:
                obj = json.loads(original.read("manifest.json"))
                archive.writestr("manifest.json", json.dumps(obj | {"version": 1}))
            return buffer.getvalue()

        self.assertEqual(project.loads(legacy()).current, h.current)
        h.apply([drawing("R", example())], expected_revision=0)
        with self.assertRaises(ValueError):
            project.loads(legacy())


@unittest.skipUnless(find_spec("pc") and find_spec("fontcel"), "See docs/compiler.md")
class RegenerationTests(unittest.TestCase):
    def test_custom_R_changed_a_and_accents_across_imports(self):
        from fontTools.ttLib import TTFont

        h = History(Document("Orbit"))
        advance = {"op": "glyph", "glyph": "R", "action": "advance", "value": 20}
        h.apply([advance], expected_revision=0)
        before = {}
        compile_font(h.current.to_dict(), glyphs=before)
        r = deepcopy(before["R"]["current"])
        r["contours"][0]["points"][0]["x"] += 12
        h.apply([drawing("R", r), drawing("a", before["a"]["current"])], expected_revision=1)
        h.apply([{"op": "set", "key": "width", "value": 1.15},
                 {"op": "set", "key": "a", "value": "double"}, advance], expected_revision=2)
        reopened = project.loads(project.dumps(h))
        after = {}
        locked = compile_font(reopened.current.to_dict(), glyphs=after)
        self.assertTrue(after["a"]["incompatible"])
        self.assertEqual(after["a"]["current"], before["a"]["current"])
        self.assertIn("á", after["a"]["dependents"])
        self.assertIn("Ŕ", after["R"]["dependents"])
        self.assertEqual(after["R"]["current"], r | {"advance": r["advance"] + 20})
        self.assertNotIn('"id"', json.dumps(reopened.current.to_dict()))
        self.assertNotEqual(after["R"]["generated"], after["R"]["current"])

        reopened.apply([drawing("a", None), drawing("R", None)], expected_revision=3)
        next_proof = {}
        released = compile_font(reopened.current.to_dict(), glyphs=next_proof)
        for char in "Ra":
            self.assertEqual(next_proof[char]["current"], after[char]["generated"])
        with TTFont(io.BytesIO(locked)) as a, TTFont(io.BytesIO(released)) as b:
            for base, dependent in [("a", "á"), ("R", "Ŕ")]:
                name = a.getBestCmap()[ord(dependent)]
                self.assertEqual(a["hmtx"][name][0], a["hmtx"][base][0])
                self.assertIn(base, a["glyf"][name].getComponentNames(a["glyf"]))
                self.assertNotEqual(a["glyf"][name].getCoordinates(a["glyf"])[0],
                                    b["glyf"][name].getCoordinates(b["glyf"])[0])
