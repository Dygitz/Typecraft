import io
import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch

HAS_ENGINE = all(find_spec(name) for name in ("fontcel", "fontTools", "PIL", "uharfbuzz"))
if HAS_ENGINE:
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from PIL import Image, ImageChops

    from typecraft.specimen import render_specimen


def _fixture():
    def outline(*rectangles):
        pen = TTGlyphPen(None)
        for x, y, w, h in rectangles:
            pen.moveTo((x, y))
            pen.lineTo((x, y + h))
            pen.lineTo((x + w, y + h))
            pen.lineTo((x + w, y))
            pen.closePath()
        return pen.glyph()

    drawings = {
        ".notdef": outline((0, 0, 300, 300)),
        "space": outline(),
        "A": outline((0, 0, 400, 700)),
        "B": outline(),
        "E": outline((0, 0, 900, 100), (0, 600, 900, 100)),
        "I": outline((0, 200, 100, 300)),
        "T": outline((0, -300, 100, 1200)),
    }
    builder = FontBuilder(1000, isTTF=True)
    builder.setupGlyphOrder(list(drawings))
    builder.setupCharacterMap({32: "space", **{ord(c): c for c in "ABEIT"}})
    builder.setupGlyf(drawings)
    builder.setupHorizontalMetrics({name: (500, 0) for name in drawings})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    builder.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
    builder.setupPost()
    addOpenTypeFeaturesFromString(builder.font, "feature kern { pos A A -200; } kern;")
    output = io.BytesIO()
    builder.save(output)
    return output.getvalue()


@unittest.skipUnless(HAS_ENGINE, "Set up the engine as described in docs/compiler.md")
class SpecimenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ttf = _fixture()

    def test_reproducible_pixels_and_coordinates(self):
        png, report = render_specimen(self.ttf, "A")
        self.assertEqual((png, report), render_specimen(self.ttf, "A"))
        self.assertEqual(report, json.loads(json.dumps(report)))
        self.assertEqual(report["issues"], [])
        with Image.open(io.BytesIO(png)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (report["width"], report["height"]))
            glyph = report["glyphs"][0]
            self.assertEqual(glyph["y"], report["baseline"])
            self.assertEqual(glyph["advance"], 48)
            self.assertEqual(glyph["ink"][3], report["baseline"])
            self.assertEqual(list(ImageChops.invert(image).getbbox()), glyph["ink"])

    def test_real_kerning_and_ink_collision(self):
        _, report = render_specimen(self.ttf, "AA")
        first, second = report["glyphs"]
        self.assertAlmostEqual(first["advance"], 28.8)
        self.assertAlmostEqual(second["x"] - first["x"], first["advance"])
        self.assertEqual(report["issues"], [{"code": "collision", "glyph": 1, "other": 0}])

    def test_interlocking_shapes_do_not_collide(self):
        _, report = render_specimen(self.ttf, "EI")
        bars, stem = report["glyphs"]
        self.assertGreater(bars["ink"][2], stem["ink"][2])
        self.assertLess(bars["ink"][1], stem["ink"][1])
        self.assertGreater(bars["ink"][3], stem["ink"][3])
        self.assertEqual(report["issues"], [])

    def test_overflow_is_visible_and_reported(self):
        _, report = render_specimen(self.ttf, "T")
        self.assertEqual(report["issues"], [{"code": "overflow", "glyph": 0}])
        top, bottom = report["clip"]
        self.assertEqual(top, report["baseline"] - 77)
        self.assertEqual(bottom, report["baseline"] + 20)
        _, y1, _, y2 = report["glyphs"][0]["ink"]
        self.assertTrue(0 < y1 < top < bottom < y2 < report["height"])

    def test_space_blank_missing_and_codepoint_index(self):
        _, report = render_specimen(self.ttf, " 🦉B")
        space, missing, blank = report["glyphs"]
        self.assertIsNone(space["ink"])
        self.assertEqual(missing["gid"], 0)
        self.assertIsNotNone(missing["ink"])
        self.assertEqual(blank["cluster"], 2)
        self.assertEqual(report["issues"], [
            {"code": "missing", "glyph": 1}, {"code": "blank", "glyph": 2}
        ])

    def test_reject_bad_inputs_before_shaping(self):
        with patch("typecraft.specimen.hb.Face") as face:
            for bad_text in ("", "\n", "\x00", "X" * 65, None, b"A"):
                with self.subTest(text=bad_text), self.assertRaises(ValueError):
                    render_specimen(self.ttf, bad_text)
            for bad_font in (None, b"wOF2", self.ttf + bytes(8 << 20)):
                with self.assertRaises(ValueError):
                    render_specimen(bad_font, "A")
            with self.assertRaisesRegex(ValueError, "Sanitizer"):
                render_specimen(self.ttf[:100], "A")
            face.assert_not_called()

    def test_missing_sanitizer_fails_closed(self):
        with patch("typecraft.specimen.find_ots_sanitize", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Sanitizer"):
                render_specimen(self.ttf, "A")
