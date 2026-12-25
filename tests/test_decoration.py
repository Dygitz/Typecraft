import io
import json
import unittest
from importlib.util import find_spec
from unittest.mock import patch
from zipfile import ZipFile

from typecraft import project, prompt, provider
from typecraft.compiler import compile_font
from typecraft.document import Document, History

DRIPS = dict(op="decorate", target="uppercase", effect="drips", size=125)
DIAMOND = dict(op="decorate", target="I", effect="cut", path="M50 32 L80 50 L50 68 L20 50 Z")
THEME = "make a halloween font"


class RecipeTests(unittest.TestCase):
    def test_scope_resize_clear_undo_and_replay(self):
        h = History(Document("Orbit"))
        for text in [THEME, "Make the drips shorter", "Add spikes to R at 90"]:
            h.apply(prompt.plan(text, h.current.to_dict()), expected_revision=h.revision, prompt=text)
        self.assertEqual(h.current.decorations[0]["size"], 100)
        self.assertEqual(h.current.decorations[1]["target"], "R")
        before = h.current
        h.apply([dict(op="clear", target="R")], expected_revision=3)
        self.assertEqual(len(h.current.decorations), 1)
        self.assertNotIn("R", h.current.decorations[0]["target"])
        reopened = project.loads(project.dumps(h, include_chat=True))
        self.assertEqual(reopened.undo(expected_revision=4), before)
        self.assertEqual(reopened.redo(expected_revision=5), h.current)
        self.assertFalse(h.current.apply(prompt.plan("Clear decorations", h.current.to_dict())).decorations)

    def test_version_and_immutable_paths(self):
        h = History(Document("Orbit"))
        h.apply([DIAMOND], expected_revision=0)
        with self.assertRaises(TypeError):
            h.current.decorations[0]["path"] = "bad"
        h.current.to_dict()["decorations"].clear()
        with ZipFile(io.BytesIO(project.dumps(h))) as z:
            manifest = json.loads(z.read("manifest.json"))
        with self.assertRaisesRegex(ValueError, "version 3"):
            project._replay(json.dumps(manifest | {"version": 2}).encode())
        with self.assertRaisesRegex(ValueError, "static"):
            compile_font(h.current.to_dict(), "vttf")

    def test_reject_unsupported_data_and_budget_excess(self):
        for change in [
            DIAMOND | {"path": path} for path in [
                "", "M0 0 Z", "M0 0 L5 5", "M 3 C 5 Z", "M0 0L151 4Z", "M0 0L1e80 4Z",
                "M0 0 L4 5 Z<script>", "https://invalid/", "M0 0" + "L1 0" * 81 + "Z",
                "M0 0 L5 5 L1 4 Z" * 9, "0" * 2049, None,
            ]
        ] + [DRIPS | {"size": True}, DRIPS | {"size": -1}, DRIPS | {"target": "А"},
             DRIPS | {"size": float("nan")}, DIAMOND | {"script": 1}, DIAMOND | {"effect": "run"},
             DRIPS | {"target": "AA"}, DRIPS | {"effect": "bottom"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                Document("Orbit").apply([DRIPS, change])

    def test_model_can_revise_paths_but_never_supply_a_locked_drawing(self):
        doc = Document("Private").apply([DIAMOND])
        config = dict(kind="local", model="model", endpoint="http://localhost/chat/completions")
        def answer(ops):
            text = json.dumps({"operations": ops})
            return 200, json.dumps({"choices": [{"message": {"content": text}}]}).encode()
        revised = DIAMOND | {"path": "M20 20 H80 V80 H20 Z"}
        with patch.object(provider, "_post", return_value=answer([revised])) as post:
            result = provider.plan("Make it square", doc.to_dict(), config)
            payload = json.loads(post.call_args.args[1])
            ctx = json.loads(payload["messages"][1]["content"])
            self.assertEqual(ctx["decorations"], [DIAMOND])
            self.assertNotIn("Private", str(ctx))
            self.assertEqual(doc.apply(result).to_dict()["decorations"], [revised])
            for ops in [[DRIPS, DRIPS | {"target": "R"}], [DRIPS, DIAMOND | {"path": "bad"}],
                        [dict(op="drawing", glyph="R", drawing=None)]]:
                post.return_value = answer(ops)
                with self.assertRaises(provider.ProviderError):
                    provider.plan("Again", doc.to_dict(), config)


@unittest.skipUnless(find_spec("pc") and find_spec("fontcel"), "See docs/compiler.md")
class DecorativeExports(unittest.TestCase):
    def test_halloween_preview_reopens_and_regenerates_under_a_lock(self):
        from fontTools.ttLib import TTFont
        h = History(Document("Orbit"))
        h.apply(prompt.plan(THEME, h.current.to_dict()), expected_revision=0, prompt=THEME)
        preview = {}
        data = compile_font(h.current.to_dict(), glyphs=preview)
        with TTFont(io.BytesIO(data)) as font:
            for ch in "HALLOWEN":
                self.assertLess(font["glyf"][ch].yMin, -65)
            self.assertGreaterEqual(font["glyf"]["H"].yMax, 690)
            self.assertGreater(font["glyf"]["h"].yMin, -40)
        locked = preview["R"]["current"]
        h.apply([dict(op="drawing", glyph="R", drawing=locked),
                 dict(op="set", key="width", value=1.1),
                 DRIPS | {"size": 65, "target": "all"}], expected_revision=1)
        reopened = project.loads(project.dumps(h, include_chat=True))
        after = {}
        web = compile_font(reopened.current.to_dict(), "woff2", glyphs=after)
        self.assertEqual(after["R"]["current"], locked)
        self.assertNotEqual(after["R"]["generated"], locked)
        with TTFont(io.BytesIO(web)) as font:
            self.assertGreater(font["glyf"]["H"].yMin, -75)
            self.assertLess(font["glyf"]["h"].yMin, -35)
            self.assertGreaterEqual(font["OS/2"].usWinDescent, -font["head"].yMin)

    def test_arbitrary_paths_static_cff_and_editor(self):
        from fontTools.ttLib import TTFont
        doc = Document("Carve").apply([
            DIAMOND,
            dict(op="decorate", target="O", effect="replace",
                 path="M0 0 H100 V100 H0 Z M20 20 V80 H80 V20 Z"),
            dict(op="decorate", target="X", effect="add", path="M0 5 Q50 -30 100 5 L50 20 Z"),
            dict(op="decorate", target="A", effect="top", size=120, path="M0 0 C30 20 60 70 100 100 V0 Z"),
            dict(op="decorate", target="B", effect="bottom", size=120, path="M0 0 L50 100 L100 0 Z"),
        ])
        proof = {}
        with TTFont(io.BytesIO(compile_font(doc.to_dict(), "otf", glyphs=proof))) as font:
            self.assertIn("CFF ", font)
        for ch in "IO":
            contours = proof[ch]["current"]["contours"]
            self.assertTrue(any(c["role"] == "counter" for c in contours))
        for ch, limit in [("A", 760), ("B", -65)]:
            ys = [p["y"] for c in proof[ch]["current"]["contours"] for p in c["points"]]
            self.assertTrue(max(ys) > limit if limit > 0 else min(ys) < limit)
