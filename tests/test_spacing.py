"""Use real TrueType contours, sanitization, pair shaping and rasterization."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from test_proof import BRIEF, HAS_ENGINE
from typecraft.spacing import compile_spaced, main, propose_spacing, space_proof
from typecraft.vector import compile_vector


def glyph(advance, path):
    return {"advance": advance, "path": path}


SOURCE = {"family": "Silver", "glyphs": {
    "A": glyph(600, "M50 0 L260 700 L340 700 L550 0 L450 0 L300 500 L150 0 Z"),
    "V": glyph(600, "M50 700 L260 0 L340 0 L550 700 L450 700 L300 200 L150 700 Z"),
    "T": glyph(600, "M50 700 L550 700 L550 600 L350 600 L350 0 L250 0 L250 600 L50 600 Z"),
    "o": glyph(600, "M50 250 Q50 500 300 500 Q550 500 550 250 Q550 0 300 0 Q50 0 50 250 Z "
                    "M150 250 Q150 400 300 400 Q450 400 450 250 Q450 100 300 100 Q150 100 150 250 Z"),
    "O": glyph(600, "M20 350 C20 830 580 830 580 350 C580 -130 20 -130 20 350 Z "
                    "M130 350 C130 670 470 670 470 350 C470 30 130 30 130 350 Z"),
    "n": glyph(580, "M40 0 L40 500 L140 500 L140 450 Q520 620 520 300 L520 0 L420 0 "
                    "L420 290 Q420 500 140 360 L140 0 Z"),
    ".": glyph(240, "M60 0 L60 100 L160 100 L160 0 Z"),
    ",": glyph(240, "M60 -100 L80 100 L180 100 L100 -100 Z"),
}}
SAMPLE = "AV To nn OO o.,"
BAR = "M0 0 L0 500 L400 500 L400 0 Z"


def advances(data, text, enabled):
    import uharfbuzz as hb

    font = hb.Font(hb.Face(data))
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": enabled})
    return [p.x_advance for p in buf.glyph_positions]


@unittest.skipUnless(HAS_ENGINE, "See docs/compiler.md")
class SpacingTests(unittest.TestCase):
    def test_contour_whitespace_and_pair_export(self):
        from fontTools.ttLib import TTFont
        from typecraft.specimen import render_specimen

        original = deepcopy(SOURCE)
        result = propose_spacing(SOURCE, SAMPLE)
        self.assertEqual(SOURCE, original)
        report, pairs = result["report"], result["pairs"]
        self.assertEqual(set(report["gaps"]), {"AV", "To", "nn", "OO", "o.", ".,"})
        self.assertEqual(report["measurements"]["A"], {"left": 50, "right": 50, "advance": 600})
        # Sloping edges create more space than a rectangular bearing calculation.
        self.assertGreater(report["gaps"]["AV"]["before"], 200)
        self.assertGreater(report["gaps"]["To"]["before"], 200)
        self.assertLess(pairs["AV"], 0)
        self.assertLess(pairs["To"], 0)
        self.assertTrue(all(0 < abs(v) <= 100 for v in pairs.values()))
        self.assertTrue(all(abs(v) <= 32 for v in report["advanceChanges"].values()))
        self.assertTrue(report["advanceChanges"])
        self.assertFalse(report["issuesAfter"])
        data = result["font"]
        self.assertEqual(compile_spaced(result["source"], pairs), data)
        with TTFont(io.BytesIO(data)) as font:
            self.assertIn("GPOS", font)
            self.assertEqual(set(font.getBestCmap()), {32, *map(ord, SOURCE["glyphs"])})
        for pair in report["gaps"]:
            default = advances(data, pair, False)
            self.assertEqual(default, [result["source"]["glyphs"][c]["advance"] for c in pair])
            self.assertEqual(advances(data, pair, True), [default[0] + pairs.get(pair, 0), default[1]])
        self.assertEqual(result["before"], render_specimen(compile_vector(SOURCE), SAMPLE)[0])
        self.assertEqual(result["after"], render_specimen(data, SAMPLE)[0])
        self.assertNotEqual(result["before"], result["after"])

    def test_locked_and_previously_kerned_pairs_survive(self):
        old = {"AV": -30, "To": -80}
        result = propose_spacing(SOURCE, "AV A. T.", locks="V", pairs=old)
        for c in "AVT":
            self.assertEqual(result["source"]["glyphs"][c], SOURCE["glyphs"][c])
        for pair, delta in old.items():
            self.assertEqual(result["pairs"][pair], delta)
        self.assertTrue(result["report"]["gaps"]["AV"]["locked"])
        untouched = propose_spacing(SOURCE, SAMPLE, locks=list(SOURCE["glyphs"]), pairs=old)
        self.assertEqual(untouched["pairs"], old)
        self.assertEqual(untouched["font"], compile_spaced(SOURCE, old))
        self.assertEqual(untouched["before"], untouched["after"])

    def test_collision_repair_and_deliberately_tight_design(self):
        source = {"family": "Test", "glyphs": {"H": glyph(360, BAR)}}
        fix = propose_spacing(source, "HH")
        self.assertEqual(fix["report"]["issuesBefore"][0]["code"], "collision")
        self.assertEqual(fix["report"]["issuesAfter"], [])
        self.assertGreater(fix["pairs"]["HH"], 0)
        self.assertLessEqual(fix["pairs"]["HH"], 100)
        locked = propose_spacing(source, "HH", locks="H")
        self.assertEqual(locked["report"]["issuesBefore"], locked["report"]["issuesAfter"])
        source["glyphs"]["H"]["advance"] = 410
        tight = propose_spacing(source, "HH", gap=10)
        self.assertEqual(tight["report"]["gaps"]["HH"]["after"], 10)
        self.assertEqual(tight["report"]["issuesAfter"], [])

    def test_unseen_overhang_and_disjoint_ink(self):
        source = deepcopy(SOURCE)
        source["glyphs"]["J"] = glyph(400, "M-50 0 L-50 500 L320 500 L320 0 Z")
        source["glyphs"]["'"] = glyph(120, "M20 600 L20 700 L100 700 L100 600 Z")
        adjusted = propose_spacing(source, "AV .'")
        self.assertEqual(adjusted["source"]["glyphs"]["A"], SOURCE["glyphs"]["A"])
        self.assertLess(adjusted["pairs"]["AV"], 0)
        self.assertEqual(adjusted["report"]["gaps"][".'"]["status"], "no_shared_rows")
        self.assertEqual(adjusted["source"]["glyphs"]["."], SOURCE["glyphs"]["."])

    def test_reject_missing_characters_and_invalid_pairs(self):
        for text in ("AZ", "A A", "AA\n", "A" * 65, "ØØ"):
            with self.subTest(sample=text), self.assertRaises(ValueError):
                propose_spacing(SOURCE, text)
        for options in ({"gap": 9}, {"gap": True}, {"gap": 161}, {"locks": "Z"}):
            with self.assertRaises(ValueError):
                propose_spacing(SOURCE, "AV", **options)
        for pairs in (None, [], {"AV": 500}, {"AV": -101}, {"AV": True}, {"AV": 0},
                      {"AB": -10}, {"A": -20}, {" A": -5}, {"AV": 0.5}, {"} kern;": 5}):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                compile_spaced(SOURCE, pairs)
        with self.assertRaises(ValueError):
            compile_spaced({"family": "Test", "glyphs": {"H": glyph(20, BAR)}}, {"HH": -20})

    def test_recheck_final_export_after_kerning(self):
        from fontcel import validate

        original = validate.validate_bytes

        def fail_second(data, **kwargs):
            if b"GPOS" in data:
                self.assertTrue(kwargs["run_ots"])
                return {"ok": False}
            return original(data, **kwargs)

        with patch.object(validate, "validate_bytes", side_effect=fail_second):
            with self.assertRaisesRegex(ValueError, "OpenType validation"):
                compile_spaced(SOURCE, {"AV": -30})

    def test_cli_review_accept_and_reuse_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proof = root / "input"
            proof.mkdir()
            for name, obj in (("source", SOURCE), ("brief", BRIEF), ("locks", ["O"])):
                (proof / f"{name}.json").write_text(json.dumps(obj))
            args = ["--proof", str(proof), "--sample", SAMPLE, "--locked", "n", "--output"]
            with redirect_stdout(io.StringIO()):
                main([*args, str(root / "preview")])
                main([*args, str(root / "publish"), "--accept"])
            self.assertEqual({p.name for p in (root / "preview").iterdir()},
                             {"report.json", "before.png", "after.png"})
            accepted = root / "publish" / "accepted"
            self.assertEqual(json.loads((accepted / "locks.json").read_bytes()), ["O", "n"])
            before = (root / "preview" / "after.png").read_bytes()
            self.assertEqual(before, (accepted / "specimen.png").read_bytes())
            pairs = json.loads((accepted / "kerning.json").read_bytes())
            self.assertNotIn("nn", pairs)
            self.assertNotIn("OO", pairs)
            self.assertEqual(compile_spaced(json.loads((accepted / "source.json").read_bytes()), pairs),
                             (accepted / "proof.ttf").read_bytes())
            again = space_proof(accepted, sample="To", output=root / "another")
            self.assertEqual(again["originalPairs"], pairs)
            with self.assertRaises(FileExistsError):
                space_proof(proof, sample=SAMPLE, output=accepted, accept=True)
            self.assertEqual(json.loads((proof / "source.json").read_bytes()), SOURCE)
