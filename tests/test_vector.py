import io
import unittest
from importlib.util import find_spec
from unittest.mock import patch

from typecraft.vector import compile_vector

# Both contours deliberately use the same direction.
RING = {
    "advance": 620,
    "path": (
        "M 50 350 C 50 820 550 820 550 350 C 550 -120 50 -120 50 350 Z "
        "M 150 350 Q 150 580 300 580 Q 450 580 450 350 "
        "Q 450 120 300 120 Q 150 120 150 350 Z"
    ),
}
BAR = {"advance": 240, "path": "M-20 -300 L180 -300 L180 950 L-20 950 Z"}
SAMPLE = {"family": "Lunar Type", "glyphs": {"O": RING, "I": BAR}}


class VectorSourceTests(unittest.TestCase):
    def test_rejects_invalid_documents(self):
        for doc in [
            None, {}, SAMPLE | {"preset": "rounded"}, SAMPLE | {"family": "../source"},
            SAMPLE | {"family": "Lunar "}, SAMPLE | {"glyphs": []}, SAMPLE | {"glyphs": {}},
            SAMPLE | {"glyphs": {chr(0x4E00 + n): BAR for n in range(257)}},
        ]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                compile_vector(doc)

    def test_rejects_ambiguous_and_reserved_characters(self):
        for key in ["", "AB", 7, " ", "\n", "\ud800", "\u0301", "\u200b"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compile_vector(SAMPLE | {"glyphs": {key: BAR}})


@unittest.skipUnless(find_spec("fontcel"), "Install the engine using docs/compiler.md")
class VectorCompilerTests(unittest.TestCase):
    def test_mapping_metrics_and_no_implicit_fallback(self):
        from fontTools.ttLib import TTFont

        data = compile_vector(SAMPLE | {"glyphs": SAMPLE["glyphs"] | {"🚀": BAR}})
        with TTFont(io.BytesIO(data)) as font:
            self.assertEqual(font["head"].unitsPerEm, 1000)
            self.assertEqual(font["name"].getDebugName(1), "Lunar Type")
            self.assertEqual(font.getGlyphOrder()[:2], [".notdef", "space"])
            self.assertEqual(font["glyf"][".notdef"].numberOfContours, 2)
            self.assertEqual(font["glyf"]["space"].numberOfContours, 0)
            cmap = font.getBestCmap()
            self.assertEqual(set(cmap), set(map(ord, " OI🚀")))
            self.assertEqual(font["hmtx"][cmap[ord("I")]], (240, -20))
            self.assertEqual(font["hmtx"][cmap[ord("O")]], (620, 50))
            self.assertEqual(font["hhea"].ascent, 950)
            self.assertEqual(font["hhea"].descent, -300)
            self.assertGreaterEqual(font["OS/2"].usWinAscent, font["head"].yMax)
            self.assertGreaterEqual(font["OS/2"].usWinDescent, -font["head"].yMin)

    def test_rendered_counter_survives_cubic_conversion(self):
        from PIL import Image, ImageDraw, ImageFont

        font = ImageFont.truetype(io.BytesIO(compile_vector(SAMPLE)), 200)
        proof = Image.new("L", (140, 180))
        ImageDraw.Draw(proof).text((0, 160), "O", font=font, fill=255, anchor="ls")
        self.assertEqual(proof.getpixel((60, 90)), 0)
        self.assertEqual(proof.getpixel((20, 90)), 255)
        self.assertEqual(proof.getpixel((100, 90)), 255)
        self.assertEqual(proof.getpixel((2, 90)), 0)

    def test_byte_reproducibility_and_local_edits(self):
        from fontTools.ttLib import TTFont

        base = compile_vector(SAMPLE)
        with patch("fontTools.fontBuilder.timestampNow", return_value=3500000000):
            self.assertEqual(base, compile_vector(SAMPLE | {"glyphs": {"I": BAR, "O": RING}}))
        edit = compile_vector(SAMPLE | {"glyphs": {"I": RING, "O": RING}})
        with TTFont(io.BytesIO(base)) as a, TTFont(io.BytesIO(edit)) as b:
            i, o = (a.getBestCmap()[ord(c)] for c in "IO")
            self.assertNotEqual(a["glyf"][i].coordinates, b["glyf"][i].coordinates)
            self.assertEqual(a["glyf"][o].coordinates, b["glyf"][o].coordinates)

    def test_rejects_invalid_paths_and_metrics(self):
        paths = [
            None, "", " ", "<svg/>", "m0 0 l10 20 z", "M0 0 L10 20 L20 0", "M0 0 Z",
            "M0 0 L10 10 Z", "M1 2 Q3 4 5 Z", "M0 0 M10 0 L20 10 Z", "M0 0 L2.5 6 Z",
            "M0 0 L2001 0 L0 10 Z", "M0 -501 L100 0 L100 20 Z", "M0 0 L30 1201 L20 0 Z",
            BAR["path"] * 2, BAR["path"] * 17, "M0 0 " + "L1 2 " * 127 + "Z",
            "M0 0 L1 0 L1 10 Z" + " " * 4096,
        ]
        bad = [None, {}, BAR | {"src": "code.py"}, *(BAR | {"path": p} for p in paths),
               *(BAR | {"advance": a} for a in (True, 0, 2001, 5.1, float("nan")))]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(ValueError):
                compile_vector(SAMPLE | {"glyphs": {"x": item}})

    def test_missing_or_failed_sanitizer_blocks_export(self):
        with patch("fontcel.opentype.find_ots_sanitize", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Sanitizer"):
                compile_vector(SAMPLE)
        failure = {"status": "fail", "message": "rejected"}
        with patch("fontcel.validate._run_external_ots", return_value=failure) as ots:
            with self.assertRaisesRegex(RuntimeError, "rejected"):
                compile_vector(SAMPLE)
            self.assertEqual(ots.call_args.args[0][:4], b"\x00\x01\x00\x00")
