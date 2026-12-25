import io
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from typecraft.compiler import compile_font
from typecraft.document import PRESETS
from typecraft.variable import _check_masters, prepare_source

ENGINES = find_spec("pc") and find_spec("fontcel")
BASE = {"family": "Orbit Sans", "preset": "geometric"}


@unittest.skipUnless(ENGINES, "See docs/compiler.md")
class VariableTests(unittest.TestCase):
    def test_explicit_collapsed_handles_survive_the_import(self):
        from fontcel import ufo
        from ufoLib2 import Font

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.ufo"
            source = Font()
            pen = source.newGlyph("A").getPen()
            pen.moveTo((0, 0))
            pen.curveTo((0, 0), (20, 40), (20, 40))
            pen.lineTo((70, 0))
            pen.closePath()
            source.save(path)
            prepare_source(path)
            with Font.open(path) as saved:
                points = ufo.read_drawing(saved["A"], {})["contours"][0].points
            self.assertEqual(points[0].outgoing, (0, 0))
            self.assertEqual(points[1].incoming, (20, 40))
            self.assertIsNone(points[0].incoming)
            self.assertIsNone(points[1].outgoing)

    def test_master_mismatch_reports_name_and_reason(self):
        from types import SimpleNamespace as Obj
        family = Obj(axes=[Obj(tag="wght", minimum=400, default=400, maximum=700)],
                     masters=[Obj(weight=700, sparse=False)], glyphs=[Obj(id="session-id")])
        problems = [{"glyph": "session-id", "reason": "control handles"}]
        with patch("fontcel.masters.compatibility", return_value=problems), \
             patch("fontcel.model.glyph_name", return_value="R"), \
             self.assertRaisesRegex(RuntimeError, r"R \(control handles\)"):
            _check_masters(family)

    def test_regular_only_lock_is_never_silently_replaced(self):
        points = [dict(x=x, y=y, smooth=False, incoming=None, outgoing=None)
                  for x, y in [(0, 0), (0, 100), (100, 0)]]
        drawing = dict(unicode="U+0052", master="wght=400", advance=300,
                       contours=[dict(role="outline", points=points)])
        doc = BASE | {"locks": {"R": {"after": 0, "drawing": drawing}}}
        with self.assertRaisesRegex(RuntimeError, "locked letters: R"):
            compile_font(doc, "vttf")

    def _shape(self, data, weight):
        import uharfbuzz as hb
        font = hb.Font(hb.Face(data))
        font.set_variations({"wght": weight})
        buf = hb.Buffer()
        buf.add_str("RŔAVĽďľť")
        buf.guess_segment_properties()
        hb.shape(font, buf)
        ids = [g.codepoint for g in buf.glyph_infos]
        self.assertEqual(len(ids), 8)
        self.assertNotIn(0, ids)
        widths = [pos.x_advance for pos in buf.glyph_positions]
        self.assertTrue(all(w > 0 for w in widths))
        self.assertEqual(widths[0], widths[1])
        return ids, widths

    def _check_slab_caron(self, glyphs):
        from fontTools.pens.recordingPen import RecordingPen

        def drawing(name):
            pen = RecordingPen()
            glyphs[name].draw(pen)
            return pen.value

        components = dict(args for op, args in drawing("Lcaron") if op == "addComponent")
        dx, dy = components["caronvert"][-2:]
        mark = [(x + dx, y + dy) for _, args in drawing("caronvert") for x, y in args]
        bottom = min(y for x, y in mark)
        serif = max(x for _, args in drawing("L") for x, y in args if y >= bottom)
        self.assertGreater(min(x for x, y in mark) - serif, 25)
        self.assertLess(max(x for x, y in mark), glyphs["Lcaron"].width)

    def test_interpolation_and_shaping_across_all_presets(self):
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.ttLib import TTFont
        for preset in sorted(PRESETS):
            with self.subTest(preset=preset):
                report = {}
                data = compile_font(BASE | {"preset": preset}, "vttf", report=report)
                self.assertEqual(report["format"], "vttf")
                self.assertEqual(report["warnings"], [])
                with TTFont(io.BytesIO(data)) as f:
                    self.assertTrue({"gvar", "HVAR", "STAT", "GSUB", "GPOS"} <= set(f.keys()))
                    axis, = f["fvar"].axes
                    self.assertEqual((axis.axisTag, axis.minValue, axis.defaultValue, axis.maxValue),
                                     ("wght", 400, 400, 700))
                    self.assertEqual([i.coordinates["wght"] for i in f["fvar"].instances], [400, 700])
                    xs = []
                    for weight in [400, 550, 700]:
                        pen = RecordingPen()
                        glyphs = f.getGlyphSet(location={"wght": weight})
                        if preset == "slab":
                            self._check_slab_caron(glyphs)
                        glyphs["H"].draw(pen)
                        xs.append(pen.value[0][1][0][0])
                    self.assertNotEqual(xs[0], xs[2])
                    self.assertAlmostEqual(xs[1], (xs[0] + xs[2]) / 2, delta=1)
                ids, widths = zip(*(self._shape(data, w) for w in [400, 550, 700]))
                self.assertEqual(ids[0], ids[1])
                self.assertEqual(ids[0], ids[2])
                self.assertNotEqual(widths[0], widths[2])
                for regular, middle, bold in zip(*widths):
                    self.assertAlmostEqual(middle, (regular + bold) / 2, delta=2)

    def test_variable_web_export_replays_relative_edits_on_both_masters(self):
        from fontTools.ttLib import TTFont

        overrides = [dict(glyph="R", op="slant", value=12), dict(glyph="R", op="advance", value=25)]
        data = compile_font(BASE | {"overrides": overrides}, "vwoff2")
        self.assertEqual(data[:4], b"wOF2")
        with TTFont(io.BytesIO(data)) as web:
            self.assertIn("gvar", web)
            web.flavor = None
            sfnt = io.BytesIO()
            web.save(sfnt)
        # Unedited R in the pinned geometric sources advances 644 / 635 units.
        for weight, expected in [(400, 669), (550, 665), (700, 660)]:
            self.assertAlmostEqual(self._shape(sfnt.getvalue(), weight)[1][0], expected, delta=1)

    def test_static_cff_preserves_composed_letters_and_reports_caronvert(self):
        from fontTools.pens.recordingPen import RecordingPen
        from fontTools.ttLib import TTFont

        report = {}
        data = compile_font(BASE | {"preset": "slab"}, "otf", report=report)
        self.assertEqual(data[:4], b"OTTO")
        self.assertEqual(report["format"], "otf")
        self.assertGreater(report["checks"], 0)
        self.assertEqual(len(report["warnings"]), 1)
        self.assertIn("caronvert", report["warnings"][0])
        with TTFont(io.BytesIO(data)) as f:
            self.assertIn("CFF ", f)
            self.assertNotIn("fvar", f)
            glyphs = f.getGlyphSet()

            def contours(char):
                pen = RecordingPen()
                glyphs[f.getBestCmap()[ord(char)]].draw(pen)
                return sum(op == "moveTo" for op, _ in pen.value)

            for char, accented in zip("Ldlt", "Ľďľť"):
                self.assertEqual(contours(accented), contours(char) + 1)
