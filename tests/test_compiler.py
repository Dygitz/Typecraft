import io
import plistlib
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from typecraft.compiler import _normalize_groups, compile_font

BASE = {"family": "Orbit Sans", "preset": "geometric", "design": {"width": 1.05}}


class CompilerTests(unittest.TestCase):
    def test_invalid_documents_never_reach_the_engines(self):
        for delta in [
            {"family": "../escape"},
            {"family": "Name "},
            {"preset": "other"},
            {"glyphs": "script.py"},
            {"design": {"mode": "remix"}},
            {"design": {"width": float("nan")}},
            {"design": {"contrast": True}},
            {"design": {"a": "triple"}},
            {"overrides": [{"glyph": "RR", "op": "slant", "value": 3}]},
            {"overrides": [{"glyph": "R", "op": "script", "value": 3}]},
            {"overrides": [{"glyph": "R", "op": "advance", "value": 201}]},
            {"overrides": [{"glyph": "R", "op": "slant", "value": 10}] * 257},
        ]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                compile_font(BASE | delta)
        with self.assertRaises(ValueError):
            compile_font(BASE, "zip")

    def test_library_exit_does_not_terminate_the_app(self):
        with patch("typecraft.compiler._render", side_effect=SystemExit("build failed")):
            with self.assertRaisesRegex(RuntimeError, "build failed"):
                compile_font(BASE)

    def test_kerning_aliases_preserve_members_and_both_pair_sides(self):
        groups = {
            "public.kern1.tc_0": ["r"],
            "public.kern1.a.ss01": ["a.ss01", "aacute.ss01"],
            "public.kern2.a.ss01": ["a.ss01", "agrave.ss01"],
        }
        pairs = {
            "public.kern1.a.ss01": {"public.kern2.a.ss01": -50},
            "a.ss01": {"public.kern2.a.ss01": -70},
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            group_file = root / "groups.plist"
            pair_file = root / "kerning.plist"
            group_file.write_bytes(plistlib.dumps(groups))
            pair_file.write_bytes(plistlib.dumps(pairs))
            _normalize_groups(root)
            renamed = plistlib.loads(group_file.read_bytes())
            updated = plistlib.loads(pair_file.read_bytes())

        self.assertEqual(renamed["public.kern1.tc_0"], ["r"])
        self.assertEqual(len(renamed), 3)
        left = next(k for k, v in renamed.items() if "aacute.ss01" in v)
        right = next(k for k, v in renamed.items() if "agrave.ss01" in v)
        self.assertRegex(left, r"^public\.kern1\.[A-Za-z0-9_-]+$")
        self.assertRegex(right, r"^public\.kern2\.[A-Za-z0-9_-]+$")
        self.assertEqual(updated, {left: {right: -50}, "a.ss01": {right: -70}})


@unittest.skipUnless(
    find_spec("pc") and find_spec("fontcel"),
    "Set up the upstream checkouts using docs/compiler.md",
)
class CompilerIntegrationTests(unittest.TestCase):
    def test_edited_woff2_preserves_coverage_and_changes_target(self):
        from fontTools.ttLib import TTFont

        edits = [
            {"op": "slant", "glyph": "R", "value": 12},
            {"op": "advance", "glyph": "R", "value": 45},
        ]
        original = compile_font(BASE)
        modified = compile_font(BASE | {"overrides": edits}, "woff2")
        self.assertEqual(original[:4], b"\x00\x01\x00\x00")
        self.assertEqual(modified[:4], b"wOF2")

        with TTFont(io.BytesIO(original)) as a, TTFont(io.BytesIO(modified)) as b:
            self.assertEqual(a.getBestCmap(), b.getBestCmap())
            self.assertEqual(b["name"].getDebugName(1), BASE["family"])
            self.assertIn(ord("é"), b.getBestCmap())
            self.assertIn("GPOS", b)
            self.assertIn("GSUB", b)
            self.assertEqual(a["hmtx"]["R"][0] + 45, b["hmtx"]["R"][0])
            self.assertNotEqual(a["glyf"]["R"].coordinates, b["glyf"]["R"].coordinates)
            self.assertEqual(a["glyf"]["O"].coordinates, b["glyf"]["O"].coordinates)
            self.assertEqual(a["hmtx"]["O"], b["hmtx"]["O"])
