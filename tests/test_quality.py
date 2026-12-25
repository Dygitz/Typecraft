"""Validate real generated binaries, including damaged but parseable exports."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from test_proof import BRIEF, HAS_ENGINE
from typecraft import project, quality, revise
from typecraft.vector import compile_vector
from typecraft.vector_history import VectorHistory

BAR = {"advance": 180, "path": "M40 0 L40 700 L140 700 L140 0 Z"}
LETTERS = "AVTonnO.,!"
PRINTABLE = "".join(map(chr, range(32, 127)))


def source(letters):
    return {"family": "Display", "glyphs": {c: BAR for c in letters}}


def modified(data, change):
    from fontTools.ttLib import TTFont

    output = io.BytesIO()
    with TTFont(io.BytesIO(data)) as font:
        change(font)
        font.save(output)
    return output.getvalue()


@unittest.skipUnless(HAS_ENGINE, "Install the engine using docs/compiler.md")
class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ttf = compile_vector(source(LETTERS))
        cls.full = compile_vector(source(PRINTABLE[1:]))

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def inspect(self, data, *, complete=False, expected=LETTERS):
        report = quality.inspect_font(data, expected=expected, complete=complete)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        return report

    def test_gated_subset_and_full_coverage(self):
        full = self.inspect(self.full, complete=True, expected=PRINTABLE)
        quality.require_export(full)
        self.assertEqual(full["covered"], PRINTABLE)
        self.assertEqual(full["missing"], "")
        subset = self.inspect(self.ttf)
        quality.require_export(subset)
        self.assertIn("B", subset["missing"])
        with self.assertRaisesRegex(ValueError, "subset proof"):
            quality.require_export(self.inspect(self.ttf, complete=True))
        # A deliberate proof must still exactly match its source.
        for expected in [LETTERS + "B", LETTERS[1:]]:
            with self.assertRaisesRegex(ValueError, "source"):
                quality.require_export(self.inspect(self.ttf, expected=expected))

    def test_sanitizer_and_integrity_fail_closed(self):
        for bad in (None, b"wOF2", b"\x00\x01\x00\x00", self.ttf[:-32], bytes(8 * 1024 * 1024 + 1)):
            with self.assertRaises(ValueError):
                quality.require_export(self.inspect(bad))
        with patch("typecraft.specimen.find_ots_sanitize", return_value=None):
            self.assertEqual(self.inspect(self.ttf)["errors"][0]["code"], "sanitizer")
        from fontTools.ttLib import TTFont
        with TTFont(io.BytesIO(self.ttf)) as face:
            index = face.reader.tables["head"].offset + 8
        damaged = bytearray(self.ttf)
        damaged[index] ^= 1
        self.assertEqual(self.inspect(bytes(damaged))["errors"][0]["code"], "checksum")

    def test_block_wrong_map_blank_ink_bad_metrics_and_invalid_advance(self):
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        def swap(face):
            for table in face["cmap"].tables:
                table.cmap.update({65: "uni0056", 86: "uni0041"})

        for code, change in [
            ("cmap", swap),
            ("outline", lambda f: f["glyf"].__setitem__("uni0041", TTGlyphPen(None).glyph())),
            ("clipping", lambda f: setattr(f["OS/2"], "usWinAscent", 300)),
            ("advance", lambda f: f["hmtx"].__setitem__("uni0041", (0, 40))),
            ("bearing", lambda f: f["hmtx"].__setitem__("uni0041", (180, 42))),
        ]:
            with self.subTest(code=code):
                report = self.inspect(modified(self.ttf, change))
                self.assertIn((code, "A"), {(e["code"], e["glyphs"]) for e in report["errors"]})
                with self.assertRaises(ValueError):
                    quality.require_export(report)

    def test_real_gpos_pair_collision_warning_and_broken_spacing_gate(self):
        from fontTools.feaLib.builder import addOpenTypeFeaturesFromString

        def kern(value):
            feature = f"feature kern {{pos uni0041 uni0056 {value};}} kern;"
            return self.inspect(modified(self.ttf, lambda f: addOpenTypeFeaturesFromString(f, feature)))

        tight = kern(-95)
        self.assertEqual(tight["kerning"], {"AV": -95})
        self.assertIn(("collision", "AV"), {(w["code"], w["glyphs"]) for w in tight["warnings"]})
        quality.require_export(tight)
        self.assertFalse(kern(-20)["warnings"])
        with self.assertRaisesRegex(ValueError, "AV"):
            quality.require_export(kern(-180))

    def test_cli_reopen_validate_and_never_overwrite(self):
        archive = self.root / "design.typecraft"
        path = self.root / "out"
        project.save(archive, VectorHistory(source(LETTERS), BRIEF))
        original = archive.read_bytes()
        self.enterContext(patch("typecraft.provider._post", side_effect=AssertionError))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        args = ["export", str(archive), str(path)]
        with self.assertRaises(SystemExit):
            revise.main(args)
        self.assertFalse(path.exists())
        with patch.object(revise, "compile_vector", return_value=self.full), self.assertRaises(SystemExit):
            revise.main(args + ["--proof"])
        self.assertFalse(path.exists())
        revise.main(args + ["--proof"])
        self.assertEqual((path / "proof.ttf").read_bytes(), self.ttf)
        self.assertEqual(json.loads((path / "quality.json").read_bytes()), self.inspect(self.ttf))
        with self.assertRaises(SystemExit):
            revise.main(args + ["--proof"])
        self.assertEqual((path / "proof.ttf").read_bytes(), self.ttf)
        self.assertEqual(archive.read_bytes(), original)

    def test_complete_export_and_read_only_cli(self):
        folder = self.root / "complete"
        history = VectorHistory(source(PRINTABLE[1:]), BRIEF)
        reopened = project.loads(project.dumps(history), allow_generated=True)
        report = revise.export(reopened, folder, complete=True)
        data = folder / "proof.ttf"
        self.assertEqual(data.read_bytes(), self.full)
        with redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(quality.main([str(data)]), 0)
        self.assertEqual(json.loads(stream.getvalue()), report)
        proof = self.root / "subset.ttf"
        proof.write_bytes(self.ttf)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(quality.main([str(proof)]), 1)
            self.assertEqual(quality.main([str(proof), "--proof", "--expected", LETTERS]), 0)
        self.assertEqual(proof.read_bytes(), self.ttf)
